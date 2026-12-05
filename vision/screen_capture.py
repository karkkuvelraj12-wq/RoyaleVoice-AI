"""Read-only screen capture with single-flight locking, MSS/ADB support, and frame buffering."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import cv2
import numpy as np

MAX_CAPTURE_BYTES = 25 * 1024 * 1024  # 25 MB safety cap on screencap PNG


@dataclass(frozen=True)
class FrameSnapshot:
    """Buffered screenshot frame with capture timestamp and latency metadata."""

    frame: np.ndarray
    timestamp_monotonic: float
    captured_at: str
    capture_latency_ms: float
    source: str
    frame_id: int


def _capture_adb() -> np.ndarray:
    adb_path = shutil.which("adb")
    if not adb_path:
        raise RuntimeError("ADB executable not found on PATH")

    result = subprocess.run(
        [adb_path, "exec-out", "screencap", "-p"],
        capture_output=True,
        timeout=5,
        shell=False,
        check=False,
    )
    if result.returncode != 0:
        err = result.stderr.decode(errors="replace").strip()
        raise RuntimeError(err or f"ADB screencap failed with exit code {result.returncode}")

    if len(result.stdout) > MAX_CAPTURE_BYTES:
        raise RuntimeError("Captured frame exceeded maximum allowed size")

    image = np.frombuffer(result.stdout, dtype=np.uint8)
    frame = cv2.imdecode(image, cv2.IMREAD_COLOR)
    if frame is None or frame.size == 0:
        raise RuntimeError("Unable to decode ADB screenshot")
    return frame


def _capture_mss(monitor_index: int = 1, region: dict[str, int] | None = None) -> np.ndarray:
    import mss

    with mss.mss() as sct:
        target: Any = region if region is not None else sct.monitors[monitor_index]
        raw = sct.grab(target)
        bgra = np.asarray(raw, dtype=np.uint8)
        return cv2.cvtColor(bgra, cv2.COLOR_BGRA2BGR)


class ScreenCaptureManager:
    """Single-flight, buffered read-only capture manager avoiding competing processes."""

    def __init__(
        self,
        backend: str = "adb",
        cache_ttl_ms: float = 150.0,
        buffer_size: int = 4,
        mss_monitor: int = 1,
        mss_region: dict[str, int] | None = None,
    ) -> None:
        if backend not in ("adb", "mss"):
            raise ValueError("Capture backend must be 'adb' or 'mss'")
        self.backend = backend
        self.cache_ttl_sec = max(0.0, float(cache_ttl_ms) / 1000.0)
        self.mss_monitor = mss_monitor
        self.mss_region = mss_region
        self._lock = threading.Lock()
        self._buffer: deque[FrameSnapshot] = deque(maxlen=max(1, int(buffer_size)))
        self._frame_counter = 0

    def capture(self, *, force_refresh: bool = False) -> FrameSnapshot:
        """Capture a fresh frame or return a recent buffered frame within cache_ttl."""
        with self._lock:
            now = time.monotonic()
            if (
                not force_refresh
                and self._buffer
                and (now - self._buffer[-1].timestamp_monotonic) < self.cache_ttl_sec
            ):
                return self._buffer[-1]

            start = time.perf_counter()
            if self.backend == "mss":
                frame = _capture_mss(self.mss_monitor, self.mss_region)
            else:
                frame = _capture_adb()
            capture_ms = round((time.perf_counter() - start) * 1000, 2)

            self._frame_counter += 1
            snap = FrameSnapshot(
                frame=frame,
                timestamp_monotonic=time.monotonic(),
                captured_at=datetime.now(UTC).isoformat(),
                capture_latency_ms=capture_ms,
                source=f"live_{self.backend}",
                frame_id=self._frame_counter,
            )
            self._buffer.append(snap)
            return snap

    def latest(self) -> FrameSnapshot | None:
        """Return the most recently buffered frame without triggering capture."""
        with self._lock:
            return self._buffer[-1] if self._buffer else None

    def clear(self) -> None:
        """Release buffered frames."""
        with self._lock:
            self._buffer.clear()


_DEFAULT_CAPTURE_MANAGER = ScreenCaptureManager(backend="adb")


def capture_screen(backend: str = "adb", *, force_refresh: bool = True) -> np.ndarray:
    """Backward-compatible single-frame read-only capture helper."""
    if backend == _DEFAULT_CAPTURE_MANAGER.backend:
        return _DEFAULT_CAPTURE_MANAGER.capture(force_refresh=force_refresh).frame
    return ScreenCaptureManager(backend=backend).capture(force_refresh=True).frame


def main() -> None:
    """Interactive capture preview CLI."""
    manager = ScreenCaptureManager(backend="adb")
    print("RoyaleVoice M2 - Screen Capture (Press Q to exit)")
    try:
        while True:
            snap = manager.capture(force_refresh=True)
            height, width = snap.frame.shape[:2]
            preview = cv2.resize(snap.frame, (360, int(height * 360 / width)))
            cv2.putText(
                preview,
                f"Capture: {snap.capture_latency_ms:.1f} ms",
                (10, 25),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 255, 0),
                1,
            )
            cv2.imshow("RoyaleVoice M2 Vision", preview)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
