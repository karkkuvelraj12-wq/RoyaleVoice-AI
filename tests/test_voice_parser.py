"""Tests for M1 voice command normalization, parsing, conflict rejection, and deduplication."""

from __future__ import annotations

import pytest

from shared.catalog import CANONICAL_CARDS, CANONICAL_LOCATIONS
from voice.command_parser import (
    CommandDeduplicator,
    normalize,
    parse_commands,
    parse_commands_detailed,
)


def test_normalize_strips_punctuation_and_lowercases() -> None:
    assert normalize("  Drop Mini P.E.K.K.A., in the MIDDLE!! ") == "drop mini p e k k a in the middle"


@pytest.mark.parametrize("card", CANONICAL_CARDS)
def test_all_supported_cards_natural_and_short(card: str) -> None:
    natural = parse_commands(f"Drop {card} in the middle")
    assert natural == [{"card": card, "location": "middle", "action": "deploy"}]

    short = parse_commands(f"{card} left bridge")
    assert short == [{"card": card, "location": "left bridge", "action": "deploy"}]


@pytest.mark.parametrize("location", CANONICAL_LOCATIONS)
def test_all_supported_locations(location: str) -> None:
    assert parse_commands(f"Knight {location}") == [
        {"card": "Knight", "location": location, "action": "deploy"}
    ]


def test_aliases_for_cards_and_locations() -> None:
    assert parse_commands("Put night in the center") == [
        {"card": "Knight", "location": "middle", "action": "deploy"}
    ]
    assert parse_commands("Cast fire ball at bridge right") == [
        {"card": "Fireball", "location": "right bridge", "action": "deploy"}
    ]
    assert parse_commands("Deploy mini pecka backside left") == [
        {"card": "Mini P.E.K.K.A.", "location": "back left", "action": "deploy"}
    ]
    assert parse_commands("Play valk behind") == [
        {"card": "Valkyrie", "location": "back", "action": "deploy"}
    ]


def test_multiple_ordered_commands() -> None:
    cmds = parse_commands(
        "Drop Valkyrie in the middle, then Fireball the right bridge, followed by Archers back left."
    )
    assert cmds == [
        {"card": "Valkyrie", "location": "middle", "action": "deploy"},
        {"card": "Fireball", "location": "right bridge", "action": "deploy"},
        {"card": "Archers", "location": "back left", "action": "deploy"},
    ]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "hello world",
        "Fireball",
        "Drop in the middle",
        "Do not drop Knight in the middle",
        "Never cast Fireball right bridge",
        "Cancel Valkyrie middle",
        "Knight left or right",
        "Drop Knight or Valkyrie in the middle",
        "Valkyrie Knight middle",
        "Knight left right",
        "Knight middle left",
        "Knight upper lower",
        "Knight front back",
        "Knight bridge",
        "Drop Wizard in the middle",
        "Drop Knight on the middle banana",
    ],
)
def test_invalid_ambiguous_negative_and_conflicting_rejected(text: str) -> None:
    assert parse_commands(text) == []
    detailed = parse_commands_detailed(text)
    assert detailed.commands == []
    assert detailed.rejected_reason is not None


def test_emergency_stop_control_intent() -> None:
    res = parse_commands_detailed("Emergency stop")
    assert res.commands == []
    assert res.control_intent == "emergency_stop"


def test_fuzzy_matching_strict_threshold_and_safety() -> None:
    # Single close typo with high margin works when allow_fuzzy=True
    assert parse_commands("Drop Valkyri in the middle", allow_fuzzy=True) == [
        {"card": "Valkyrie", "location": "middle", "action": "deploy"}
    ]
    # Unrelated gibberish still rejected
    assert parse_commands("Drop xyzzy in the middle", allow_fuzzy=True) == []


def test_command_deduplicator_cooldown() -> None:
    dedup = CommandDeduplicator(cooldown_seconds=2.5)
    cmd = [{"card": "Knight", "location": "middle", "action": "deploy"}]
    other = [{"card": "Fireball", "location": "right bridge", "action": "deploy"}]

    assert dedup.is_duplicate(cmd, now=10.0) is False
    dedup.record(cmd, now=10.0)
    assert dedup.is_duplicate(cmd, now=11.0) is True
    assert dedup.is_duplicate(other, now=11.0) is False
    assert dedup.is_duplicate(cmd, now=12.6) is False
    dedup.reset()
    assert dedup.is_duplicate(cmd, now=12.7) is False
