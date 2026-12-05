"""M1 persistent offline Faster-Whisper voice engine."""

from __future__ import annotations

import logging
import math
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from faster_whisper import WhisperModel

from shared.catalog import CANONICAL_CARDS, CANONICAL_LOCATIONS
from voice.audio_utils import (
    AdaptiveNoiseTracker,
    MicDeviceInfo,
    SpeechSegmenter,
    get_sounddevice,
    list_compatible_microphones,
    select_microphone,
)
from voice.command_parser import (
    CommandDeduplicator,
    DeployCommand,
    parse_commands_detailed,
)
from voice.feedback import SpeechFeedbackEngine

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL_DIR = ROOT / "models"
ALLOWED_MODELS: tuple[str, ...] = ("base.en", "small.en")
SAMPLE_RATE = 16000
BLOCK_SIZE = 1600  # 100 ms blocks at 16 kHz

GAME_PROMPT = (
    "RoyaleVoice Clash Royale voice commands. "
    + ", ".join(CANONICAL_CARDS)
    + ". "
    + ", ".join(CANONICAL_LOCATIONS)
    + ". Drop, deploy, place, cast, then."
)
GAME_HOTWORDS = ", ".join(
    list(CANONICAL_CARDS)
    + ["Mini Pekka", "Valk"]
    + list(CANONICAL_LOCATIONS)
    + ["drop", "deploy", "place", "cast", "then"]
)


@dataclass(frozen=True)
class VoiceConfig:
    """Runtime configuration for M1 offline voice recognition."""

    model_name: str = "base.en"
    device: int | str | None = None
    min_confidence: float = 0.45
    max_no_speech_prob: float = 0.65
    cooldown_seconds: float = 2.5
    tts_enabled: bool = True
    allow_fuzzy: bool = False


@dataclass(frozen=True)
class VoiceTranscription:
    """Result produced from a single recognized speech utterance."""

    transcript: str
    commands: list[DeployCommand]
    confidence: float
    no_speech_prob: float
    latency_ms: float
    rejected_reason: str | None = None
    control_intent: str | None = None
    is_duplicate: bool = False

    def to_payload(self) -> dict[str, Any]:
        """Serialize transcription into WebSocket message payload."""
        return {
            "type": "voice",
            "transcript": self.transcript,
            "commands": self.commands,
            "confidence": round(self.confidence, 3),
            "no_speech_prob": round(self.no_speech_prob, 3),
            "speech_latency_ms": round(self.latency_ms, 2),
            "rejected_reason": self.rejected_reason,
            "control_intent": self.control_intent,
            "is_duplicate": self.is_duplicate,
        }


def compute_segment_confidence(segments: list[Any]) -> tuple[float, float]:
    """Compute bounded speech confidence [0, 1] and worst no_speech_prob from Whisper segments."""
    if not segments:
        return 0.0, 1.0
    avg_logprobs = [
        float(getattr(seg, "avg_logprob", -1.5))
        for seg in segments
    ]
    no_speech_probs = [
        float(getattr(seg, "no_speech_prob", 0.0))
        for seg in segments
    ]
    mean_logprob = sum(avg_logprobs) / len(avg_logprobs)
    confidence = max(0.0, min(1.0, math.exp(mean_logprob)))
    worst_no_speech = max(0.0, min(1.0, max(no_speech_probs)))
    return confidence, worst_no_speech


class OfflineVoiceEngine:
    """Keeps Faster-Whisper warm across listening sessions and emits parsed commands."""

    def __init__(
        self,
        config: VoiceConfig | None = None,
        model_dir: Path = DEFAULT_MODEL_DIR,
        feedback: SpeechFeedbackEngine | None = None,
        model_factory: Callable[..., Any] | None = None,
        audio_backend: Any | None = None,
    ) -> None:
        self.config = config or VoiceConfig()
        self.model_dir = Path(model_dir)
        self.feedback = feedback or SpeechFeedbackEngine(enabled=self.config.tts_enabled)
        self._model_factory = model_factory or WhisperModel
        self._audio_backend = audio_backend

        self._models_cache: dict[str, Any] = {}
        self._model_lock = threading.Lock()
        self._dedup = CommandDeduplicator(cooldown_seconds=self.config.cooldown_seconds)

        self._audio_queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=150)
        self._stop_event = threading.Event()
        self._listen_thread: threading.Thread | None = None
        self._active_mic: MicDeviceInfo | None = None
        self.last_latency_ms: float | None = None
        self.last_error: str | None = None
        self.is_listening: bool = False

    def validate_model_name(self, model_name: str) -> str:
        """Ensure model_name is in the supported offline model allowlist."""
        if model_name not in ALLOWED_MODELS:
            raise ValueError(f"Unsupported Whisper model '{model_name}'. Allowed: {ALLOWED_MODELS}")
        return model_name

    def ensure_model_loaded(self, model_name: str | None = None) -> Any:
        """Load and cache WhisperModel locally so sessions reuse the warm instance."""
        name = self.validate_model_name(model_name or self.config.model_name)
        with self._model_lock:
            if name in self._models_cache:
                return self._models_cache[name]
            model = self._model_factory(
                name,
                device="cpu",
                compute_type="int8",
                download_root=str(self.model_dir),
                local_files_only=True,
            )
            self._models_cache[name] = model
            return model

    def update_config(
        self,
        *,
        model_name: str | None = None,
        device: int | str | None = None,
        min_confidence: float | None = None,
        tts_enabled: bool | None = None,
        cooldown_seconds: float | None = None,
    ) -> VoiceConfig:
        """Update runtime voice settings safely."""
        new_model = self.validate_model_name(model_name) if model_name is not None else self.config.model_name
        new_conf = (
            max(0.0, min(1.0, float(min_confidence)))
            if min_confidence is not None
            else self.config.min_confidence
        )
        new_cooldown = (
            max(0.0, float(cooldown_seconds))
            if cooldown_seconds is not None
            else self.config.cooldown_seconds
        )
        new_tts = self.config.tts_enabled if tts_enabled is None else bool(tts_enabled)
        new_device = self.config.device if device is None else device
        self.config = VoiceConfig(
            model_name=new_model,
            device=new_device,
            min_confidence=new_conf,
            max_no_speech_prob=self.config.max_no_speech_prob,
            cooldown_seconds=new_cooldown,
            tts_enabled=new_tts,
            allow_fuzzy=self.config.allow_fuzzy,
        )
        self._dedup = CommandDeduplicator(cooldown_seconds=new_cooldown)
        self.feedback.set_enabled(new_tts)
        return self.config

    def get_microphones(self) -> list[dict[str, Any]]:
        """Return compatible input microphones for UI selection."""
        return [
            dev.to_dict()
            for dev in list_compatible_microphones(SAMPLE_RATE, audio_backend=self._audio_backend)
        ]

    def transcribe_audio(self, audio: np.ndarray) -> VoiceTranscription:
        """Run offline Whisper inference, confidence gating, parsing, and deduplication."""
        model = self.ensure_model_loaded()
        start = time.perf_counter()
        segments_iter, _ = model.transcribe(
            audio,
            language="en",
            beam_size=5,
            temperature=0.0,
            vad_filter=False,
            condition_on_previous_text=False,
            initial_prompt=GAME_PROMPT,
            hotwords=GAME_HOTWORDS,
        )
        segments = list(segments_iter)
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        self.last_latency_ms = latency_ms

        transcript = " ".join(getattr(s, "text", "") for s in segments).strip()
        confidence, no_speech_prob = compute_segment_confidence(segments)

        if not transcript:
            return VoiceTranscription(
                transcript="",
                commands=[],
                confidence=confidence,
                no_speech_prob=no_speech_prob,
                latency_ms=latency_ms,
                rejected_reason="No speech recognized",
            )

        if no_speech_prob > self.config.max_no_speech_prob:
            return VoiceTranscription(
                transcript=transcript,
                commands=[],
                confidence=confidence,
                no_speech_prob=no_speech_prob,
                latency_ms=latency_ms,
                rejected_reason="Background noise detected instead of speech",
            )

        if confidence < self.config.min_confidence:
            return VoiceTranscription(
                transcript=transcript,
                commands=[],
                confidence=confidence,
                no_speech_prob=no_speech_prob,
                latency_ms=latency_ms,
                rejected_reason=(
                    f"Low recognition confidence ({confidence:.2f} < {self.config.min_confidence:.2f})"
                ),
            )

        parsed = parse_commands_detailed(transcript, allow_fuzzy=self.config.allow_fuzzy)
        if parsed.control_intent == "emergency_stop":
            return VoiceTranscription(
                transcript=transcript,
                commands=[],
                confidence=confidence,
                no_speech_prob=no_speech_prob,
                latency_ms=latency_ms,
                rejected_reason=parsed.rejected_reason,
                control_intent="emergency_stop",
            )

        if not parsed.commands:
            return VoiceTranscription(
                transcript=transcript,
                commands=[],
                confidence=confidence,
                no_speech_prob=no_speech_prob,
                latency_ms=latency_ms,
                rejected_reason=parsed.rejected_reason or "Invalid or ambiguous command",
            )

        if self._dedup.is_duplicate(parsed.commands):
            return VoiceTranscription(
                transcript=transcript,
                commands=[],
                confidence=confidence,
                no_speech_prob=no_speech_prob,
                latency_ms=latency_ms,
                rejected_reason="Duplicate command ignored during cooldown window",
                is_duplicate=True,
            )

        self._dedup.record(parsed.commands)
        return VoiceTranscription(
            transcript=transcript,
            commands=parsed.commands,
            confidence=confidence,
            no_speech_prob=no_speech_prob,
            latency_ms=latency_ms,
        )

    def start_listening(
        self,
        on_transcription: Callable[[VoiceTranscription], None],
        on_status: Callable[[dict[str, Any]], None] | None = None,
    ) -> MicDeviceInfo:
        """Start background microphone capture and speech recognition loop."""
        if self.is_listening:
            if self._active_mic is not None:
                return self._active_mic
            raise RuntimeError("Voice engine is already listening")

        backend = self._audio_backend if self._audio_backend is not None else get_sounddevice()
        if backend is None:
            raise RuntimeError("Audio input hardware or PortAudio library unavailable")

        self.ensure_model_loaded()
        mic = select_microphone(
            self.config.device,
            sample_rate=SAMPLE_RATE,
            audio_backend=backend,
        )
        self._active_mic = mic
        self.last_error = None
        self._stop_event.clear()

        while not self._audio_queue.empty():
            try:
                self._audio_queue.get_nowait()
            except queue.Empty:
                break

        def _worker() -> None:
            tracker = AdaptiveNoiseTracker()
            segmenter = SpeechSegmenter(noise_tracker=tracker)

            def _audio_callback(indata: np.ndarray, frames: int, time_info: Any, status: Any) -> None:
                if self._stop_event.is_set() or self.feedback.is_mic_muted():
                    return
                try:
                    self._audio_queue.put_nowait(indata.copy().flatten())
                except queue.Full:
                    pass

            try:
                with backend.InputStream(
                    device=mic.index,
                    samplerate=SAMPLE_RATE,
                    blocksize=BLOCK_SIZE,
                    channels=1,
                    dtype="float32",
                    callback=_audio_callback,
                ):
                    self.is_listening = True
                    # Quick 1.0 s ambient noise calibration (10 blocks * 100 ms)
                    cal_blocks: list[np.ndarray] = []
                    deadline = time.monotonic() + 1.5
                    while len(cal_blocks) < 10 and not self._stop_event.is_set() and time.monotonic() < deadline:
                        try:
                            cal_blocks.append(self._audio_queue.get(timeout=0.2))
                        except queue.Empty:
                            continue
                    tracker.calibrate_from_blocks(cal_blocks)

                    if on_status:
                        on_status({
                            "listening": True,
                            "microphone": mic.to_dict(),
                            "noise_floor": round(tracker.noise_floor, 5),
                            "threshold": round(tracker.threshold, 5),
                            "model": self.config.model_name,
                        })

                    while not self._stop_event.is_set():
                        if self.feedback.is_mic_muted():
                            segmenter.reset()
                            while not self._audio_queue.empty():
                                try:
                                    self._audio_queue.get_nowait()
                                except queue.Empty:
                                    break
                            time.sleep(0.05)
                            continue
                        try:
                            block = self._audio_queue.get(timeout=0.15)
                        except queue.Empty:
                            continue

                        utterance = segmenter.push_block(block)
                        if utterance is None:
                            continue

                        result = self.transcribe_audio(utterance)
                        if not result.commands and result.rejected_reason and result.transcript:
                            if not result.is_duplicate and result.control_intent != "emergency_stop":
                                self.feedback.speak_result(False, result.rejected_reason)
                        on_transcription(result)

                        # Drain stale buffered audio accumulated during inference
                        while not self._audio_queue.empty():
                            try:
                                self._audio_queue.get_nowait()
                            except queue.Empty:
                                break
            except Exception as exc:
                self.last_error = str(exc)
                logger.error("Voice capture error: %s", exc)
                if on_status:
                    on_status({"listening": False, "error": str(exc)})
            finally:
                self.is_listening = False
                if on_status:
                    on_status({"listening": False, "microphone": mic.to_dict()})

        self._listen_thread = threading.Thread(
            target=_worker,
            name="royalevoice-mic",
            daemon=True,
        )
        self._listen_thread.start()
        return mic

    def stop_listening(self) -> None:
        """Stop microphone stream while keeping WhisperModel loaded in memory."""
        self._stop_event.set()
        if self._listen_thread is not None and self._listen_thread.is_alive():
            self._listen_thread.join(timeout=2.5)
        self._listen_thread = None
        self.is_listening = False

    def close(self) -> None:
        """Stop listening and release TTS resources cleanly."""
        self.stop_listening()
        self.feedback.close()
