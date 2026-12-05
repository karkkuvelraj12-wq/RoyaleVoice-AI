"""M1 natural-language and short-command parser with ambiguity & conflict rejection."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import TypedDict

from rapidfuzz import fuzz

from shared.catalog import (
    CANONICAL_CARDS,
    CANONICAL_LOCATIONS,
    CARD_ALIAS_MAP,
    LOCATION_ALIAS_MAP,
)

CARDS = list(CANONICAL_CARDS)
LOCATIONS = list(CANONICAL_LOCATIONS)

NEGATIVE_PATTERN = re.compile(
    r"\b(?:not|never|no|cancel|abort|don\s*t|dont|do\s+not|stop\s+dropping|skip)\b",
    re.IGNORECASE,
)
UNCERTAINTY_PATTERN = re.compile(
    r"\b(?:or|maybe|either|perhaps|instead|probably|idk)\b",
    re.IGNORECASE,
)
STOP_INTENT_PATTERN = re.compile(
    r"^(?:emergency\s+stop|stop\s+(?:everything|all|now|listening)|halt|pause)$",
    re.IGNORECASE,
)

ACTION_VERBS = {
    "drop",
    "deploy",
    "place",
    "send",
    "cast",
    "use",
    "put",
    "play",
    "spawn",
    "summon",
    "throw",
    "launch",
}
FILLER_WORDS = {
    "a",
    "an",
    "the",
    "at",
    "in",
    "on",
    "to",
    "into",
    "onto",
    "over",
    "by",
    "near",
    "my",
    "please",
    "now",
    "quickly",
    "side",
    "lane",
}

CONFLICT_GROUPS: tuple[tuple[str, str], ...] = (
    ("left", "right"),
    ("upper", "lower"),
    ("front", "back"),
    ("middle", "left"),
    ("middle", "right"),
)


class DeployCommand(TypedDict):
    """Typed command schema passed from M1 -> M4 -> M3."""

    card: str
    location: str
    action: str


@dataclass(frozen=True)
class ParseResult:
    """Structured parse output including rejection reason and control intents."""

    commands: list[DeployCommand]
    rejected_reason: str | None = None
    control_intent: str | None = None


def normalize(text: str) -> str:
    """Normalize speech transcript text into clean lowercase tokens."""
    if not isinstance(text, str):
        return ""
    cleaned = text.lower()
    cleaned = re.sub(r"[^\w\s]", " ", cleaned)
    cleaned = " ".join(cleaned.split())
    return cleaned


_SORTED_CARD_ALIASES = tuple(sorted(CARD_ALIAS_MAP.keys(), key=len, reverse=True))
_SORTED_LOC_ALIASES = tuple(sorted(LOCATION_ALIAS_MAP.keys(), key=len, reverse=True))
_CLAUSE_SPLIT_PATTERN = re.compile(
    r"\s*(?:,?\s*\band\s+then\b|\bfollowed\s+by\b|\bafter\s+that\b|,?\s*\bthen\b|\band\b|,|;)\s*"
)


def _match_exact_card_aliases(clause: str) -> tuple[list[str], str]:
    remaining = f" {clause} "
    found: list[str] = []
    for alias in _SORTED_CARD_ALIASES:
        pattern = re.compile(r"(?<!\w)" + re.escape(alias) + r"(?!\w)")
        matches = list(pattern.finditer(remaining))
        if not matches:
            continue
        canonical = CARD_ALIAS_MAP[alias]
        found.extend([canonical] * len(matches))
        remaining = pattern.sub(" ", remaining)
    return found, " ".join(remaining.split())


def _match_fuzzy_card_alias(remaining_clean: str) -> tuple[list[str], str]:
    tokens = [t for t in remaining_clean.split() if t not in ACTION_VERBS and t not in FILLER_WORDS]
    candidates = tokens + [f"{tokens[i]} {tokens[i + 1]}" for i in range(len(tokens) - 1)]
    scored: list[tuple[float, str, str]] = []
    for cand in candidates:
        if len(cand) < 4:
            continue
        for alias, canonical in CARD_ALIAS_MAP.items():
            scored.append((fuzz.ratio(cand, alias), canonical, cand))

    if not scored:
        return [], remaining_clean
    scored.sort(key=lambda item: item[0], reverse=True)
    best_score, best_canon, best_cand = scored[0]
    second_score = next((s for s, c, _ in scored if c != best_canon), 0.0)
    if best_score < 90.0 or (best_score - second_score) < 12.0:
        return [], remaining_clean

    pat = re.compile(r"\b" + re.escape(best_cand) + r"\b")
    cleaned = " ".join(pat.sub(" ", remaining_clean, count=1).split())
    return [best_canon], cleaned


def _find_cards_in_clause(clause: str, allow_fuzzy: bool = False) -> tuple[list[str], str]:
    """Extract canonical card matches from a single command clause."""
    found, remaining_clean = _match_exact_card_aliases(clause)
    if found or not allow_fuzzy:
        return found, remaining_clean
    return _match_fuzzy_card_alias(remaining_clean)


def _find_conflicting_direction(tokens: set[str]) -> str | None:
    for first, second in CONFLICT_GROUPS:
        if first in tokens and second in tokens:
            return f"Conflicting location terms: {first} and {second}"
    return None


def _collect_location_matches(text: str) -> tuple[list[str], str]:
    remaining = f" {text} "
    matched: list[str] = []
    for alias in _SORTED_LOC_ALIASES:
        pattern = re.compile(r"(?<!\w)" + re.escape(alias) + r"(?!\w)")
        if not pattern.search(remaining):
            continue
        canonical = LOCATION_ALIAS_MAP[alias]
        if canonical not in matched:
            matched.append(canonical)
        remaining = pattern.sub(" ", remaining)
    return matched, remaining


def _resolve_location(text: str) -> tuple[str | None, str | None]:
    """Resolve a single unambiguous arena location from the remaining clause text."""
    tokens = set(text.split())
    conflict = _find_conflicting_direction(tokens)
    if conflict is not None:
        return None, conflict

    matched_locations, remaining = _collect_location_matches(text)
    if not matched_locations:
        if "bridge" in tokens:
            return None, "Ambiguous bridge location (specify left bridge or right bridge)"
        return None, "Missing arena location"
    if len(matched_locations) > 1:
        return None, f"Conflicting locations: {', '.join(matched_locations)}"

    leftover = [tok for tok in remaining.split() if tok not in ACTION_VERBS and tok not in FILLER_WORDS]
    if leftover:
        return None, f"Unrecognized words in command: {' '.join(leftover)}"
    return matched_locations[0], None


def _parse_single_clause(part: str, *, allow_fuzzy: bool) -> tuple[DeployCommand | None, str | None]:
    cards, remaining = _find_cards_in_clause(part, allow_fuzzy=allow_fuzzy)
    if not cards:
        return None, f"No supported card found in clause: '{part}'"
    if len(cards) > 1:
        return None, f"Ambiguous multiple cards in clause: {', '.join(cards)}"

    location, loc_error = _resolve_location(remaining)
    if loc_error or location is None:
        return None, loc_error or f"Invalid location in clause: '{part}'"

    return {"card": cards[0], "location": location, "action": "deploy"}, None


def parse_commands_detailed(text: str, *, allow_fuzzy: bool = False) -> ParseResult:
    """Parse natural-language or short commands with full validation details."""
    normalized = normalize(text)
    if not normalized:
        return ParseResult(commands=[], rejected_reason="Empty transcript")
    if STOP_INTENT_PATTERN.fullmatch(normalized):
        return ParseResult(
            commands=[],
            rejected_reason="Control stop requested",
            control_intent="emergency_stop",
        )
    if NEGATIVE_PATTERN.search(normalized):
        return ParseResult(commands=[], rejected_reason="Negative or cancel instruction rejected")
    if UNCERTAINTY_PATTERN.search(normalized):
        return ParseResult(commands=[], rejected_reason="Ambiguous alternative ('or'/'maybe') rejected")

    parts = [part.strip() for part in _CLAUSE_SPLIT_PATTERN.split(normalized) if part and part.strip()]
    if not parts:
        return ParseResult(commands=[], rejected_reason="No command clauses found")

    commands: list[DeployCommand] = []
    for part in parts:
        cmd, error = _parse_single_clause(part, allow_fuzzy=allow_fuzzy)
        if error or cmd is None:
            return ParseResult(commands=[], rejected_reason=error)
        commands.append(cmd)
    return ParseResult(commands=commands)


def parse_commands(text: str, *, allow_fuzzy: bool = False) -> list[DeployCommand]:
    """Parse text into ordered DeployCommand dicts, returning [] if invalid or ambiguous."""
    return parse_commands_detailed(text, allow_fuzzy=allow_fuzzy).commands


class CommandDeduplicator:
    """Prevents accidental duplicate voice command submissions within a cooldown window."""

    def __init__(self, cooldown_seconds: float = 2.5) -> None:
        if cooldown_seconds < 0:
            raise ValueError("cooldown_seconds must be non-negative")
        self.cooldown_seconds = float(cooldown_seconds)
        self._last_signature: str | None = None
        self._last_timestamp: float = 0.0

    @staticmethod
    def signature(commands: list[DeployCommand]) -> str:
        """Compute deterministic signature for an ordered command list."""
        return json.dumps(commands, sort_keys=True, separators=(",", ":"))

    def is_duplicate(
        self,
        commands: list[DeployCommand],
        now: float | None = None,
    ) -> bool:
        """Return True if identical commands were accepted within cooldown_seconds."""
        if not commands or self.cooldown_seconds == 0:
            return False
        ts = time.monotonic() if now is None else now
        sig = self.signature(commands)
        return self._last_signature == sig and (ts - self._last_timestamp) < self.cooldown_seconds

    def record(self, commands: list[DeployCommand], now: float | None = None) -> None:
        """Record an accepted command sequence."""
        if not commands:
            return
        self._last_signature = self.signature(commands)
        self._last_timestamp = time.monotonic() if now is None else now

    def reset(self) -> None:
        """Clear recorded command history."""
        self._last_signature = None
        self._last_timestamp = 0.0


if __name__ == "__main__":
    print("RoyaleVoice Command Engine V3")
    while True:
        try:
            text = input("\nEnter command: ")
        except EOFError:
            break
        if text.strip().lower() == "exit":
            break
        result = parse_commands_detailed(text)
        if result.commands:
            print(json.dumps(result.commands, indent=4))
        else:
            print(f"Rejected: {result.rejected_reason}")
