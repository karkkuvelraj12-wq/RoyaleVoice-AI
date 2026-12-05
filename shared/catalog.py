"""Canonical card, cost, alias, and arena location definitions shared across M1–M4."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TypedDict


class CardSpec(TypedDict):
    """Metadata for a supported Clash Royale card."""

    cost: int
    aliases: list[str]
    color: str
    glyph: str


class LocationSpec(TypedDict):
    """Metadata for a supported arena deployment location."""

    normalized: list[float]
    svg: list[int]
    aliases: list[str]


_CATALOG_PATH = Path(__file__).resolve().parent / "catalog.json"


def _load_catalog() -> tuple[dict[str, CardSpec], dict[str, LocationSpec]]:
    raw = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
    cards: dict[str, CardSpec] = raw["cards"]
    locations: dict[str, LocationSpec] = raw["locations"]
    return cards, locations


CARDS_CATALOG, LOCATIONS_CATALOG = _load_catalog()

CANONICAL_CARDS: tuple[str, ...] = tuple(CARDS_CATALOG.keys())
CARD_COSTS: dict[str, int] = {name: int(spec["cost"]) for name, spec in CARDS_CATALOG.items()}
CANONICAL_LOCATIONS: tuple[str, ...] = tuple(LOCATIONS_CATALOG.keys())

NORMALIZED_LOCATIONS: dict[str, tuple[float, float]] = {
    name: (float(spec["normalized"][0]), float(spec["normalized"][1]))
    for name, spec in LOCATIONS_CATALOG.items()
}

CARD_ALIAS_MAP: dict[str, str] = {}
for _canonical, _spec in CARDS_CATALOG.items():
    _clean_canon = re.sub(r"[^\w\s]", " ", _canonical.lower())
    _clean_canon = " ".join(_clean_canon.split())
    CARD_ALIAS_MAP[_clean_canon] = _canonical
    CARD_ALIAS_MAP[_canonical.lower()] = _canonical
    for _alias in _spec["aliases"]:
        _clean_alias = re.sub(r"[^\w\s]", " ", _alias.lower())
        _clean_alias = " ".join(_clean_alias.split())
        CARD_ALIAS_MAP[_clean_alias] = _canonical

LOCATION_ALIAS_MAP: dict[str, str] = {}
for _loc_name, _loc_spec in LOCATIONS_CATALOG.items():
    LOCATION_ALIAS_MAP[_loc_name.lower()] = _loc_name
    for _alias in _loc_spec["aliases"]:
        LOCATION_ALIAS_MAP[_alias.lower()] = _loc_name


def canonicalize_card_name(name: str) -> str | None:
    """Resolve a card name, template stem, or alias to its canonical card name."""
    if not isinstance(name, str):
        return None
    stripped = name.strip()
    if stripped in CARDS_CATALOG:
        return stripped
    # Support template filename stems like "Mini_P.E.K.K.A."
    underscored_fixed = stripped.replace("_", " ")
    if underscored_fixed in CARDS_CATALOG:
        return underscored_fixed
    normalized = " ".join(re.sub(r"[^\w\s]", " ", underscored_fixed.lower()).split())
    return CARD_ALIAS_MAP.get(normalized)


def canonicalize_location(location: str) -> str | None:
    """Resolve a location string or alias to its canonical arena location."""
    if not isinstance(location, str):
        return None
    normalized = " ".join(re.sub(r"[^\w\s]", " ", location.lower()).split())
    return LOCATION_ALIAS_MAP.get(normalized)
