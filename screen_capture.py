
import cv2
import numpy as np
import subprocess
from time import perf_counter


def capture_screen():
    result = subprocess.run(
        ["adb", "exec-out", "screencap", "-p"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=5
    )

    if result.returncode != 0:
        raise RuntimeError(
            result.stderr.decode(errors="replace")
        )

    image = np.frombuffer(result.stdout, dtype=np.uint8)
    frame = cv2.imdecode(image, cv2.IMREAD_COLOR)

    if frame is None:
        raise RuntimeError("Unable to capture screen")

    return frame


def main():
    print("RoyaleVoice M2 - Screen Capture")
    print("Press Q to exit")

    try:
        while True:
            start = perf_counter()

            frame = capture_screen()

            latency = (perf_counter() - start) * 1000

            height, width = frame.shape[:2]

            preview = cv2.resize(
                frame,
                (360, int(height * 360 / width))
            )

            cv2.putText(
                preview,
                f"Capture: {latency:.1f} ms",
                (10, 25),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 255, 0),
                1
            )

            cv2.imshow("RoyaleVoice M2 Vision", preview)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    except Exception as error:
        print("Error:", error)

    finally:
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
