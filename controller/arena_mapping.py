"""Normalized coordinates for the local test arena, viewed from the player side."""

LOCATIONS = {
    "middle": (0.50, 0.65),
    "left bridge": (0.25, 0.50),
    "right bridge": (0.75, 0.50),
    "back left": (0.25, 0.85),
    "back right": (0.75, 0.85),
}


def coordinates(location, width=600, height=800):
    if width < 1 or height < 1:
        raise ValueError("Arena dimensions must be positive")
    key = location.strip().lower()
    if key == "center":
        key = "middle"
    if key not in LOCATIONS:
        raise ValueError("Unknown location")
    x, y = LOCATIONS[key]
    return round(x * (width - 1)), round(y * (height - 1))
