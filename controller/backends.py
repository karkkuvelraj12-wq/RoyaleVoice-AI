"""Execution backends for M3: local Simulator (default) and explicitly authorized ADB."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any, Protocol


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
