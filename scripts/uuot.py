"""Stealth launcher for Ultimate UO Trainer."""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.append(str(ROOT_DIR))

from gui.controller import UltimateUOTrainer
from logger import configure_logging
from packages.registry import SKILL_TRAINERS

__all__ = ["SKILL_TRAINERS", "UltimateUOTrainer"]


if __name__ == "__main__":
    configure_logging()
    UltimateUOTrainer().start()
