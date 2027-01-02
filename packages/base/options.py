"""Options chosen for a training run before it starts."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping


@dataclass(frozen=True)
class RunOptions:
    """What the user chose for a run; trainers ignore what they do not use."""

    stop_at: float | None = None  # Skill goal; None trains to the cap.
    target_id: int = 0
    resource_container_id: int = 0
    output_container_id: int = 0
    walk_radius: int = 20
    health_limit: int = 50
    stat_limits: Mapping[str, int] = field(default_factory=dict)
