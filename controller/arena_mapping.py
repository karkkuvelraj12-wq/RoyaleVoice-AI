"""Calibrated arena coordinate mapping shared between simulator and authorized backends."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from shared.catalog import NORMALIZED_LOCATIONS, canonicalize_location

LOCATIONS: dict[str, tuple[float, float]] = dict(NORMALIZED_LOCATIONS)


@dataclass(frozen=True)
class ArenaBounds:
    """Calibrated arena playfield rectangle inside a target frame/screen."""

    x_min: float = 0.0
    y_min: float = 0.0
    x_max: float = 1.0
    y_max: float = 1.0

    def __post_init__(self) -> None:
        if not (0.0 <= self.x_min < self.x_max <= 1.0):
            raise ValueError("Invalid horizontal arena bounds")
        if not (0.0 <= self.y_min < self.y_max <= 1.0):
            raise ValueError("Invalid vertical arena bounds")

    @classmethod
    def from_json(cls, path: Path) -> ArenaBounds:
        """Load calibrated arena bounds from a JSON file if present."""
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            x_min=float(data.get("x_min", 0.0)),
            y_min=float(data.get("y_min", 0.0)),
            x_max=float(data.get("x_max", 1.0)),
            y_max=float(data.get("y_max", 1.0)),
        )


def coordinates(
    location: str,
    width: int = 600,
    height: int = 800,
    bounds: ArenaBounds | None = None,
) -> tuple[int, int]:
    """Map a canonical arena location (or alias) to clamped integer pixel coordinates."""
    if not isinstance(width, int) or not isinstance(height, int) or width < 1 or height < 1:
        raise ValueError("Arena dimensions must be positive")
    if not isinstance(location, str) or not location.strip():
        raise ValueError("Unknown location")

    canonical = canonicalize_location(location)
    if canonical is None or canonical not in LOCATIONS:
        raise ValueError("Unknown location")

    nx, ny = LOCATIONS[canonical]
    arena = bounds or ArenaBounds()
    mapped_x = arena.x_min + nx * (arena.x_max - arena.x_min)
    mapped_y = arena.y_min + ny * (arena.y_max - arena.y_min)

    px = min(width - 1, max(0, round(mapped_x * (width - 1))))
    py = min(height - 1, max(0, round(mapped_y * (height - 1))))
    return px, py
