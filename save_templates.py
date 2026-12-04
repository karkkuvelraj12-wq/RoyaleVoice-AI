
import cv2
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

frame = cv2.imread(
    str(ROOT / "assets/screenshots/reference.png")
)

if frame is None:
    raise RuntimeError("Reference screenshot not found")

with open(ROOT / "assets/regions.json") as file:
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

    card = frame[y:y+h, x:x+w]

    cv2.imshow("Card", card)
    cv2.waitKey(1)

    name = input(f"Enter card {i} name: ").strip()

    if name:
        filename = name.replace(" ", "_") + ".png"
        cv2.imwrite(str(folder / filename), card)
        print("Saved:", filename)

    cv2.destroyAllWindows()

print("Template creation completed")
