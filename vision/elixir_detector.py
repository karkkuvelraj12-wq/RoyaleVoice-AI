"""M2 elixir detector calibrated for Clash Royale's 10-segment magenta/pink elixir bar."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class ElixirReading:
    """Structured elixir bar reading with confidence and raw segment fills."""

    elixir: int
    confidence: float
    fill_ratio: float
    segment_fills: list[float]


class ElixirDetector:
    """Detects available elixir [0..10] across the 10-segment elixir bar."""

    def __init__(self, regions_path: Path | None = None) -> None:
        reg_path = regions_path or (ROOT / "assets/regions.json")
        with open(reg_path, encoding="utf-8") as file:
            self.region: dict[str, float] = json.load(file)["elixir"]

    def detect_detailed(self, frame: np.ndarray) -> ElixirReading:
        """Measure per-segment magenta/specular-pink fill and validate 0–10 bounds."""
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            raise ValueError("Empty frame")

        height, width = frame.shape[:2]
        r = self.region
        x = max(0, int(r["x"] * width))
        y = max(0, int(r["y"] * height))
        w = max(1, int(r["w"] * width))
        h = max(1, int(r["h"] * height))

        crop = frame[y : min(height, y + h), x : min(width, x + w)]
        if crop.size == 0 or crop.shape[0] < 4 or crop.shape[1] < 20:
            raise ValueError("Empty elixir region")

        # Focus on the vertical center band to exclude top/bottom borders.
        ch = crop.shape[0]
        band = crop[ch // 4 : max(ch // 4 + 1, (3 * ch) // 4), :]
        hsv = cv2.cvtColor(band, cv2.COLOR_BGR2HSV)
        bgr = band.astype(np.float32)
        b, g, red = bgr[:, :, 0], bgr[:, :, 1], bgr[:, :, 2]

        # Match rich magenta AND bright white-pink specular highlights inside filled bars.
        magenta_hsv = (hsv[:, :, 0] >= 128) & (hsv[:, :, 0] <= 179) & (hsv[:, :, 2] >= 115)
        pink_highlight = (red > 155.0) & (b > 145.0) & ((red + b) > (1.88 * g))
        mask = magenta_hsv | pink_highlight

        col_fill = np.mean(mask, axis=0)
        cw = len(col_fill)

        segment_fills: list[float] = []
        for idx in range(10):
            s = int(idx * cw / 10)
            e = max(s + 1, int((idx + 1) * cw / 10))
            segment_fills.append(float(np.mean(col_fill[s:e])))

        # Elixir fills strictly left-to-right; count contiguous filled segments.
        contiguous_filled = 0
        for seg_val in segment_fills:
            if seg_val >= 0.42:
                contiguous_filled += 1
            else:
                break

        overall_ratio = float(np.mean(col_fill > 0.35))
        elixir = int(np.clip(contiguous_filled, 0, 10))

        # Confidence reflects how sharply filled vs unfilled segments separate.
        margin_scores = [abs(val - 0.42) for val in segment_fills]
        confidence = float(np.clip(np.mean(margin_scores) * 2.2, 0.0, 1.0))

        return ElixirReading(
            elixir=elixir,
            confidence=confidence,
            fill_ratio=overall_ratio,
            segment_fills=segment_fills,
        )

    def detect(self, frame: np.ndarray) -> int:
        """Return integer elixir in [0, 10]."""
        return self.detect_detailed(frame).elixir


if __name__ == "__main__":
    detector = ElixirDetector()
    ref_frame = cv2.imread(str(ROOT / "assets/screenshots/reference.png"))
    if ref_frame is None:
        raise RuntimeError("Reference image missing")
    start = perf_counter()
    reading = detector.detect_detailed(ref_frame)
    latency_ms = (perf_counter() - start) * 1000
    print(f"Detected elixir: {reading.elixir}/10 (conf={reading.confidence:.3f})")
    print("Segments:", [round(s, 3) for s in reading.segment_fills])
    print(f"Detection latency: {latency_ms:.2f} ms")
