"""Trainer registration and skill metadata shared by the GUI and pickers."""

import json
from pathlib import Path

from packages.anatomy import Anatomy
from packages.animal_lore import AnimalLore
from packages.animal_taming import AnimalTaming
from packages.arms_lore import ArmsLore
from packages.base import TargetedItemTrainer, TargetedMobileTrainer
from packages.begging import Begging
from packages.camping import Camping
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
    CraftingTrainer,
    Imbuing,
    Inscription,
    Tailoring,
    Tinkering,
)
from packages.detecting_hidden import DetectingHidden
from packages.discordance import Discordance
from packages.evaluating_intelligence import EvaluatingIntelligence
from packages.fishing import Fishing
from packages.focus import Focus
from packages.forensic_evaluation import ForensicEvaluation
from packages.gathering import Lumberjacking
from packages.healing import Healing
from packages.herding import Herding
from packages.hiding import Hiding
from packages.item_identification import ItemIdentification
from packages.lockpicking import Lockpicking
from packages.meditation import Meditation
from packages.mining import Mining
from packages.musicianship import Musicianship
from packages.peacemaking import Peacemaking
from packages.poisoning import Poisoning
from packages.provocation import Provocation
from packages.remove_trap import RemoveTrap
from packages.servuo_data import servuo_skills
from packages.snooping import Snooping
from packages.spellcasting import (
    Bushido,
    Chivalry,
    Magery,
    Mysticism,
    Necromancy,
    Ninjitsu,
    ResistingSpells,
    Spellweaving,
)
from packages.spirit_speak import SpiritSpeak
from packages.stealing import Stealing
from packages.stealth_skill import StealthSkill
from packages.taste_identification import TasteIdentification
from packages.tracking import Tracking
from packages.veterinary import Veterinary

ASSETS_SKILLS = (
    Path(__file__).resolve().parent.parent / "assets" / "metadata" / "skills.json"
)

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


def supports_target(skill: str) -> bool:
    """Whether the skill accepts a manually selected item or mobile."""
    trainer = SKILL_TRAINERS.get(skill)
    return trainer is not None and (
        issubclass(trainer, (TargetedMobileTrainer, TargetedItemTrainer))
        or getattr(trainer, "_PICK_TARGET", False)
    )


def supports_containers(skill: str) -> bool:
    """Whether the skill uses a crafting source and destination."""
    trainer = SKILL_TRAINERS.get(skill)
    return trainer is not None and issubclass(trainer, CraftingTrainer)


def supports_output_container(skill: str) -> bool:
    """Whether the skill deposits what it produces into a chosen container."""
    return supports_containers(skill) or getattr(
        SKILL_TRAINERS.get(skill), "_USES_OUTPUT_CONTAINER", False
    )


def supports_walk_radius(skill: str) -> bool:
    """Whether the skill walks around within a chosen radius of the start."""
    return getattr(SKILL_TRAINERS.get(skill), "_USES_WALK_RADIUS", False)


def training_plan(skill: str) -> list:
    """Return display thresholds and labels for a skill's training brackets."""
    trainer = SKILL_TRAINERS.get(skill)
    display_plan = getattr(trainer, "_TRAINING_PLAN", None)
    if display_plan is not None:
        return list(display_plan)
    steps = getattr(trainer, "_RECIPES", ()) or getattr(trainer, "_SPELLS", ())
    return [(step.max_skill, step.name) for step in steps]


def training_plan_minimum(skill: str) -> float:
    """Return the first usable effective skill in the training plan."""
    trainer = SKILL_TRAINERS.get(skill)
    return float(getattr(trainer, "_MIN_TRAINING_SKILL", 0.0))


def load_skill_info() -> dict:
    """Combine app instructions and flags with the pinned ServUO skill table."""
    with open(ASSETS_SKILLS, "r", encoding="utf-8") as source:
        app_skills_info = json.load(source)
    app_skills_by_name = {
        row.get("name", "").casefold(): row for row in app_skills_info.values()
    }
    skills = {}
    for source_skill in servuo_skills():
        name = source_skill["name"]
        metadata = app_skills_by_name.get(name.casefold())
        if metadata is None:
            raise RuntimeError(
                f"ServUO skill {name!r} has no matching app metadata entry."
            )
        skills[name.casefold()] = {
            **metadata,
            "name": name,
            "servuo_id": source_skill["id"],
            "title": source_skill.get("title"),
            "localization_cliloc_id": source_skill.get("localization_cliloc_id"),
        }
    return skills
