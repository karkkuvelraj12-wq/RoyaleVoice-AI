
import cv2
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

folder = ROOT / "assets/cards"
folder.mkdir(parents=True, exist_ok=True)

with open(ROOT / "assets/regions.json") as file:
    regions = json.load(file)

path = input("Enter simulator screenshot path: ")
path = path.strip().strip('"')

frame = cv2.imread(path)

if frame is None:
    raise RuntimeError("Screenshot not found")

height, width = frame.shape[:2]

for i in range(1, 5):

    r = regions[f"card_{i}"]

    x = int(r["x"] * width)
    y = int(r["y"] * height)
    w = int(r["w"] * width)
    h = int(r["h"] * height)

    card = frame[y:y+h, x:x+w]

    if card.size == 0:
        continue

    cv2.imshow("Card Preview", card)
    cv2.waitKey(1)

    name = input(
        f"Card {i} name (Enter to skip): "
    ).strip()

    if name:
        filename = name.replace(" ", "_") + ".png"
        output = folder / filename

        if output.exists():
            print("Template already exists. Skipping.")
        else:
            cv2.imwrite(str(output), card)
            print("Saved:", filename)

    cv2.destroyAllWindows()

print("\nTotal templates:", len(list(folder.glob("*.png"))))
print("Template collection completed.")
