"""M2 combined vision engine with screen classification, confidence, and timestamps."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Any

import cv2
import numpy as np

from vision.card_detector import CardDetector
from vision.elixir_detector import ElixirDetector
from vision.screen_classifier import ScreenClassifier

ROOT = Path(__file__).resolve().parents[1]


class VisionEngine:
    """Combines screen-state verification, card recognition, and elixir detection."""

    def __init__(
        self,
        regions_path: Path | None = None,
        cards_dir: Path | None = None,
        max_snapshot_age_ms: float = 2500.0,
    ) -> None:
        self.card_detector = CardDetector(regions_path=regions_path, cards_dir=cards_dir)
        self.elixir_detector = ElixirDetector(regions_path=regions_path)
        self.screen_classifier = ScreenClassifier(self.card_detector.regions)
        self.max_snapshot_age_ms = float(max_snapshot_age_ms)
        self.last_latency_ms: float | None = None
        self._snapshot_seq = 0

    def get_game_state(
        self,
        frame: np.ndarray | None,
        *,
        capture_latency_ms: float | None = None,
        source: str = "reference",
        captured_monotonic: float | None = None,
    ) -> dict[str, Any]:
        """Extract validated game state snapshot with screen check, confidences, and timestamps."""
        start = perf_counter()
        self._snapshot_seq += 1
        now_iso = datetime.now(UTC).isoformat()
        now_mono = time.monotonic() if captured_monotonic is None else captured_monotonic

        classification = self.screen_classifier.classify(frame)
        if not classification.valid_battle or frame is None:
            inference_ms = round((perf_counter() - start) * 1000, 2)
            self.last_latency_ms = inference_ms
            return {
                "snapshot_id": self._snapshot_seq,
                "timestamp": now_iso,
                "timestamp_monotonic": now_mono,
                "source": source,
                "valid": False,
                "screen_type": classification.screen_type,
                "screen_confidence": round(classification.confidence, 3),
                "reason": classification.reason,
                "elixir": 0,
                "elixir_confidence": 0.0,
                "hand": ["Unknown", "Unknown", "Unknown", "Unknown"],
                "card_details": [],
                "capture_latency_ms": capture_latency_ms,
                "inference_latency_ms": inference_ms,
                "latency_ms": inference_ms,
            }

        card_matches = self.card_detector.detect_detailed(frame)
        elixir_reading = self.elixir_detector.detect_detailed(frame)

        inference_ms = round((perf_counter() - start) * 1000, 2)
        self.last_latency_ms = inference_ms

        hand = [m.card for m in card_matches]
        return {
            "snapshot_id": self._snapshot_seq,
            "timestamp": now_iso,
            "timestamp_monotonic": now_mono,
            "source": source,
            "valid": True,
            "screen_type": classification.screen_type,
            "screen_confidence": round(classification.confidence, 3),
            "reason": classification.reason,
            "elixir": elixir_reading.elixir,
            "elixir_confidence": round(elixir_reading.confidence, 3),
            "hand": hand,
            "card_details": [m.to_dict() for m in card_matches],
            "capture_latency_ms": capture_latency_ms,
            "inference_latency_ms": inference_ms,
            "latency_ms": inference_ms,
        }

    def is_snapshot_fresh(
        self,
        snapshot: dict[str, Any],
        now_monotonic: float | None = None,
        max_age_ms: float | None = None,
    ) -> bool:
        """Verify snapshot validity and freshness against max_age_ms."""
        if not isinstance(snapshot, dict) or not snapshot.get("valid", False):
            return False
        if snapshot.get("screen_type") != "battle":
            return False
        ts_mono = snapshot.get("timestamp_monotonic")
        if not isinstance(ts_mono, (int, float)):
            return False
        now = time.monotonic() if now_monotonic is None else now_monotonic
        limit = self.max_snapshot_age_ms if max_age_ms is None else max_age_ms
        age_ms = (now - float(ts_mono)) * 1000.0
        return 0.0 <= age_ms <= limit


def main() -> None:
    """Verify combined vision engine against reference battle image."""
    print("RoyaleVoice M2 - Combined Vision Engine")
    engine = VisionEngine()
    frame = cv2.imread(str(ROOT / "assets/screenshots/reference.png"))
    if frame is None:
        raise RuntimeError("Reference image missing")
    state = engine.get_game_state(frame, capture_latency_ms=0.0, source="reference")
    print("\nGame State:")
    print(json.dumps(state, indent=2))
    print(f"\nInference latency: {engine.last_latency_ms} ms")


if __name__ == "__main__":
    main()
