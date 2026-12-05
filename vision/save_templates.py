"""Interactive tool to save labeled card templates from live screen capture."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import cv2

from shared.catalog import CANONICAL_CARDS
from vision.screen_capture import capture_screen

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    """Capture screen and interactively save card crops into assets/cards."""
    print("RoyaleVoice - Live Template Creator")
    frame = capture_screen()
    if frame is None or frame.size == 0:
        raise RuntimeError("Screen capture failed")

    with open(ROOT / "assets/regions.json", encoding="utf-8") as file:
        regions = json.load(file)

    height, width = frame.shape[:2]
    folder = ROOT / "assets/cards"
    folder.mkdir(parents=True, exist_ok=True)

    for i in range(1, 5):
        r = regions[f"card_{i}"]
        x = int(r["x"] * width)
        y = int(r["y"] * height)
        w = int(r["w"] * width)
        h = int(r["h"] * height)
        card = frame[y : y + h, x : x + w]
        if card.size == 0:
            continue

        cv2.imshow("Current Card", cv2.resize(card, (240, 300)))
        cv2.waitKey(1)

        print("\nSelect card name:")
        for index, name in enumerate(CANONICAL_CARDS, 1):
            print(f"{index}. {name}")
        print("0. Skip")

        choice = input(f"Card slot {i}: ").strip()
        if choice.isdigit():
            idx = int(choice)
            if 1 <= idx <= len(CANONICAL_CARDS):
                name = CANONICAL_CARDS[idx - 1]
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                filename = f"{name.replace(' ', '_')}__{timestamp}.png"
                if cv2.imwrite(str(folder / filename), card):
                    print("Saved:", filename)
                else:
                    print("Failed to save:", filename)
        cv2.destroyAllWindows()

    print("\nTemplate creation completed!")


if __name__ == "__main__":
    main()
