import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.append(str(ROOT_DIR))

from gui.config.window import IMAGES, SIZE, TITLE
from gui.model import TrainerWindow
from packages.anatomy import Anatomy
from packages.animal_lore import AnimalLore
from packages.detecting_hidden import DetectingHidden
from packages.evaluating_intelligence import EvaluatingIntelligence
from packages.hiding import Hiding
from packages.meditation import Meditation
from packages.spirit_speak import SpiritSpeak
from packages.stealth_skill import StealthSkill
from stealth import CharName, GetSkillCap, GetSkillCurrentValue, GetSkillValue

# Constants

ASSETS_SKILLS = Path(__file__).resolve().parent.parent / "assets" / "metadata" / "skills.json"
SKILL_TRAINERS = {
    "Anatomy": Anatomy,
    "Animal Lore": AnimalLore,
    "Detecting Hidden": DetectingHidden,
    "Evaluating Intelligence": EvaluatingIntelligence,
    "Hiding": Hiding,
    "Meditation": Meditation,
    "Spirit Speak": SpiritSpeak,
    "Stealth": StealthSkill,
}

# Main App


class UltimateUOTrainer:
    def __init__(self) -> None:
        with open(ASSETS_SKILLS, "r", encoding="utf-8") as filename:
            self._skills_info = json.load(filename)

        self._window = TrainerWindow(title=TITLE, size=SIZE)

        self._combo_list = [
            self._skills_info.get(x).get("name") for x in self._skills_info
        ]
        self._combo_list.insert(0, "Choose a skill...")
        self._window.Element("skill_combo").Update(values=self._combo_list)
        self._window.Element("status_bar").Update("Ready")
        self._window.Element("char_name").Update(CharName())
        self._thread = None

        self._window.bind_skill_selected(self._on_skill_selected)
        self._window.bind_toggle(self._on_toggle)
        self._window.bind_close(self._on_close)

    def start(self) -> None:
        self._window.mainloop()

    def _on_skill_selected(self, choice: str) -> None:
        self._update_requirements(choice)
        self._update_info(choice)
        self._window.Element("toggle").Update(disabled=choice not in SKILL_TRAINERS)

    def _on_toggle(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            self._on_stop()
        else:
            self._on_start()

    def _on_start(self) -> None:
        choice = self._window.get_skill_choice()
        trainer_cls = SKILL_TRAINERS.get(choice)
        if trainer_cls is None:
            self._window.Element("status_bar").Update(
                f"Skill '{choice}' is not available."
            )
            return
        self._window.Element("skill_combo").Update(disabled=True)
        self._window.Element("toggle").Update(running=True)
        self._thread = trainer_cls(self._window)
        self._thread.start()

    def _on_stop(self) -> None:
        self._window.Element("skill_combo").Update(disabled=False)
        self._window.Element("toggle").Update(running=False)
        if self._thread is not None:
            self._thread.terminate()
            self._thread = None

    def _on_close(self) -> None:
        if self._thread is not None:
            self._thread.terminate()
            self._thread = None

    def _update_requirements(self, skill: str) -> None:
        if skill != "Choose a skill...":
            self._window.Element("requirements_text").Update(
                self._skills_info.get(str.lower(skill)).get("requirements")
            )
            self._window.Element("skill_name").Update(
                self._skills_info.get(str.lower(skill)).get("name")
            )
        else:
            self._window.Element("requirements_text").Update(
                "Select a skill before proceeding."
            )
            self._window.Element("skill_name").Update("")

    def _update_info(self, skill: str) -> None:
        if skill != "Choose a skill...":
            self._window.Element("skill_flag").Update(
                filename=self._skills_info.get(str.lower(skill)).get("flag"),
            )
            real = float(GetSkillValue(skill))
            cap = float(GetSkillCap(skill))
            pct = min(100.0, (real / cap) * 100.0) if cap > 0 else 0.0
            self._window.Element("skill_current").Update(f"{float(GetSkillCurrentValue(skill)):.1f}")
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
            self._window.Element("skill_session").Update("0.0")
            self._window.Element("skill_progress").Update(0.0)


if __name__ == "__main__":
    APP = UltimateUOTrainer()
    APP.start()
