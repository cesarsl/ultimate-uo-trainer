"""Base classes for Ultima Online skill trainer threads."""

from packages.base.progress import format_duration
from packages.base.targeted import TargetedItemTrainer, TargetedMobileTrainer
from packages.base.trainer import BaseSkillTrainer

__all__ = [
    "BaseSkillTrainer",
    "TargetedItemTrainer",
    "TargetedMobileTrainer",
    "format_duration",
]
