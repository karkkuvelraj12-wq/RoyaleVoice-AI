"""M3 controller: typed validation, emergency stop, stale/duplicate guards, and dispatch."""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from threading import RLock
from time import perf_counter
from typing import Any, TypeGuard

from shared.catalog import CARD_COSTS, canonicalize_card_name, canonicalize_location

from .arena_mapping import ArenaBounds, coordinates
from .backends import AuthorizedADBBackend, ExecutionBackend, Simulator

COSTS: dict[str, int] = dict(CARD_COSTS)

__all__ = [
    "ActionEngine",
    "AuthorizedADBBackend",
    "COSTS",
    "ExecutionBackend",
    "Simulator",
    "ValidatedCommand",
]


@dataclass(frozen=True)
class ValidatedCommand:
    """Strictly typed command validated by M3."""

    card: str
    location: str
    action: str = "deploy"


class ActionEngine:
    """Validates player-directed commands against state before deploying to backend."""

    def __init__(
        self,
        backend: Any = None,
        costs: dict[str, int] | None = None,
        *,
        max_snapshot_age_ms: float = 3000.0,
        duplicate_cooldown_seconds: float = 1.5,
        arena_width: int = 600,
        arena_height: int = 800,
        arena_bounds: ArenaBounds | None = None,
    ) -> None:
        self.backend = backend if backend is not None else Simulator()
        self.costs = dict(COSTS if costs is None else costs)
        self.max_snapshot_age_ms = float(max_snapshot_age_ms)
        self.duplicate_cooldown_seconds = float(duplicate_cooldown_seconds)
        self.arena_width = int(arena_width)
        self.arena_height = int(arena_height)
        self.arena_bounds = arena_bounds
        self.lock = RLock()
        self.emergency_stopped: bool = False
        self.status: str = "idle"
        self.last_latency_ms: float | None = None
        self._last_exec_signature: str | None = None
        self._last_exec_time: float = 0.0

    @property
    def execution_mode(self) -> str:
        """Return active backend execution mode ('simulator' or 'authorized_adb')."""
        return getattr(self.backend, "mode", "simulator")

    def trigger_emergency_stop(self, reason: str = "Emergency stop activated") -> None:
        """Immediately halt controller execution until explicitly resumed."""
        with self.lock:
            self.emergency_stopped = True
            self.status = f"stopped: {reason}"

    def clear_emergency_stop(self) -> None:
        """Clear emergency stop and return controller to ready state."""
        with self.lock:
            self.emergency_stopped = False
            self.status = "idle"

    def _validate_screen_and_freshness(self, state: dict[str, Any], now_monotonic: float) -> None:
        if state.get("valid") is False:
            screen_type = state.get("screen_type", "invalid")
            raise ValueError(f"Non-battle or invalid screen rejected ({screen_type})")
        if "screen_type" in state and state.get("screen_type") != "battle":
            raise ValueError(f"Non-battle screen rejected ({state.get('screen_type')})")

        ts_mono = state.get("timestamp_monotonic")
        if ts_mono is None:
            return
        if not isinstance(ts_mono, (int, float)) or not math.isfinite(ts_mono):
            raise ValueError("Invalid snapshot timestamp")
        age_ms = (now_monotonic - float(ts_mono)) * 1000.0
        if age_ms < 0 or age_ms > self.max_snapshot_age_ms:
            raise ValueError(
                f"Stale game snapshot rejected (age {age_ms:.0f} ms > {self.max_snapshot_age_ms:.0f} ms)"
            )

    @staticmethod
    def _is_valid_elixir_value(value: Any) -> TypeGuard[int | float]:
        return (
            not isinstance(value, bool)
            and isinstance(value, (int, float))
            and math.isfinite(value)
            and 0 <= value <= 10
        )

    def _validate_state(self, state: dict[str, Any], now_monotonic: float) -> tuple[list[str], float]:
        if not isinstance(state, dict):
            raise ValueError("State must be a dictionary")
        self._validate_screen_and_freshness(state, now_monotonic)

        hand = state.get("hand")
        elixir = state.get("elixir")
        if not isinstance(hand, list) or len(hand) != 4 or not all(isinstance(c, str) for c in hand):
            raise ValueError("State hand must contain four card names in slot order")
        if not self._is_valid_elixir_value(elixir):
            raise ValueError("Elixir must be a finite number from 0 to 10")
        return list(hand), float(elixir)

    def _reject_all(self, commands: list[dict[str, Any]], reason: str) -> list[dict[str, Any]]:
        return [
            {
                "card": cmd.get("card") if isinstance(cmd, dict) else None,
                "status": "failed",
                "reason": reason,
                "mode": self.execution_mode,
                "latency_ms": 0.0,
            }
            for cmd in commands
        ]

    def _is_duplicate_sequence(self, sig: str, now: float, allow_duplicate: bool) -> bool:
        return (
            not allow_duplicate
            and self.duplicate_cooldown_seconds > 0
            and self._last_exec_signature == sig
            and (now - self._last_exec_time) < self.duplicate_cooldown_seconds
        )

    def _validate_command_target(self, command: Any) -> tuple[str, str, tuple[int, int]]:
        if not isinstance(command, dict) or command.get("action") != "deploy":
            raise ValueError("Expected a deploy command")
        card = command.get("card")
        if not isinstance(card, str):
            raise ValueError("Card name is required")
        canonical_card = canonicalize_card_name(card) or card
        if canonical_card not in self.costs:
            raise ValueError("Unknown card cost")

        location = command.get("location")
        if not isinstance(location, str):
            raise ValueError("Location is required")
        canonical_loc = canonicalize_location(location)
        if canonical_loc is None:
            raise ValueError("Unknown location")

        position = coordinates(
            canonical_loc,
            width=self.arena_width,
            height=self.arena_height,
            bounds=self.arena_bounds,
        )
        return canonical_card, canonical_loc, position

    def _deploy_single(
        self,
        command: dict[str, Any],
        available: list[str | None],
        elixir: float,
        stopped: bool,
    ) -> tuple[dict[str, Any], float, bool]:
        start = perf_counter()
        card = command.get("card") if isinstance(command, dict) else None
        result: dict[str, Any] = {
            "card": card,
            "status": "failed",
            "mode": self.execution_mode,
        }
        try:
            if stopped or self.emergency_stopped:
                result["status"] = "skipped"
                raise ValueError(
                    "Emergency stop is active" if self.emergency_stopped else "Previous command failed"
                )
            canonical_card, canonical_loc, position = self._validate_command_target(command)
            result["card"] = canonical_card

            normalized_available = [
                (canonicalize_card_name(c) or c) if isinstance(c, str) else None for c in available
            ]
            if canonical_card not in normalized_available:
                raise ValueError("Card unavailable in the current hand")

            cost = self.costs[canonical_card]
            if not self._is_valid_elixir_value(cost):
                raise ValueError("Invalid configured card cost")
            if elixir < cost:
                raise ValueError("Insufficient elixir")

            slot = normalized_available.index(canonical_card)
            self.backend.deploy(canonical_card, slot, position)
            elixir -= cost
            available[slot] = None
            result.update(
                status="success",
                slot=slot,
                location=canonical_loc,
                position=list(position),
                remaining_elixir=elixir,
            )
        except Exception as error:
            result["reason"] = str(error)
            stopped = True

        result["latency_ms"] = round((perf_counter() - start) * 1000, 3)
        return result, elixir, stopped

    def execute(
        self,
        commands: dict[str, Any] | list[dict[str, Any]],
        state: dict[str, Any],
        *,
        allow_duplicate: bool = False,
        now_monotonic: float | None = None,
    ) -> list[dict[str, Any]]:
        """Validate and execute ordered commands; stop sequence on first failure."""
        if isinstance(commands, dict):
            commands = [commands]
        if not isinstance(commands, list) or not commands:
            raise ValueError("Commands must be a dictionary or non-empty ordered list")
        if len(commands) > 20:
            raise ValueError("Command sequence exceeds maximum length of 20")

        now = time.monotonic() if now_monotonic is None else float(now_monotonic)
        available, elixir = self._validate_state(state, now)

        with self.lock:
            if self.emergency_stopped:
                return self._reject_all(commands, "Emergency stop is active")

            sig = json.dumps(commands, sort_keys=True, separators=(",", ":"))
            if self._is_duplicate_sequence(sig, now, allow_duplicate):
                return self._reject_all(commands, "Duplicate command sequence blocked during cooldown")

            self.status = "executing"
            total_start = perf_counter()
            hand_slots: list[str | None] = list(available)
            results: list[dict[str, Any]] = []
            stopped = False

            for command in commands:
                res, elixir, stopped = self._deploy_single(command, hand_slots, elixir, stopped)
                results.append(res)

            if any(r["status"] == "success" for r in results):
                self._last_exec_signature = sig
                self._last_exec_time = now

            self.last_latency_ms = round((perf_counter() - total_start) * 1000, 3)
            self.status = "stopped" if self.emergency_stopped else "idle"
            return results
