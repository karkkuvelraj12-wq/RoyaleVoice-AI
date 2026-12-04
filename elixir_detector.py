
import cv2
import numpy as np
import json
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]


class ElixirDetector:

    def __init__(self):
        with open(ROOT / "assets/regions.json") as file:
            self.region = json.load(file)["elixir"]

    def detect(self, frame):
        height, width = frame.shape[:2]

        r = self.region

        x = int(r["x"] * width)
        y = int(r["y"] * height)
        w = int(r["w"] * width)
        h = int(r["h"] * height)

        crop = frame[y:y+h, x:x+w]

        if crop.size == 0:
            raise ValueError("Empty elixir region")

        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)

        lower = np.array([135, 90, 170])
        upper = np.array([179, 255, 255])

        mask = cv2.inRange(hsv, lower, upper)

        # Ignore the top and bottom borders.
        h = mask.shape[0]
        center = mask[h//4:max(h//4+1, 3*h//4), :]

        column_fill = np.mean(center > 0, axis=0)

        filled = np.count_nonzero(column_fill > 0.5)

        ratio = filled / crop.shape[1]

        elixir = int(np.clip(
            np.floor(ratio * 10), 0, 10
        ))

        return elixir


if __name__ == "__main__":

    print("RoyaleVoice M2 - Improved Elixir Detection")

    detector = ElixirDetector()

    frame = cv2.imread(
        str(ROOT / "assets/screenshots/reference.png")
    )

    if frame is None:
        raise RuntimeError("Reference image missing")

    start = perf_counter()

    elixir = detector.detect(frame)

    latency = (perf_counter() - start) * 1000

    print(f"Detected elixir: {elixir}/10")
    print(f"Detection latency: {latency:.2f} ms")
