
import cv2
import json
from pathlib import Path
from time import perf_counter, sleep

from vision.vision_engine import VisionEngine

ROOT = Path(__file__).resolve().parents[1]


def main():
    engine = VisionEngine()

    folder = ROOT / "assets/screenshots"

    print("RoyaleVoice M2 - Vision Test")
    print("Press Q to stop")

    try:
        while True:
            paths = sorted(folder.glob("*.png"))

            if not paths:
                print("No test images found")
                break

            for path in paths:
                start = perf_counter()

                frame = cv2.imread(str(path))

                if frame is None:
                    continue

                state = engine.get_game_state(frame)

                total_ms = (
                    perf_counter() - start
                ) * 1000

                print(json.dumps(state))
                print(f"Total: {total_ms:.2f} ms")

                height, width = frame.shape[:2]

                preview = cv2.resize(
                    frame,
                    (260, int(height * 260 / width))
                )

                cv2.putText(
                    preview,
                    f"Elixir: {state['elixir']}/10",
                    (10, 25),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (255, 0, 255),
                    2
                )

                cv2.imshow(
                    "RoyaleVoice Vision Test",
                    preview
                )

                if cv2.waitKey(500) & 0xFF == ord("q"):
                    return

            sleep(0.1)

    except KeyboardInterrupt:
        print("Testing stopped")

    finally:
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
