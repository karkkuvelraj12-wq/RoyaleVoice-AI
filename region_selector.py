
import cv2
import json
from pathlib import Path
from vision.screen_capture import capture_screen

ROOT = Path(__file__).resolve().parents[1]


def main():
    print("RoyaleVoice M2 - Region Selector")

    frame = capture_screen()

    height, width = frame.shape[:2]

    preview_width = 260
    scale = preview_width / width

    preview = cv2.resize(
        frame,
        (preview_width, int(height * scale))
    )

    regions = {}

    names = [
        "card_1",
        "card_2",
        "card_3",
        "card_4",
        "elixir"
    ]

    for name in names:
        print(f"\nSelect region: {name}")
        print("Drag a rectangle and press ENTER")

        x, y, w, h = cv2.selectROI(
            "Select " + name,
            preview,
            showCrosshair=True,
            fromCenter=False
        )

        cv2.destroyAllWindows()

        if w == 0 or h == 0:
            print("Selection cancelled.")
            return

        regions[name] = {
            "x": x / preview.shape[1],
            "y": y / preview.shape[0],
            "w": w / preview.shape[1],
            "h": h / preview.shape[0]
        }

        print(f"{name} saved")

    output = ROOT / "assets" / "regions.json"

    output.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with open(output, "w") as file:
        json.dump(regions, file, indent=4)

    screenshot = ROOT / "assets" / "screenshots" / "reference.png"

    screenshot.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    cv2.imwrite(str(screenshot), frame)

    print("\nAll 5 regions saved successfully!")
    print("Configuration:", output)


if __name__ == "__main__":
    main()
