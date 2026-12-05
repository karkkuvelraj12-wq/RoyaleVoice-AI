"""Offline spoken feedback engine with acoustic echo-prevention gating."""

from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Protocol

logger = logging.getLogger(__name__)


class TTSBackend(Protocol):
    """Protocol for offline speech synthesis backends."""

    def speak_blocking(self, text: str) -> None:
        """Speak text synchronously."""


class Pyttsx3Backend:
    """Offline SAPI5 / eSpeak synthesis backend via pyttsx3."""

    def __init__(self, rate: int = 185, volume: float = 0.9) -> None:
        import pyttsx3

        self._engine = pyttsx3.init()
        self._engine.setProperty("rate", rate)
        self._engine.setProperty("volume", volume)

    def speak_blocking(self, text: str) -> None:
        self._engine.say(text)
        self._engine.runAndWait()


class SpeechFeedbackEngine:
    """Non-blocking offline voice feedback with microphone mute guard window."""

    def __init__(
        self,
        enabled: bool = True,
        guard_seconds: float = 0.45,
        backend: TTSBackend | None = None,
        max_queue: int = 8,
    ) -> None:
        self.enabled = enabled
        self.guard_seconds = max(0.0, float(guard_seconds))
        self._backend = backend
        self._backend_init_attempted = backend is not None
        self._queue: queue.Queue[str] = queue.Queue(maxsize=max_queue)
        self._speaking = threading.Event()
        self._guard_until = 0.0
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        self.spoken_history: list[str] = []

        if self.enabled:
            self._start_worker()

    def _start_worker(self) -> None:
        if self._worker is not None and self._worker.is_alive():
            return
        self._stop_event.clear()
        self._worker = threading.Thread(
            target=self._run,
            name="royalevoice-tts",
            daemon=True,
        )
        self._worker.start()

    def _ensure_backend(self) -> TTSBackend | None:
        if self._backend is not None:
            return self._backend
        if self._backend_init_attempted:
            return None
        self._backend_init_attempted = True
        try:
            self._backend = Pyttsx3Backend()
        except Exception as exc:
            logger.warning("Offline TTS unavailable (%s); continuing with silent feedback", exc)
            self._backend = None
        return self._backend

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                text = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                self._speaking.set()
                backend = self._ensure_backend()
                if backend is not None:
                    backend.speak_blocking(text)
            except Exception as exc:
                logger.warning("TTS synthesis error: %s", exc)
            finally:
                with self._lock:
                    self._guard_until = time.monotonic() + self.guard_seconds
                self._speaking.clear()
                self._queue.task_done()

    def is_mic_muted(self, now: float | None = None) -> bool:
        """Return True while TTS is speaking or within the post-speech guard window."""
        if not self.enabled:
            return False
        if self._speaking.is_set():
            return True
        ts = time.monotonic() if now is None else now
        with self._lock:
            return ts < self._guard_until

    def set_enabled(self, enabled: bool) -> None:
        """Enable or disable spoken feedback."""
        self.enabled = bool(enabled)
        if self.enabled:
            self._start_worker()

    def speak(self, text: str) -> bool:
        """Queue a short spoken confirmation or error message without blocking."""
        clean = " ".join(str(text).split())[:160]
        if not clean or not self.enabled:
            return False
        self.spoken_history.append(clean)
        if len(self.spoken_history) > 50:
            self.spoken_history = self.spoken_history[-50:]
        # Immediately engage guard window before worker picks up item to avoid race
        with self._lock:
            self._guard_until = max(self._guard_until, time.monotonic() + 0.25)
        try:
            self._queue.put_nowait(clean)
            return True
        except queue.Full:
            # Drop oldest queued message to keep feedback fresh
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(clean)
                return True
            except queue.Full:
                return False

    def speak_result(self, success: bool, detail: str) -> bool:
        """Speak concise accessible success or failure feedback."""
        prefix = "Deployed" if success else "Blocked"
        return self.speak(f"{prefix}. {detail}")

    def close(self) -> None:
        """Stop the TTS worker cleanly."""
        self._stop_event.set()
        if self._worker is not None and self._worker.is_alive():
            self._worker.join(timeout=1.5)
        self._speaking.clear()
