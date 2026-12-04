
import cv2
import json
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]

THRESHOLD = 0.75
MIN_MARGIN = 0.08


def preprocess(image):
    image = cv2.resize(image, (80, 100))

    gray = cv2.cvtColor(
        image, cv2.COLOR_BGR2GRAY
    )

    gray = gray[15:85, 10:70]

    gray = cv2.equalizeHist(gray)

    return gray


class CardDetector:

    def __init__(self):
        with open(ROOT / "assets/regions.json") as file:
            self.regions = json.load(file)

        self.templates = {}

        for path in (ROOT / "assets/cards").glob("*.png"):
            image = cv2.imread(str(path))

            if image is not None:
                name = path.stem.replace("_", " ")
                self.templates[name] = preprocess(image)

        if not self.templates:
            raise RuntimeError("No card templates found")

        print("Templates loaded:", len(self.templates))

    def detect(self, frame):
        height, width = frame.shape[:2]
        hand = []

        for i in range(1, 5):

            r = self.regions[f"card_{i}"]

            x = int(r["x"] * width)
            y = int(r["y"] * height)
            w = int(r["w"] * width)
            h = int(r["h"] * height)

            crop = frame[y:y+h, x:x+w]

            if crop.size == 0:
                hand.append("Unknown")
                continue

            crop = preprocess(crop)

            if crop.std() < 2:
                hand.append("Unknown")
                continue

            matches = []

            for name, template in self.templates.items():

                result = cv2.matchTemplate(
                    crop,
                    template,
                    cv2.TM_CCOEFF_NORMED
                )

                score = float(result.max())
                matches.append((score, name))

            matches.sort(reverse=True)

            best_score, best_name = matches[0]

            second_score = (
                matches[1][0]
                if len(matches) > 1 else -1
            )

            margin = best_score - second_score

            if best_score < THRESHOLD:
                best_name = "Unknown"

            elif margin < MIN_MARGIN:
                best_name = "Unknown"

            hand.append(best_name)

        return hand


if __name__ == "__main__":

    print("RoyaleVoice M2 - Improved Card Detection")

    detector = CardDetector()

    frame = cv2.imread(
        str(ROOT / "assets/screenshots/reference.png")
    )

    if frame is None:
        raise RuntimeError("Reference image missing")

    start = perf_counter()

    hand = detector.detect(frame)

    latency = (perf_counter() - start) * 1000

    for i, name in enumerate(hand, 1):
        print(f"Slot {i}: {name}")

    print("\nDetected cards:", hand)
    print(f"Detection latency: {latency:.2f} ms")
