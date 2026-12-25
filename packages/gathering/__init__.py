"""Gathering trainer package shared by Lumberjacking, Mining and Fishing."""

from packages.gathering.lumberjacking import Lumberjacking
from packages.gathering.walker import WalkingGatherer, tiles

__all__ = ["Lumberjacking", "WalkingGatherer", "tiles"]
