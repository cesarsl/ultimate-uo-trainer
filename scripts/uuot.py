"""Entry point and main controller for Ultimate UO Trainer."""

import json
import sys
import threading
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.append(str(ROOT_DIR))

from stealth import (
    CharName,
    ClientRequestObjectTarget,
    ClientTargetResponse,
    Dex,
    GetName,
    GetSkillCap,
    GetSkillCurrentValue,
    GetSkillValue,
    Int,
    Str,
    WaitForClientTargetResponse,
)

from gui.config.window import IMAGES, SIZE, TITLE
from gui.model import TrainerWindow
from packages.anatomy import Anatomy
from packages.animal_lore import AnimalLore
from packages.animal_taming import AnimalTaming
from packages.arms_lore import ArmsLore
from packages.base import TargetedItemTrainer, TargetedMobileTrainer, get_stat_cap
from packages.begging import Begging
from packages.bushido import Bushido
from packages.camping import Camping
from packages.chivalry import Chivalry
from packages.combat import (
    Archery,
    Fencing,
    MaceFighting,
    Parrying,
    Swordsmanship,
    Tactics,
    Throwing,
    Wrestling,
)
from packages.crafting import (
    Alchemy,
    Blacksmithy,
    BowcraftFletching,
    Carpentry,
    Cartography,
    Cooking,
    Imbuing,
    Inscription,
    Tailoring,
    Tinkering,
)
from packages.detecting_hidden import DetectingHidden
from packages.discordance import Discordance
from packages.evaluating_intelligence import EvaluatingIntelligence
from packages.focus import Focus
from packages.forensic_evaluation import ForensicEvaluation
from packages.gathering import Fishing, Lumberjacking, Mining
from packages.healing import Healing
from packages.herding import Herding
from packages.hiding import Hiding
from packages.item_identification import ItemIdentification
from packages.lockpicking import Lockpicking
from packages.magery import Magery
from packages.meditation import Meditation
from packages.musicianship import Musicianship
from packages.mysticism import Mysticism
from packages.necromancy import Necromancy
from packages.ninjitsu import Ninjitsu
from packages.peacemaking import Peacemaking
from packages.poisoning import Poisoning
from packages.provocation import Provocation
from packages.remove_trap import RemoveTrap
from packages.resisting_spells import ResistingSpells
from packages.snooping import Snooping
from packages.spellweaving import Spellweaving
from packages.spirit_speak import SpiritSpeak
from packages.stealing import Stealing
from packages.stealth_skill import StealthSkill
from packages.taste_identification import TasteIdentification
from packages.tracking import Tracking
from packages.veterinary import Veterinary

# Constants

ASSETS_SKILLS = (
    Path(__file__).resolve().parent.parent / "assets" / "metadata" / "skills.json"
)
STATE_FILE = Path(__file__).resolve().parent.parent / ".uuot_state.json"
SKILL_TRAINERS = {
    "Alchemy": Alchemy,
    "Anatomy": Anatomy,
    "Animal Lore": AnimalLore,
    "Animal Taming": AnimalTaming,
    "Archery": Archery,
    "Arms Lore": ArmsLore,
    "Begging": Begging,
    "Blacksmithy": Blacksmithy,
    "Bowcraft/Fletching": BowcraftFletching,
    "Bushido": Bushido,
    "Camping": Camping,
    "Carpentry": Carpentry,
    "Cartography": Cartography,
    "Chivalry": Chivalry,
    "Cooking": Cooking,
    "Detecting Hidden": DetectingHidden,
    "Discordance": Discordance,
    "Evaluating Intelligence": EvaluatingIntelligence,
    "Fencing": Fencing,
    "Fishing": Fishing,
    "Focus": Focus,
    "Forensic Evaluation": ForensicEvaluation,
    "Healing": Healing,
    "Herding": Herding,
    "Hiding": Hiding,
    "Imbuing": Imbuing,
    "Inscription": Inscription,
    "Item Identification": ItemIdentification,
    "Lockpicking": Lockpicking,
    "Lumberjacking": Lumberjacking,
    "Mace Fighting": MaceFighting,
    "Magery": Magery,
    "Meditation": Meditation,
    "Mining": Mining,
    "Musicianship": Musicianship,
    "Mysticism": Mysticism,
    "Necromancy": Necromancy,
    "Ninjitsu": Ninjitsu,
    "Parrying": Parrying,
    "Peacemaking": Peacemaking,
    "Poisoning": Poisoning,
    "Provocation": Provocation,
    "Remove Trap": RemoveTrap,
    "Resisting Spells": ResistingSpells,
    "Snooping": Snooping,
    "Spellweaving": Spellweaving,
    "Spirit Speak": SpiritSpeak,
    "Stealing": Stealing,
    "Stealth": StealthSkill,
    "Swordsmanship": Swordsmanship,
    "Tactics": Tactics,
    "Tailoring": Tailoring,
    "Taste Identification": TasteIdentification,
    "Throwing": Throwing,
    "Tinkering": Tinkering,
    "Tracking": Tracking,
    "Veterinary": Veterinary,
    "Wrestling": Wrestling,
}

# Main App


class UltimateUOTrainer:
    """Coordinate skill selection, trainer threads, and GUI state."""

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
        s_val, d_val, i_val = int(Str()), int(Dex()), int(Int())
        self._window.Element("char_stats").Update(
            f"{s_val} / {d_val} / {i_val}"
        )
        self._window.Element("stat_total").Update(
            f"{s_val + d_val + i_val} / {get_stat_cap()}"
        )
        self._thread = None
        self._custom_target_id = 0

        self._window.bind_skill_selected(self._on_skill_selected)
        self._window.bind_toggle(self._on_toggle)
        self._window.bind_pick_target(self._on_pick_target)
        self._window.bind_close(self._on_close)

        self._restore_last_skill()

    def _restore_last_skill(self) -> None:
        if not STATE_FILE.is_file():
            return
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        last_skill = data.get("last_skill")
        if last_skill and last_skill in self._combo_list:
            self._window.Element("skill_combo").Update(last_skill)
            self._on_skill_selected(last_skill)

    def _save_last_skill(self, choice: str) -> None:
        try:
            STATE_FILE.write_text(
                json.dumps({"last_skill": choice}, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError:
            pass

    def start(self) -> None:
        """Start the trainer GUI event loop."""
        self._window.mainloop()

    def _on_skill_selected(self, choice: str) -> None:
        self._custom_target_id = 0
        self._save_last_skill(choice)
        self._update_requirements(choice)
        self._update_info(choice)
        trainer_cls = SKILL_TRAINERS.get(choice)
        uses_target = trainer_cls is not None and issubclass(
            trainer_cls, (TargetedMobileTrainer, TargetedItemTrainer)
        )
        self._window.Element("toggle").Update(disabled=trainer_cls is None)
        self._window.Element("pick_target").Update(
            visible=uses_target, disabled=not uses_target
        )

    def _on_pick_target(self) -> None:
        self._window.Element("status_bar").Update("Click a target in-game...")

        def _wait_target() -> None:
            ClientRequestObjectTarget()
            if WaitForClientTargetResponse(15000):
                resp = ClientTargetResponse() or {}
                target_id = int(resp.get("ID", 0))
                if target_id:
                    self._custom_target_id = target_id
                    name = GetName(target_id) or "Target"
                    self._window.Element("status_bar").Update(
                        f"Target locked: {name} (0x{target_id:X})"
                    )
                    return
            self._window.Element("status_bar").Update("Target selection cancelled.")

        threading.Thread(target=_wait_target, daemon=True).start()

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
        self._window.Element("pick_target").Update(disabled=True)
        self._window.Element("toggle").Update(running=True)
        self._thread = trainer_cls(self._window)
        self._thread._custom_target_id = self._custom_target_id
        self._thread.start()

    def _on_stop(self) -> None:
        self._window.Element("skill_combo").Update(disabled=False)
        self._window.Element("pick_target").Update(disabled=False)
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
        else:
            self._window.Element("requirements_text").Update(
                "Select a skill before proceeding."
            )

    def _update_info(self, skill: str) -> None:
        if skill != "Choose a skill...":
            self._window.Element("skill_flag").Update(
                filename=self._skills_info.get(str.lower(skill)).get("flag"),
            )
            real = float(GetSkillValue(skill))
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


if __name__ == "__main__":
    APP = UltimateUOTrainer()
    APP.start()
