"""Coordinate the trainer window and the active skill session."""

from stealth import (
    CharName,
    Dex,
    GetSkillCap,
    GetSkillCurrentValue,
    GetSkillValue,
    Int,
    Str,
)

from gui.config.window import CHOOSE_SKILL, IMAGES, TEXTS
from gui.controls import set_training
from gui.model import TrainerWindow
from gui.selection import ClientSelection
from gui.settings import Settings
from logger import logger
from packages.base import get_stat_cap
from packages.registry import (
    SKILL_TRAINERS,
    load_skill_info,
    supports_containers,
    training_plan,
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
        self._window.Element("char_name").Update(CharName())
        s_val, d_val, i_val = int(Str()), int(Dex()), int(Int())
        self._window.Element("char_stats").Update(f"{s_val} / {d_val} / {i_val}")
        self._window.Element("stat_total").Update(
            f"{s_val + d_val + i_val} / {get_stat_cap()}"
        )
        self._thread = None
        self.selection = ClientSelection(self._window, self._is_running)
        self._window.bind_skill_selected(self._on_skill_selected)
        self._window.bind_toggle(self._on_toggle)
        self._window.bind_close(self._on_close)

        last_skill = self._settings.last_skill()
        if last_skill in choices:
            self._window.Element("skill_combo").Update(last_skill)
            self._show_skill(last_skill)

    def start(self) -> None:
        """Start the trainer GUI event loop."""
        self._window.mainloop()

    def _on_skill_selected(self, choice: str) -> None:
        self._settings.save_last_skill(choice)
        self._show_skill(choice)

    def _show_skill(self, choice: str) -> None:
        value = float(GetSkillValue(choice)) if choice != CHOOSE_SKILL else 0.0
        self._update_requirements(choice, value)
        self._update_info(choice, value)
        self._window.Element("toggle").Update(disabled=choice not in SKILL_TRAINERS)
        self.selection.show_for(choice)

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
        set_training(self._window, True)
        try:
            trainer = trainer_cls(self._window)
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
            self._on_stop()

    def _update_requirements(self, skill: str, value: float) -> None:
        rows = training_plan(skill)
        requirements = TEXTS["default_requirements"]
        if skill != CHOOSE_SKILL:
            requirements = self._skills_info[skill.casefold()]["requirements"]
            if rows:
                requirements = requirements.partition("\n\nSkill brackets:")[0]
            if supports_containers(skill):
                requirements += TEXTS["crafting_requirements"]

        self._window.Element("requirements_text").Update(requirements)
        self._window.Element("training_plan").Update(rows=rows, skill_value=value)

    def _update_info(self, skill: str, real: float) -> None:
        if skill != CHOOSE_SKILL:
            self._window.Element("skill_flag").Update(
                filename=self._skills_info[skill.casefold()].get("flag"),
            )
            cap = float(GetSkillCap(skill))
            pct = min(100.0, (real / cap) * 100.0) if cap > 0 else 0.0
            current_val = float(GetSkillCurrentValue(skill))
            self._window.Element("skill_current").Update(f"{current_val:.1f}")
            self._window.Element("skill_real").Update(f"{real:.1f}")
            self._window.Element("skill_cap").Update(f"{cap:.1f}")
            self._window.Element("skill_progress").Update(pct)
        else:
            self._window.Element("skill_flag").Update(
                filename=IMAGES.get("default_flag"),
            )
            self._window.Element("skill_current").Update("-")
            self._window.Element("skill_real").Update("-")
            self._window.Element("skill_cap").Update("-")
            self._window.Element("skill_session").Update("+0.0")
            self._window.Element("skill_gain_rate").Update("0.0")
            self._window.Element("skill_progress").Update(0.0)
