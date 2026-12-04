
import cv2
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

frame = cv2.imread(
    str(ROOT / "assets/screenshots/collection.png")
)

if frame is None:
    raise RuntimeError("Screenshot not found")

h, w = frame.shape[:2]

preview = cv2.resize(
    frame, (280, int(h * 280 / w))
)

cards = ["Knight", "Archers", "Musketeer", "Giant"]

for name in cards:

    print("Select:", name)

    x, y, w, h = cv2.selectROI(
        name, preview, False, False
    )

    cv2.destroyAllWindows()

    if w == 0 or h == 0:
        print("Selection cancelled")
        break

    crop = preview[y:y+h, x:x+w]

    path = ROOT / "assets/cards" / (name + ".png")

    cv2.imwrite(str(path), crop)

    print("Saved:", name)

print("Finished")
