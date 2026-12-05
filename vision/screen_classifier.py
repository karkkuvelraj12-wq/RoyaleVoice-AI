"""M2 screen-state classifier: distinguishes battle screens from menus, decks, and results."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np


@dataclass(frozen=True)
class ScreenClassification:
    """Result of screen-state verification before running game perception."""

    screen_type: str  # "battle" | "deck" | "match_result" | "menu" | "invalid"
    valid_battle: bool
    confidence: float
    reason: str
    metrics: dict[str, float]

    def to_dict(self) -> dict[str, Any]:
        """Serialize classification metadata."""
        return {
            "screen_type": self.screen_type,
            "valid_battle": self.valid_battle,
            "confidence": round(self.confidence, 3),
            "reason": self.reason,
            "metrics": {k: round(v, 3) for k, v in self.metrics.items()},
        }


class ScreenClassifier:
    """Fast heuristic classifier preventing non-battle frames from becoming game state."""

    def __init__(self, regions: dict[str, dict[str, float]]) -> None:
        self.regions = regions

    def classify(self, frame: np.ndarray | None) -> ScreenClassification:
        """Classify a BGR frame into battle vs deck/menu/match_result/invalid."""
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return ScreenClassification(
                screen_type="invalid",
                valid_battle=False,
                confidence=1.0,
                reason="Empty or unreadable frame",
                metrics={},
            )

        if frame.ndim != 3 or frame.shape[2] < 3:
            return ScreenClassification(
                screen_type="invalid",
                valid_battle=False,
                confidence=1.0,
                reason="Frame must be a 3-channel color image",
                metrics={},
            )

        height, width = frame.shape[:2]
        if height < 120 or width < 100:
            return ScreenClassification(
                screen_type="invalid",
                valid_battle=False,
                confidence=1.0,
                reason="Frame resolution too small",
                metrics={},
            )

        # Downscale to fast fixed analysis size (180x320) to keep latency < 1 ms
        small = cv2.resize(frame, (180, 320), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        global_std = float(np.std(gray))
        if global_std < 8.0:
            return ScreenClassification(
                screen_type="invalid",
                valid_battle=False,
                confidence=0.99,
                reason="Blank or corrupted uniform frame",
                metrics={"global_std": global_std},
            )

        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        sh, sw = small.shape[:2]

        # 1. Left battle HUD blue tray (Next card + emote button area)
        hud_left = hsv[int(0.84 * sh) : int(0.99 * sh), int(0.02 * sw) : int(0.19 * sw)]
        hud_blue_ratio = float(
            np.mean(
                (hud_left[:, :, 0] >= 95)
                & (hud_left[:, :, 0] <= 125)
                & (hud_left[:, :, 1] >= 75)
                & (hud_left[:, :, 2] >= 65)
            )
        )

        # 2. Elixir bar track region (dark purple/black track or magenta fill)
        elx_r = self.regions["elixir"]
        ey1 = max(0, int(elx_r["y"] * sh))
        ey2 = min(sh, max(ey1 + 2, int((elx_r["y"] + elx_r["h"]) * sh)))
        ex1 = max(0, int(elx_r["x"] * sw))
        ex2 = min(sw, max(ex1 + 2, int((elx_r["x"] + elx_r["w"]) * sw)))
        elx_crop = hsv[ey1:ey2, ex1:ex2]
        elixir_magenta = float(
            np.mean(
                (elx_crop[:, :, 0] >= 125)
                & (elx_crop[:, :, 0] <= 179)
                & (elx_crop[:, :, 2] >= 80)
            )
        )
        elixir_dark_track = float(np.mean(elx_crop[:, :, 2] < 75))
        elixir_track_presence = min(1.0, elixir_magenta + elixir_dark_track)

        # 3. Card tray texture/variance across the 4 hand slots
        slot_stds: list[float] = []
        for i in range(1, 5):
            r = self.regions[f"card_{i}"]
            y1 = max(0, int(r["y"] * sh))
            y2 = min(sh, max(y1 + 2, int((r["y"] + r["h"]) * sh)))
            x1 = max(0, int(r["x"] * sw))
            x2 = min(sw, max(x1 + 2, int((r["x"] + r["w"]) * sw)))
            slot_stds.append(float(np.std(gray[y1:y2, x1:x2])))
        mean_slot_std = float(np.mean(slot_stds))

        # 4. Playfield vs deck-collection blue grid
        mid_hsv = hsv[int(0.20 * sh) : int(0.76 * sh), int(0.12 * sw) : int(0.88 * sw)]
        deck_blue_ratio = float(
            np.mean(
                (mid_hsv[:, :, 0] >= 98)
                & (mid_hsv[:, :, 0] <= 118)
                & (mid_hsv[:, :, 1] >= 110)
                & (mid_hsv[:, :, 2] >= 60)
                & (mid_hsv[:, :, 2] <= 185)
            )
        )
        mid_brightness = float(np.median(mid_hsv[:, :, 2]))
        mid_saturation = float(np.mean(mid_hsv[:, :, 1]))

        # 5. Match result overlay check (dimmed arena + bright center/bottom banner)
        center_banner = hsv[int(0.32 * sh) : int(0.55 * sh), int(0.15 * sw) : int(0.85 * sw)]
        banner_gold_or_red = float(
            np.mean(
                ((center_banner[:, :, 0] <= 32) | (center_banner[:, :, 0] >= 165))
                & (center_banner[:, :, 1] >= 130)
                & (center_banner[:, :, 2] >= 150)
            )
        )

        metrics = {
            "global_std": global_std,
            "hud_blue_ratio": hud_blue_ratio,
            "elixir_track_presence": elixir_track_presence,
            "mean_slot_std": mean_slot_std,
            "deck_blue_ratio": deck_blue_ratio,
            "mid_brightness": mid_brightness,
            "mid_saturation": mid_saturation,
            "banner_gold_or_red": banner_gold_or_red,
        }

        # Decision rules (ordered from non-battle screens to valid battle)
        if deck_blue_ratio >= 0.36 and elixir_magenta < 0.15:
            return ScreenClassification(
                screen_type="deck",
                valid_battle=False,
                confidence=min(0.99, 0.6 + deck_blue_ratio * 0.5),
                reason="Deck or card collection screen detected",
                metrics=metrics,
            )

        if mid_brightness < 72.0 and banner_gold_or_red >= 0.12 and mean_slot_std < 38.0:
            return ScreenClassification(
                screen_type="match_result",
                valid_battle=False,
                confidence=0.85,
                reason="Match result or victory/defeat overlay detected",
                metrics=metrics,
            )

        if hud_blue_ratio < 0.25 or mean_slot_std < 18.0 or elixir_track_presence < 0.25:
            return ScreenClassification(
                screen_type="menu",
                valid_battle=False,
                confidence=0.82,
                reason="Battle HUD or card hand tray not detected",
                metrics=metrics,
            )

        # Positive battle screen confirmation
        battle_score = min(
            1.0,
            0.35 * min(1.0, hud_blue_ratio / 0.50)
            + 0.35 * min(1.0, elixir_track_presence / 0.55)
            + 0.30 * min(1.0, mean_slot_std / 45.0),
        )
        return ScreenClassification(
            screen_type="battle",
            valid_battle=True,
            confidence=battle_score,
            reason="Active battle HUD and card tray verified",
            metrics=metrics,
        )
