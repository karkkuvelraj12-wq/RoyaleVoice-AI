
import cv2
import json
from pathlib import Path
from time import perf_counter

from vision.card_detector import CardDetector
from vision.elixir_detector import ElixirDetector

ROOT = Path(__file__).resolve().parents[1]


class VisionEngine:

    def __init__(self):
        self.card_detector = CardDetector()
        self.elixir_detector = ElixirDetector()
        self.last_latency_ms = None

    def get_game_state(self, frame):
        if frame is None or frame.size == 0:
            raise ValueError("Invalid frame")

        start = perf_counter()

        hand = self.card_detector.detect(frame)
        elixir = self.elixir_detector.detect(frame)

        self.last_latency_ms = round(
            (perf_counter() - start) * 1000, 2
        )

        return {
            "elixir": elixir,
            "hand": hand
        }


def main():
    print("RoyaleVoice M2 - Combined Vision Engine")

    engine = VisionEngine()

    frame = cv2.imread(
        str(ROOT / "assets/screenshots/reference.png")
    )

    if frame is None:
        raise RuntimeError("Reference image missing")

    state = engine.get_game_state(frame)

    print("\nGame State:")
    print(json.dumps(state, indent=4))

    print(
        f"\nProcessing latency: "
        f"{engine.last_latency_ms} ms"
    )


if __name__ == "__main__":
    main()
