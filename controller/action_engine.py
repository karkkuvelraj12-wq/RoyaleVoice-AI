"""M3 controller: typed validation, emergency stop, stale/duplicate guards, and simulator/ADB backends."""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from threading import RLock
from time import perf_counter
from typing import Any, Protocol

from shared.catalog import CARD_COSTS, canonicalize_card_name, canonicalize_location

from .arena_mapping import ArenaBounds, coordinates

COSTS: dict[str, int] = dict(CARD_COSTS)


class ExecutionBackend(Protocol):
    """Protocol for M3 execution backends (Simulator or explicitly authorized device)."""

    mode: str

    def deploy(self, card: str, slot: int, position: tuple[int, int]) -> None:
        """Deploy card from hand slot (0..3) at calibrated pixel position (x, y)."""


class Simulator:
    """Records deployments in a local arena. No device input is sent."""

    mode = "simulator"

    def __init__(self) -> None:
        self.deployments: list[dict[str, Any]] = []

    def deploy(self, card: str, slot: int, position: tuple[int, int]) -> None:
        self.deployments.append({"card": card, "slot": slot, "position": list(position)})

    def reset(self) -> None:
        self.deployments.clear()


class AuthorizedADBBackend:
    """Optional ADB tap execution strictly gated by explicit testing authorization."""

    mode = "authorized_adb"

    def __init__(
        self,
        *,
        authorized: bool = False,
        screen_width: int = 1224,
        screen_height: int = 2720,
        card_slot_centers: list[tuple[int, int]] | None = None,
    ) -> None:
        env_ok = os.environ.get("ROYALE_ALLOW_ADB_EXECUTION") == "1"
        if not (authorized and env_ok):
            raise PermissionError(
                "Real device execution requires explicit authorized=True and ROYALE_ALLOW_ADB_EXECUTION=1"
            )
        adb_path = shutil.which("adb")
        if not adb_path:
            raise RuntimeError("ADB executable not found on PATH")
        self.adb_path = adb_path
        self.screen_width = int(screen_width)
        self.screen_height = int(screen_height)
        self.card_slot_centers = card_slot_centers or [
            (int(0.31 * screen_width), int(0.91 * screen_height)),
            (int(0.50 * screen_width), int(0.91 * screen_height)),
            (int(0.68 * screen_width), int(0.91 * screen_height)),
            (int(0.88 * screen_width), int(0.91 * screen_height)),
        ]
        self.deployments: list[dict[str, Any]] = []

    def _tap(self, x: int, y: int) -> None:
        res = subprocess.run(
            [self.adb_path, "shell", "input", "tap", str(int(x)), str(int(y))],
            capture_output=True,
            timeout=3,
            shell=False,
            check=False,
        )
        if res.returncode != 0:
            err = res.stderr.decode(errors="replace").strip()
            raise RuntimeError(err or "ADB tap failed")

    def deploy(self, card: str, slot: int, position: tuple[int, int]) -> None:
        if not 0 <= slot < len(self.card_slot_centers):
            raise ValueError("Invalid hand slot index")
        sx, sy = self.card_slot_centers[slot]
        ax, ay = position
        self._tap(sx, sy)
        self._tap(ax, ay)
        self.deployments.append({"card": card, "slot": slot, "position": [ax, ay]})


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

    def _validate_state(self, state: dict[str, Any], now_monotonic: float) -> tuple[list[str], float]:
        if not isinstance(state, dict):
            raise ValueError("State must be a dictionary")

        # Validate live perception screens if screen metadata is present
        if state.get("valid") is False:
            screen_type = state.get("screen_type", "invalid")
            raise ValueError(f"Non-battle or invalid screen rejected ({screen_type})")
        if "screen_type" in state and state.get("screen_type") != "battle":
            raise ValueError(f"Non-battle screen rejected ({state.get('screen_type')})")

        # Stale snapshot protection whenever timestamp_monotonic is provided
        ts_mono = state.get("timestamp_monotonic")
        if ts_mono is not None:
            if not isinstance(ts_mono, (int, float)) or not math.isfinite(ts_mono):
                raise ValueError("Invalid snapshot timestamp")
            age_ms = (now_monotonic - float(ts_mono)) * 1000.0
            if age_ms < 0 or age_ms > self.max_snapshot_age_ms:
                raise ValueError(
                    f"Stale game snapshot rejected (age {age_ms:.0f} ms > {self.max_snapshot_age_ms:.0f} ms)"
                )

        hand = state.get("hand")
        elixir = state.get("elixir")
        if not isinstance(hand, list) or len(hand) != 4 or not all(isinstance(c, str) for c in hand):
            raise ValueError("State hand must contain four card names in slot order")
        if (
            isinstance(elixir, bool)
            or not isinstance(elixir, (int, float))
            or not math.isfinite(elixir)
            or not 0 <= elixir <= 10
        ):
            raise ValueError("Elixir must be a finite number from 0 to 10")
        return list(hand), float(elixir)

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
            results: list[dict[str, Any]] = []
            stopped = False

            if self.emergency_stopped:
                for cmd in commands:
                    card = cmd.get("card") if isinstance(cmd, dict) else None
                    results.append({
                        "card": card,
                        "status": "failed",
                        "reason": "Emergency stop is active",
                        "mode": self.execution_mode,
                        "latency_ms": 0.0,
                    })
                return results

            sig = json.dumps(commands, sort_keys=True, separators=(",", ":"))
            if (
                not allow_duplicate
                and self.duplicate_cooldown_seconds > 0
                and self._last_exec_signature == sig
                and (now - self._last_exec_time) < self.duplicate_cooldown_seconds
            ):
                for cmd in commands:
                    card = cmd.get("card") if isinstance(cmd, dict) else None
                    results.append({
                        "card": card,
                        "status": "failed",
                        "reason": "Duplicate command sequence blocked during cooldown",
                        "mode": self.execution_mode,
                        "latency_ms": 0.0,
                    })
                return results

            self.status = "executing"
            total_start = perf_counter()
            any_success = False

            for command in commands:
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
                            "Emergency stop is active"
                            if self.emergency_stopped
                            else "Previous command failed"
                        )
                    if not isinstance(command, dict) or command.get("action") != "deploy":
                        raise ValueError("Expected a deploy command")
                    if not isinstance(card, str):
                        raise ValueError("Card name is required")
                    canonical_card = canonicalize_card_name(card) or card
                    if canonical_card not in self.costs:
                        raise ValueError("Unknown card cost")
                    result["card"] = canonical_card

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

                    # Match canonical card names in available hand slots
                    normalized_available = [
                        (canonicalize_card_name(c) or c) if isinstance(c, str) else None
                        for c in available
                    ]
                    if canonical_card not in normalized_available:
                        raise ValueError("Card unavailable in the current hand")

                    cost = self.costs[canonical_card]
                    if (
                        isinstance(cost, bool)
                        or not isinstance(cost, (int, float))
                        or not math.isfinite(cost)
                        or not 0 <= cost <= 10
                    ):
                        raise ValueError("Invalid configured card cost")
                    if elixir < cost:
                        raise ValueError("Insufficient elixir")

                    slot = normalized_available.index(canonical_card)
                    self.backend.deploy(canonical_card, slot, position)
                    elixir -= cost
                    available[slot] = None  # type: ignore[call-overload]
                    any_success = True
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
                results.append(result)

            if any_success:
                self._last_exec_signature = sig
                self._last_exec_time = now

            self.last_latency_ms = round((perf_counter() - total_start) * 1000, 3)
            self.status = "stopped" if self.emergency_stopped else "idle"
            return results
