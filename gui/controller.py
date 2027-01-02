"""Coordinate the trainer window and the active skill session."""

from __future__ import annotations

import threading
from dataclasses import replace
from functools import partial

from gui.config.window import CHOOSE_SKILL, IMAGES, TEXTS
from gui.controls import set_training, stat_rows
from gui.history_window import show_history_window
from gui.model import TrainerWindow
from gui.run_events import show_event
from gui.selection import ClientSelection
from gui.settings import (
    MAX_HEALTH_LIMIT,
    MAX_WALK_RADIUS,
    MIN_WALK_RADIUS,
    Settings,
)
from logger import logger
from packages.base.options import RunOptions
from packages.base.trainer import USER_STOP_REASONS
from packages.client import character
from packages.crafting import materials
from packages.events import lock_state_name
from packages.queue import QueuePlan, QueueStep, SingleSkill, SkillQueue
from packages.registry import (
    SKILL_TRAINERS,
    load_skill_info,
    supports_containers,
    supports_walk_radius,
    training_plan,
    training_plan_minimum,
)
from packages.resume import Reconnector
from packages.selling import Sale
from packages.tidying import Tidy


class UltimateUOTrainer:
    """Coordinate skill selection, trainer threads, and GUI state."""

    def __init__(self, window=None, settings=None) -> None:
        self._settings = settings if settings is not None else Settings()
        self._skills_info = load_skill_info()
        self._window = window if window is not None else TrainerWindow()
        self._emit = partial(show_event, self._window)
        choices = [CHOOSE_SKILL] + [
            self._skills_info[key]["name"] for key in sorted(self._skills_info)
        ]
        self._window.Element("skill_combo").Update(values=choices)
        self._window.Element("status_bar").Update("Ready")
        self._thread = None
        self._run = None
        self._start_skill = CHOOSE_SKILL
        self._active_skill = CHOOSE_SKILL
        self._sell_window = None
        self._tidy_window = None
        self._queue_plans = {}
        self.selection = ClientSelection(
            self._window, self._is_running, self._settings, self._update_character
        )
        self._update_character()
        self._window.bind_skill_selected(self._on_skill_selected)
        self._window.bind_stat_limits_changed(self._save_stat_limits)
        self._window.bind_walk_radius_changed(self._save_walk_radius)
        self._window.bind_health_limit_changed(self._save_health_limit)
        self._window.bind_resume_changed(self._save_resume)
        self._window.bind_toggle(self._on_toggle)
        self._window.bind_queue(self._on_queue)
        self._window.bind_history(self._on_history)
        self._window.bind_sell(self._on_sell)
        self._window.bind_tidy(self._on_tidy)
        self._window.bind_close(self._on_close)

        last_skill = self._settings.last_skill()
        if last_skill in choices:
            self._window.Element("skill_combo").Update(last_skill)
            self._show_skill(last_skill)

    def _reset_session_display(self) -> None:
        self._window.Element("skill_session").Update("+0.0")
        self._window.Element("skill_gain_rate").Update("—")
        self._window.Element("skill_eta").Update("—")
        self._window.Element("craft_summary").Update(
            dict.fromkeys(("attempts", "pace", "success", "units"), "—")
        )

    def _show_disconnected(self) -> None:
        self._window.Element("char_name").Update("Disconnected")
        self._window.Element("char_stats").Update(stat_rows())
        self._window.Element("stat_total").Update("-")

    def _update_character(self, skill=None) -> None:
        self._reset_session_display()
        self._window.set_stat_limits(
            self._settings.stat_limits(self.selection.character_id)
        )
        self._window.set_walk_radius(
            self._settings.walk_radius(self.selection.character_id)
        )
        self._window.set_health_limit(
            self._settings.health_limit(self.selection.character_id)
        )
        self._window.set_resume(self._settings.resume(self.selection.character_id))
        if skill is not None:
            self._refresh_skill(skill)
        if not self.selection.character_id:
            self._show_disconnected()
            return
        try:
            name = character.name()
            s_val, d_val, i_val = character.attributes()
            states = {k: character.stat_lock_state(k) for k in ("str", "dex", "int")}
            cap = character.stat_cap()
        except ConnectionError:
            self.selection.mark_disconnected(skill)
            self._show_disconnected()
            if skill is not None:
                self._refresh_skill(skill)
            return
        self._window.Element("char_name").Update(name)
        self._window.Element("char_stats").Update(
            stat_rows((s_val, d_val, i_val), states=states)
        )
        self._window.Element("stat_total").Update(f"{s_val + d_val + i_val} / {cap}")

    def _read_stat_limits(self):
        """Validate the three targets before storing or starting a session."""
        try:
            limits = {
                key: int(value.strip() or 0)
                for key, value in self._window.get_stat_limits().items()
            }
        except (AttributeError, TypeError, ValueError):
            self._window.Element("status_bar").Update(
                "Stat limits must be whole numbers from 0 to 255."
            )
            return None
        if any(value < 0 or value > 255 for value in limits.values()):
            self._window.Element("status_bar").Update(
                "Stat limits must be whole numbers from 0 to 255."
            )
            return None
        return {key: value for key, value in limits.items() if value > 0}

    def _save_stat_limits(self) -> None:
        """Persist valid limits for the selected character."""
        if self._is_running() or self.selection.pending:
            return
        if self.selection.sync_character(self._window.get_skill_choice()):
            self._window.Element("status_bar").Update(
                "Character changed. Review your stat limits."
            )
            return
        if not self.selection.character_id:
            return
        limits = self._read_stat_limits()
        if limits is not None and not self._settings.save_stat_limits(
            self.selection.character_id, limits
        ):
            logger.warning(
                "Could not save stat limits for %s", self.selection.character_id
            )

    def _read_walk_radius(self):
        """Validate the radius before storing or starting a session."""
        try:
            radius = int(self._window.get_walk_radius().strip())
        except (AttributeError, TypeError, ValueError):
            radius = 0
        if not MIN_WALK_RADIUS <= radius <= MAX_WALK_RADIUS:
            self._window.Element("status_bar").Update(
                f"Walk radius must be a whole number from {MIN_WALK_RADIUS} "
                f"to {MAX_WALK_RADIUS}."
            )
            return None
        return radius

    def _save_walk_radius(self) -> None:
        """Persist a valid radius for the selected character."""
        if self._is_running() or self.selection.pending:
            return
        if self.selection.sync_character(self._window.get_skill_choice()):
            self._window.Element("status_bar").Update(
                "Character changed. Review your walk radius."
            )
            return
        if not self.selection.character_id:
            return
        radius = self._read_walk_radius()
        if radius is not None and not self._settings.save_walk_radius(
            self.selection.character_id, radius
        ):
            logger.warning(
                "Could not save walk radius for %s", self.selection.character_id
            )

    def _read_health_limit(self):
        """Validate the health limit before storing or starting a session."""
        try:
            limit = int(self._window.get_health_limit().strip())
        except (AttributeError, TypeError, ValueError):
            limit = -1
        if not 0 <= limit <= MAX_HEALTH_LIMIT:
            self._window.Element("status_bar").Update(
                f"Stop below health must be a whole number from 0 (off) "
                f"to {MAX_HEALTH_LIMIT}."
            )
            return None
        return limit

    def _save_health_limit(self) -> None:
        """Persist a valid health limit for the selected character."""
        if self._is_running() or self.selection.pending:
            return
        if self.selection.sync_character(self._window.get_skill_choice()):
            self._window.Element("status_bar").Update(
                "Character changed. Review your health limit."
            )
            return
        if not self.selection.character_id:
            return
        limit = self._read_health_limit()
        if limit is not None:
            self._store_health_limit(self.selection.character_id, limit)

    def _store_health_limit(self, character_id: str, limit: int) -> None:
        if not self._settings.save_health_limit(character_id, limit):
            logger.warning("Could not save health limit for %s", character_id)

    def _save_resume(self) -> None:
        """Persist the choice for the selected character."""
        if self._is_running() or self.selection.pending:
            return
        enabled = self._window.get_resume()
        if self.selection.sync_character(self._window.get_skill_choice()):
            self._window.Element("status_bar").Update(
                "Character changed. Review the resume option."
            )
            return
        if self.selection.character_id and not self._settings.save_resume(
            self.selection.character_id, enabled
        ):
            logger.warning(
                "Could not save the resume option for %s", self.selection.character_id
            )

    def _read_limits(self, *, walks: bool) -> RunOptions | None:
        """Validate the limits; return None after showing what is wrong."""
        stat_limits = self._read_stat_limits()
        if stat_limits is None:
            return None
        if not walks:
            return RunOptions(stat_limits=stat_limits)
        walk_radius = self._read_walk_radius()
        if walk_radius is None:
            return None
        health_limit = self._read_health_limit()
        if health_limit is None:
            return None
        return RunOptions(
            stat_limits=stat_limits,
            walk_radius=walk_radius,
            health_limit=health_limit,
        )

    def _with_containers(self, options: RunOptions) -> RunOptions:
        return replace(
            options,
            resource_container_id=self.selection.resources.serial,
            output_container_id=self.selection.output.serial,
        )

    def _reconnector(self) -> Reconnector | None:
        """Prepare to resume this run after a drop, when the user opted in."""
        if self._window.get_resume() is not True:
            return None
        return Reconnector(
            self._emit,
            self.selection.character_id,
            resource_container_id=self.selection.resources.serial,
            output_container_id=self.selection.output.serial,
        )

    def start(self) -> None:
        """Start the trainer GUI event loop."""
        self._window.mainloop()
        # After Tk closes, let the last move settle, a sale remove its sell rule
        # from Stealth and the run's end reach the log.
        if self._is_running():
            self._thread.join(timeout=3.0)

    def _on_skill_selected(self, choice: str) -> None:
        self._settings.save_last_skill(choice)
        self._show_skill(choice)

    def _show_skill(self, choice: str) -> None:
        self._reset_session_display()
        self.selection.show_for(choice)
        self._refresh_skill(choice)

    def _refresh_skill(self, choice: str) -> None:
        stats = None
        lock_state = None
        if self.selection.character_id and choice != CHOOSE_SKILL:
            try:
                stats = character.skill_stats(choice)
                lock_state = character.shown_skill_lock_state(choice)
            except ConnectionError:
                self.selection.mark_disconnected(choice)
                self._show_disconnected()
                stats = None
                lock_state = None
        self._update_requirements(choice, stats.current if stats else 0.0)
        self._update_info(choice, stats, lock_state)
        self._window.Element("toggle").Update(disabled=choice not in SKILL_TRAINERS)

    def _is_running(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    def _on_toggle(self) -> None:
        if self._is_running():
            self._on_stop()
        else:
            self._on_start()

    def _on_start(self) -> None:
        if self._is_running():
            self._window.Element("status_bar").Update(
                "A trainer is already running or stopping."
            )
            return
        if self.selection.pending:
            self._window.Element("status_bar").Update(
                "Finish target selection before starting a trainer."
            )
            return

        choice = self._window.get_skill_choice()
        if choice not in SKILL_TRAINERS:
            self._window.Element("status_bar").Update(
                f"Skill '{choice}' is not available."
            )
            return
        try:
            if not self.selection.validate_start(choice):
                return
            walks = supports_walk_radius(choice)
            options = self._read_limits(walks=walks)
            if options is None:
                return
            current = character.identity()
            if not current or current != self.selection.character_id:
                self.selection.sync_character(choice, current=current)
                self._window.Element("status_bar").Update(
                    "Character changed. Try again."
                )
                return
            if not self._settings.save_stat_limits(
                self.selection.character_id, options.stat_limits
            ):
                logger.warning(
                    "Could not save stat limits for %s", self.selection.character_id
                )
            if walks:
                if not self._settings.save_walk_radius(
                    self.selection.character_id, options.walk_radius
                ):
                    logger.warning(
                        "Could not save walk radius for %s",
                        self.selection.character_id,
                    )
                self._store_health_limit(
                    self.selection.character_id, options.health_limit
                )
            run = SingleSkill(
                self._emit,
                choice,
                expected_character_id=self.selection.character_id,
                options=replace(
                    self._with_containers(options),
                    target_id=self.selection.target_id,
                ),
                reconnector=self._reconnector(),
            )
            self._start_run(run, choice, choice)
        except Exception as exc:  # noqa: BLE001
            self._start_failed(choice, choice, exc)

    def _start_run(
        self, run: SkillQueue | Tidy | Sale, skill: str, name: str, on_end=None
    ) -> bool:
        """Lock the window and run on a worker, rolling back if launch fails."""
        self._run = run
        self._start_skill = skill
        self._active_skill = skill
        set_training(self._window, True)
        self._thread = threading.Thread(
            target=self._work, args=(run, on_end), daemon=True
        )
        try:
            self._thread.start()
        except Exception as exc:  # noqa: BLE001
            self._start_failed(name, skill, exc)
            return False
        return True

    def _start_failed(self, name: str, skill: str, exc: Exception) -> None:
        logger.exception("Could not start %s.", name)
        self._run = None
        self._thread = None
        self._window.Element("status_bar").Update(
            f"Could not start {name} ({type(exc).__name__})."
        )
        set_training(self._window, False, can_start=skill in SKILL_TRAINERS)

    def _work(self, run: SkillQueue | Tidy | Sale, on_end=None) -> None:
        """Run on the worker thread, then report the end and unlock the window."""
        try:
            run.run()
            summary = run.summary()
            if summary:
                self._window.Element("status_bar").Update(summary)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Training run failed.")
            self._window.Element("status_bar").Update(
                f"Training failed ({type(exc).__name__})."
            )
        finally:
            self._window.Element("queue_progress").Update("")
            # Post control unlock before this thread counts as finished.
            set_training(
                self._window,
                False,
                can_start=self._active_skill in SKILL_TRAINERS,
            )
            if self._active_skill != self._start_skill:
                self.selection.sync_controls(self._active_skill, locked=False)
            if run.stop_reason not in USER_STOP_REASONS:
                self._window.Element("alert").Update(run.alert())
            if on_end is not None:
                on_end(run)

    def _on_stop(self) -> None:
        if self._run is not None:
            self._run.terminate()

    def _on_history(self) -> None:
        show_history_window(self._window.root)

    def _on_sell(self) -> None:
        if self._is_running() or self.selection.pending:
            self._window.Element("status_bar").Update(
                "Stop the trainer and finish any selection before selling."
            )
            return
        self.selection.sync_character(self._window.get_skill_choice())
        if not self.selection.character_id:
            self._window.Element("status_bar").Update(
                "Connect to a character before selling."
            )
            return
        output = self.selection.output
        output.resolve()
        character_id = self.selection.character_id
        self._sell_window = self._window.open_sell_window(
            character_id,
            output.serial,
            partial(self._start_from_window, character_id, "sale"),
        )

    def _on_tidy(self) -> None:
        if self._is_running() or self.selection.pending:
            self._window.Element("status_bar").Update(
                "Stop the trainer and finish any selection before tidying."
            )
            return
        self.selection.sync_character(self._window.get_skill_choice())
        if not self.selection.character_id:
            self._window.Element("status_bar").Update(
                "Connect to a character before tidying."
            )
            return
        character_id = self.selection.character_id
        self._tidy_window = self._window.open_tidy_window(
            character_id,
            self._settings,
            partial(self._start_from_window, character_id, "tidying"),
        )

    def _start_from_window(
        self, character_id: str, name: str, create, emit, on_end
    ):
        """Start a Sell or Tidy run that also reports to the window asking for it."""

        def _report(event) -> None:
            self._emit(event)
            emit(event)

        choice = self._window.get_skill_choice()
        try:
            resume = self._window.get_resume() is True
            run = create(
                character_id=character_id,
                emit=_report,
                reconnector=Reconnector(_report, character_id) if resume else None,
            )
        except Exception as exc:  # noqa: BLE001
            self._start_failed(name, choice, exc)
            return None
        return run if self._start_run(run, choice, name, on_end) else None

    def _saved_queue(self, character_id: str) -> QueuePlan:
        """Return this character's last queue, or an empty one."""
        plan = self._queue_plans.get(character_id)
        if plan is None:
            steps, skip = self._settings.queue(character_id, SKILL_TRAINERS)
            plan = QueuePlan([QueueStep(*step) for step in steps], skip)
        return plan

    def _on_queue(self) -> None:
        if self._is_running():
            self._window.Element("status_bar").Update(
                "A trainer is already running or stopping."
            )
            return
        if self.selection.pending:
            self._window.Element("status_bar").Update(
                "Finish target selection before starting a queue."
            )
            return
        choice = self._window.get_skill_choice()
        if not self.selection.character_id:
            self.selection.sync_character(choice)
        if not self.selection.character_id:
            self._window.Element("status_bar").Update(
                "Connect to a character before starting a queue."
            )
            return
        expected_char = self.selection.character_id
        plan = self._window.prompt_queue_steps(
            sorted(SKILL_TRAINERS), self._saved_queue(expected_char)
        )
        if not plan:
            return
        steps = plan.steps
        current_char = character.identity()
        if not current_char or current_char != expected_char:
            self.selection.sync_character(choice, current=current_char)
            self._window.Element("status_bar").Update(
                "Character changed. Start the queue again."
            )
            return
        # Keep a copy for this run in case the project folder is read-only.
        self._queue_plans[expected_char] = plan
        if not self._settings.save_queue(
            expected_char, steps, plan.continue_on_failure
        ):
            logger.warning("Could not save the queue for %s", expected_char)
        walks = any(supports_walk_radius(step.skill) for step in steps)
        options = self._read_limits(walks=walks)
        if options is None:
            return
        if not self._settings.save_stat_limits(expected_char, options.stat_limits):
            logger.warning("Could not save stat limits for %s", expected_char)
        if walks:
            if not self._settings.save_walk_radius(
                expected_char, options.walk_radius
            ):
                logger.warning("Could not save walk radius for %s", expected_char)
            self._store_health_limit(expected_char, options.health_limit)
        if not self.selection.resolve_for_queue(steps):
            return

        def _on_step(skill: str, current: float, index: int, problems: int) -> None:
            self._active_skill = skill
            self._show_queued_skill(skill, current)
            progress = f"Queue {index}/{len(steps)}"
            if problems:
                progress += f", {problems} with problems"
            self._window.Element("queue_progress").Update(f"{progress}  •  ")

        try:
            queue = SkillQueue(
                self._emit,
                steps,
                expected_character_id=expected_char,
                options=self._with_containers(options),
                continue_on_failure=plan.continue_on_failure,
                on_step=_on_step,
                reconnector=self._reconnector(),
            )
            self._window.Element("status_bar").Update(
                f"Queue started ({len(steps)} step(s))"
            )
            self._start_run(queue, choice, "queue")
        except Exception as exc:  # noqa: BLE001
            self._start_failed("queue", choice, exc)

    def _show_queued_skill(self, skill: str, current: float) -> None:
        """Display the active queued skill without unlocking controls."""
        self._reset_session_display()
        self._window.Element("skill_combo").Update(skill)
        self._update_requirements(skill, current)
        self._window.Element("skill_flag").Update(
            filename=self._skills_info[skill.casefold()].get("flag")
        )
        self.selection.sync_controls(
            skill, locked=True, reset_target=skill != self._start_skill
        )

    def _on_close(self) -> None:
        self.selection.close()
        if self._sell_window is not None:
            self._sell_window.abandon()
        if self._tidy_window is not None:
            self._tidy_window.abandon()
        if self._run is not None and self._is_running():
            self._run.terminate("window_closed")

    def _update_requirements(self, skill: str, value: float) -> None:
        rows = training_plan(skill)
        setup_rows: list[tuple[str, str]] = []
        requirements = TEXTS["default_requirements"]
        details = ""
        if skill != CHOOSE_SKILL:
            info = self._skills_info[skill.casefold()]
            setup_rows = [(label, text) for label, text in info["setup"]]
            requirements = (
                "\n".join(f"{label}: {text}" for label, text in setup_rows)
                or "No setup needed."
            )
            parts: list[str] = []
            if supports_containers(skill):
                if rows and skill != "Imbuing":
                    parts.append("Recipes are selected automatically.")
                parts.append(
                    TEXTS["crafting_requirements"].format(
                        refill=materials.RESOURCE_REFILL_TARGET_RATIO,
                        limit=materials.REFILL_LIMIT_RATIO,
                        weight=materials.WEIGHT_LIMIT_RATIO,
                        items=materials.BACKPACK_ITEM_LIMIT,
                    )
                )
            extra = info.get("details", "").strip()
            if extra:
                parts.append(extra)
            details = "\n\n".join(parts)

        self._window.Element("requirements_text").Update(
            requirements,
            rows=setup_rows,
            details=details,
            crafting=supports_containers(skill),
        )
        self._window.Element("training_plan").Update(
            rows=rows,
            skill_value=value,
            minimum_skill=training_plan_minimum(skill),
        )

    def _update_info(self, skill: str, stats, lock_state=None) -> None:
        state = None if stats is None else lock_state
        self._window.Element("skill_state").Update(lock_state_name(state))
        if stats is not None:
            self._window.Element("skill_flag").Update(
                filename=self._skills_info[skill.casefold()].get("flag"),
            )
            self._window.Element("skill_current").Update(f"{stats.current:.1f}")
            self._window.Element("skill_real").Update(f"{stats.real:.1f}")
            self._window.Element("skill_cap").Update(f"{stats.cap:.1f}")
            self._window.Element("skill_progress").Update(stats.progress)
        else:
            self._window.Element("skill_flag").Update(
                filename=IMAGES.get("default_flag"),
            )
            self._window.Element("skill_current").Update("-")
            self._window.Element("skill_real").Update("-")
            self._window.Element("skill_cap").Update("-")
            self._window.Element("skill_progress").Update(0.0)
