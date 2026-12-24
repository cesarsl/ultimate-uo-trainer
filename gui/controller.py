"""Coordinate the trainer window and the active skill session."""

from gui.config.window import CHOOSE_SKILL, IMAGES, TEXTS
from gui.controls import lock_state_name, set_training, stat_rows
from gui.model import TrainerWindow
from gui.selection import ClientSelection
from gui.settings import MAX_WALK_RADIUS, MIN_WALK_RADIUS, Settings
from logger import logger
from packages.client import character
from packages.crafting import materials
from packages.registry import (
    SKILL_TRAINERS,
    load_skill_info,
    supports_containers,
    supports_walk_radius,
    training_plan,
    training_plan_minimum,
)


class UltimateUOTrainer:
    """Coordinate skill selection, trainer threads, and GUI state."""

    def __init__(self, window=None, settings=None) -> None:
        self._settings = settings if settings is not None else Settings()
        self._skills_info = load_skill_info()
        self._window = window if window is not None else TrainerWindow()
        choices = [CHOOSE_SKILL] + [
            self._skills_info[key]["name"] for key in sorted(self._skills_info)
        ]
        self._window.Element("skill_combo").Update(values=choices)
        self._window.Element("status_bar").Update("Ready")
        self._thread = None
        self.selection = ClientSelection(
            self._window, self._is_running, self._settings, self._update_character
        )
        self._update_character()
        self._window.bind_skill_selected(self._on_skill_selected)
        self._window.bind_stat_limits_changed(self._save_stat_limits)
        self._window.bind_walk_radius_changed(self._save_walk_radius)
        self._window.bind_toggle(self._on_toggle)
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

    def start(self) -> None:
        """Start the trainer GUI event loop."""
        self._window.mainloop()
        # Give the daemon worker time to write session.end after Tk closes.
        if self._is_running():
            self._thread.join(timeout=2.0)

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
        return self._thread is not None and self._thread.is_alive()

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
        trainer_cls = SKILL_TRAINERS.get(choice)
        if trainer_cls is None:
            self._window.Element("status_bar").Update(
                f"Skill '{choice}' is not available."
            )
            return
        try:
            if not self.selection.validate_start(choice):
                return
            stat_limits = self._read_stat_limits()
            if stat_limits is None:
                return
            walk_radius = None
            if supports_walk_radius(choice):
                walk_radius = self._read_walk_radius()
                if walk_radius is None:
                    return
            trainer = trainer_cls(self._window)
            if trainer.character_id != self.selection.character_id:
                self.selection.sync_character(choice, current=trainer.character_id)
                self._window.Element("status_bar").Update(
                    "Character changed. Try again."
                )
                return
            if not self._settings.save_stat_limits(
                self.selection.character_id, stat_limits
            ):
                logger.warning(
                    "Could not save stat limits for %s", self.selection.character_id
                )
            trainer.set_stat_limits(stat_limits)
            if walk_radius is not None:
                trainer._walk_radius = walk_radius
                if not self._settings.save_walk_radius(
                    self.selection.character_id, walk_radius
                ):
                    logger.warning(
                        "Could not save walk radius for %s",
                        self.selection.character_id,
                    )
            set_training(self._window, True)
            self.selection.apply_to(trainer)
            self._thread = trainer
            trainer.start()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Could not start trainer %s.", choice)
            self._thread = None
            self._window.Element("status_bar").Update(
                f"Could not start {choice} ({type(exc).__name__})."
            )
            set_training(self._window, False)

    def _on_stop(self) -> None:
        if self._thread is not None:
            self._thread.terminate()

    def _on_close(self) -> None:
        self.selection.close()
        if self._is_running():
            self._thread.terminate("window_closed")

    def _update_requirements(self, skill: str, value: float) -> None:
        rows = training_plan(skill)
        requirements = TEXTS["default_requirements"]
        details = ""
        if skill != CHOOSE_SKILL:
            raw = self._skills_info[skill.casefold()]["requirements"]
            if rows:
                raw = raw.partition("\n\nSkill brackets:")[0]
            lines = [line.lstrip("* ").strip() for line in raw.splitlines()]
            essentials = [
                line
                for line in lines
                if line not in {"", "You", "Your time"}
                and not line.startswith("Recipes are selected automatically")
            ]
            requirements = "\n".join(essentials) or "No setup needed."
            if supports_containers(skill):
                details = TEXTS["crafting_requirements"].format(
                    refill=materials.RESOURCE_REFILL_TARGET_RATIO,
                    limit=materials.REFILL_LIMIT_RATIO,
                    weight=materials.WEIGHT_LIMIT_RATIO,
                    items=materials.BACKPACK_ITEM_LIMIT,
                )
                if rows:
                    details = "Recipes are selected automatically.\n\n" + details
                if skill == "Carpentry":
                    details += (
                        '\n\nIn your pack, "straw chair" appears as "chair".'
                        "\nThe pentagram at 103.9 also needs 75 effective Magery."
                    )

        self._window.Element("requirements_text").Update(
            requirements, details=details, crafting=supports_containers(skill)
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
