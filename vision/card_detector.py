"""M2 card detector supporting multi-template, grayed-out cards, and offset tolerance."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Any

import cv2
import numpy as np

from shared.catalog import canonicalize_card_name

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]

THRESHOLD = 0.72
MIN_MARGIN = 0.06
GRAY_SATURATION_THRESHOLD = 42.0

_CLAHE = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))

# Template core is smaller than search crop so matchTemplate slides ±6 px smoothly.
_SEARCH_SIZE = (80, 100)
_SEARCH_CROP_SLICE = (slice(12, 88), slice(7, 73))  # 66 x 76
_TEMPLATE_CORE_SLICE = (slice(18, 82), slice(13, 67))  # 54 x 64


@dataclass(frozen=True)
class CardMatch:
    """Detailed per-slot recognition output with confidence and grayed-out state."""

    slot: int
    card: str
    confidence: float
    second_best_score: float
    margin: float
    grayed_out: bool
    rejected_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize card match for WebSocket telemetry and dashboard display."""
        return {
            "slot": self.slot,
            "card": self.card,
            "confidence": round(self.confidence, 3),
            "margin": round(self.margin, 3),
            "grayed_out": self.grayed_out,
            "rejected_reason": self.rejected_reason,
        }


def preprocess_search_crop(image: np.ndarray) -> np.ndarray:
    """Preprocess a card slot crop into a standardized CLAHE-normalized search window."""
    resized = cv2.resize(image, _SEARCH_SIZE, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
    cropped = gray[_SEARCH_CROP_SLICE[0], _SEARCH_CROP_SLICE[1]]
    enhanced = _CLAHE.apply(cropped)
    return cv2.GaussianBlur(enhanced, (3, 3), 0)


def preprocess_template(image: np.ndarray) -> np.ndarray:
    """Preprocess a template image into the smaller inner core for offset-tolerant matching."""
    resized = cv2.resize(image, _SEARCH_SIZE, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
    cropped = gray[_TEMPLATE_CORE_SLICE[0], _TEMPLATE_CORE_SLICE[1]]
    enhanced = _CLAHE.apply(cropped)
    return cv2.GaussianBlur(enhanced, (3, 3), 0)


def is_crop_grayed_out(crop_bgr: np.ndarray) -> bool:
    """Detect whether a card crop appears desaturated/grayed-out (e.g., low elixir)."""
    if crop_bgr.size == 0:
        return False
    resized = cv2.resize(crop_bgr, _SEARCH_SIZE, interpolation=cv2.INTER_AREA)
    core = resized[18:82, 13:67]
    hsv = cv2.cvtColor(core, cv2.COLOR_BGR2HSV)
    mean_sat = float(np.mean(hsv[:, :, 1]))
    return mean_sat < GRAY_SATURATION_THRESHOLD


class CardDetector:
    """Recognizes cards in the 4 hand slots using cached multi-templates."""

    def __init__(
        self,
        regions_path: Path | None = None,
        cards_dir: Path | None = None,
        threshold: float = THRESHOLD,
        min_margin: float = MIN_MARGIN,
    ) -> None:
        self.threshold = float(threshold)
        self.min_margin = float(min_margin)
        reg_path = regions_path or (ROOT / "assets/regions.json")
        tpl_dir = cards_dir or (ROOT / "assets/cards")

        with open(reg_path, encoding="utf-8") as file:
            self.regions: dict[str, dict[str, float]] = json.load(file)

        self.templates: dict[str, list[np.ndarray]] = {}
        self._load_templates(tpl_dir)

    def _load_templates(self, tpl_dir: Path) -> None:
        if not tpl_dir.exists():
            logger.warning("Card template directory not found: %s", tpl_dir)
            return

        for path in sorted(tpl_dir.glob("*.png")):
            image = cv2.imread(str(path))
            if image is None or image.size == 0:
                logger.warning("Skipping unreadable card template: %s", path.name)
                continue
            raw_name = path.stem.split("__", 1)[0].replace("_", " ")
            canonical = canonicalize_card_name(raw_name) or raw_name
            self.templates.setdefault(canonical, []).append(preprocess_template(image))

    def detect_detailed(self, frame: np.ndarray | None) -> list[CardMatch]:
        """Detect cards across all 4 slots with confidence, margin, and grayed-out status."""
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return [
                CardMatch(i, "Unknown", 0.0, 0.0, 0.0, False, "Empty frame")
                for i in range(1, 5)
            ]

        if not self.templates:
            return [
                CardMatch(i, "Unknown", 0.0, 0.0, 0.0, False, "No templates loaded")
                for i in range(1, 5)
            ]

        height, width = frame.shape[:2]
        results: list[CardMatch] = []

        for i in range(1, 5):
            r = self.regions[f"card_{i}"]
            x = max(0, int(r["x"] * width))
            y = max(0, int(r["y"] * height))
            w = max(1, int(r["w"] * width))
            h = max(1, int(r["h"] * height))

            crop_bgr = frame[y : min(height, y + h), x : min(width, x + w)]
            if crop_bgr.size == 0 or crop_bgr.shape[0] < 10 or crop_bgr.shape[1] < 10:
                results.append(
                    CardMatch(i, "Unknown", 0.0, 0.0, 0.0, False, "Empty slot crop")
                )
                continue

            grayed = is_crop_grayed_out(crop_bgr)
            search_crop = preprocess_search_crop(crop_bgr)

            if float(search_crop.std()) < 2.0:
                results.append(
                    CardMatch(i, "Unknown", 0.0, 0.0, 0.0, grayed, "Blank slot crop")
                )
                continue

            matches: list[tuple[float, str]] = []
            for name, tpls in self.templates.items():
                best_for_card = max(
                    float(cv2.matchTemplate(search_crop, tpl, cv2.TM_CCOEFF_NORMED).max())
                    for tpl in tpls
                )
                matches.append((best_for_card, name))

            matches.sort(reverse=True)
            best_score, best_name = matches[0]
            second_score = matches[1][0] if len(matches) > 1 else 0.0
            margin = best_score - second_score

            rejected_reason: str | None = None
            resolved_name = best_name
            if best_score < self.threshold:
                resolved_name = "Unknown"
                rejected_reason = f"Below confidence threshold ({best_score:.3f} < {self.threshold:.2f})"
            elif len(matches) > 1 and margin < self.min_margin:
                resolved_name = "Unknown"
                rejected_reason = f"Ambiguous margin ({margin:.3f} < {self.min_margin:.2f})"

            results.append(
                CardMatch(
                    slot=i,
                    card=resolved_name,
                    confidence=max(0.0, min(1.0, best_score)),
                    second_best_score=max(0.0, min(1.0, second_score)),
                    margin=margin,
                    grayed_out=grayed,
                    rejected_reason=rejected_reason,
                )
            )

        return results

    def detect(self, frame: np.ndarray | None) -> list[str]:
        """Return list of 4 recognized card names (or 'Unknown') in slot order."""
        return [match.card for match in self.detect_detailed(frame)]


if __name__ == "__main__":
    detector = CardDetector()
    ref_frame = cv2.imread(str(ROOT / "assets/screenshots/reference.png"))
    if ref_frame is None:
        raise RuntimeError("Reference image missing")
    start = perf_counter()
    detailed = detector.detect_detailed(ref_frame)
    latency_ms = (perf_counter() - start) * 1000
    for item in detailed:
        print(
            f"Slot {item.slot}: {item.card} | Conf: {item.confidence:.3f} "
            f"| Margin: {item.margin:.3f} | Grayed: {item.grayed_out}"
        )
    print(f"Detection latency: {latency_ms:.2f} ms")
