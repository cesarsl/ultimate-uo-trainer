import json
from pathlib import Path

from gui.config.window import IMAGES, SIZE, TITLE
from gui.model import TrainerWindow
from packages.hiding import Hiding
from stealth import CharName, GetSkillCap, GetSkillCurrentValue, GetSkillValue

# Constants

ASSETS_SKILLS = Path(__file__).resolve().parent.parent / "assets" / "metadata" / "skills.json"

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
        self._window.Element("status_bar").Update(f"Character: {CharName()}")
        self._thread = None

        self._window.bind_skill_selected(self._on_skill_selected)
        self._window.bind_start(self._on_start)
        self._window.bind_stop(self._on_stop)
        self._window.bind_close(self._on_close)

    def start(self) -> None:
        self._window.mainloop()

    def _on_skill_selected(self, choice: str) -> None:
        self._update_requirements(choice)
        self._update_info(choice)

    def _on_start(self) -> None:
        choice = self._window.get_skill_choice()
        if choice == "Hiding":
            self._window.Element("start").Update(disabled=True)
            self._window.Element("stop").Update(disabled=False)
            self._thread = Hiding(self._window)
            self._thread.start()

    def _on_stop(self) -> None:
        self._window.Element("start").Update(disabled=False)
        self._window.Element("stop").Update(disabled=True)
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
                size=(304, 32),
            )
            self._window.Element("skill_current").Update(GetSkillCurrentValue(skill))
            self._window.Element("skill_real").Update(GetSkillValue(skill))
            self._window.Element("skill_cap").Update(GetSkillCap(skill))
        else:
            self._window.Element("skill_flag").Update(
                filename=IMAGES.get("default_flag"), size=(304, 32)
            )
            self._window.Element("skill_current").Update("")
            self._window.Element("skill_real").Update("")
            self._window.Element("skill_cap").Update("")
            self._window.Element("skill_session").Update(0.0)


if __name__ == "__main__":
    APP = UltimateUOTrainer()
    APP.start()
