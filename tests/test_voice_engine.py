"""Tests for M1 offline voice engine, audio segmentation, mic checks, and TTS echo guard."""

from __future__ import annotations

import subprocess
import sys
import time
from dataclasses import dataclass
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest

from voice.audio_utils import (
    AdaptiveNoiseTracker,
    SpeechSegmenter,
    check_device_compatibility,
    get_sounddevice,
    list_compatible_microphones,
    prepare_audio,
    select_microphone,
)
from voice.engine import DEFAULT_MODEL_DIR, OfflineVoiceEngine, VoiceConfig, compute_segment_confidence
from voice.feedback import SpeechFeedbackEngine


@dataclass
class FakeSegment:
    text: str
    avg_logprob: float
    no_speech_prob: float


class FakeWhisperModel:
    def __init__(self, segments: list[FakeSegment]) -> None:
        self.segments = segments
        self.calls = 0

    def transcribe(self, audio, **kwargs):
        self.calls += 1
        return iter(self.segments), {"language": "en"}


class FakeAudioBackend:
    """Dependency-injected audio backend for hardware-independent voice tests."""

    def __init__(
        self,
        devices: list[dict],
        hostapis: list[dict] | None = None,
        default_device: tuple[int, int] = (0, 0),
        failing_check_indices: set[int] | None = None,
        query_error: Exception | None = None,
    ) -> None:
        self._devices = devices
        self._hostapis = hostapis if hostapis is not None else [{"name": "MME"}]
        self.default = SimpleNamespace(device=default_device)
        self._failing = failing_check_indices or set()
        self._query_error = query_error

    def query_devices(self):
        if self._query_error is not None:
            raise self._query_error
        return self._devices

    def query_hostapis(self):
        return self._hostapis

    def check_input_settings(self, *, device: int, samplerate: int, channels: int, dtype: str) -> None:
        if device in self._failing:
            raise RuntimeError("Unsupported audio format")


def test_importing_voice_and_bridge_does_not_initialize_sounddevice() -> None:
    """Regression test: importing voice/bridge must not import sounddevice or PortAudio."""
    code = (
        "import sys; "
        "import voice, voice.audio_utils, voice.engine, voice.command_parser, bridge; "
        "assert 'sounddevice' not in sys.modules, 'sounddevice eagerly imported!'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_portaudio_init_failure_handled_gracefully() -> None:
    """Regression test: PortAudioError on headless Linux degrades cleanly without crashing."""

    class PortAudioError(Exception):
        pass

    with patch(
        "voice.audio_utils.importlib.import_module",
        side_effect=PortAudioError("PulseAudio_Initialize: Can't connect to server."),
    ):
        assert get_sounddevice() is None
        assert check_device_compatibility(0) is False
        assert list_compatible_microphones() == []
        with pytest.raises(RuntimeError, match="No compatible 16 kHz mono input microphone"):
            select_microphone()

        engine = OfflineVoiceEngine(
            config=VoiceConfig(tts_enabled=False),
            model_factory=lambda *a, **kw: FakeWhisperModel([]),
        )
        assert engine.get_microphones() == []
        with pytest.raises(RuntimeError, match="Audio input hardware or PortAudio library unavailable"):
            engine.start_listening(on_transcription=lambda _: None)


def test_model_loaded_once_and_reused_across_sessions() -> None:
    load_count = 0

    def factory(model_name, **kwargs):
        nonlocal load_count
        load_count += 1
        return FakeWhisperModel([FakeSegment("Drop Knight in the middle", -0.15, 0.02)])

    engine = OfflineVoiceEngine(
        config=VoiceConfig(model_name="base.en", tts_enabled=False),
        model_factory=factory,
    )
    m1 = engine.ensure_model_loaded()
    m2 = engine.ensure_model_loaded("base.en")
    assert m1 is m2
    assert load_count == 1

    with pytest.raises(ValueError):
        engine.ensure_model_loaded("large-v3")


def test_confidence_checks_and_no_speech_rejection() -> None:
    conf, no_sp = compute_segment_confidence([FakeSegment("Knight middle", -0.2, 0.05)])
    assert 0.80 <= conf <= 0.85
    assert no_sp == 0.05

    low_conf_engine = OfflineVoiceEngine(
        config=VoiceConfig(min_confidence=0.60, tts_enabled=False),
        model_factory=lambda *a, **kw: FakeWhisperModel([FakeSegment("Knight middle", -1.2, 0.1)]),
    )
    res_low = low_conf_engine.transcribe_audio(np.ones(1600, dtype=np.float32))
    assert res_low.commands == []
    assert "Low recognition confidence" in (res_low.rejected_reason or "")

    noise_engine = OfflineVoiceEngine(
        config=VoiceConfig(tts_enabled=False),
        model_factory=lambda *a, **kw: FakeWhisperModel([FakeSegment("Knight middle", -0.1, 0.85)]),
    )
    res_noise = noise_engine.transcribe_audio(np.ones(1600, dtype=np.float32))
    assert res_noise.commands == []
    assert "Background noise" in (res_noise.rejected_reason or "")


def test_transcribe_valid_and_duplicate_cooldown() -> None:
    engine = OfflineVoiceEngine(
        config=VoiceConfig(cooldown_seconds=5.0, tts_enabled=False),
        model_factory=lambda *a, **kw: FakeWhisperModel(
            [FakeSegment("Drop Valkyrie in the middle", -0.15, 0.02)]
        ),
    )
    first = engine.transcribe_audio(np.ones(1600, dtype=np.float32))
    assert first.commands == [{"card": "Valkyrie", "location": "middle", "action": "deploy"}]
    assert first.rejected_reason is None

    second = engine.transcribe_audio(np.ones(1600, dtype=np.float32))
    assert second.commands == []
    assert second.is_duplicate is True


def test_adaptive_noise_calibration_and_segmentation() -> None:
    tracker = AdaptiveNoiseTracker(min_threshold=0.01, snr_multiplier=2.5)
    quiet = [np.full(1600, 0.008, dtype=np.float32) for _ in range(10)]
    thresh = tracker.calibrate_from_blocks(quiet)
    assert thresh >= 0.018

    segmenter = SpeechSegmenter(noise_tracker=tracker, onset_blocks=2, silence_blocks=3, min_blocks=3)
    assert segmenter.push_block(quiet[0]) is None
    assert segmenter.push_block(quiet[0]) is None

    loud = np.sin(np.linspace(0, 20 * np.pi, 1600)).astype(np.float32) * 0.4
    for _ in range(4):
        assert segmenter.push_block(loud) is None
    assert segmenter.push_block(quiet[0]) is None
    assert segmenter.push_block(quiet[0]) is None
    utterance = segmenter.push_block(quiet[0])
    assert utterance is not None
    assert float(np.max(np.abs(utterance))) == pytest.approx(0.9, abs=0.05)

    assert prepare_audio([np.zeros(1600, dtype=np.float32)]) is None


def test_microphone_discovery_and_failure_handling() -> None:
    backend = FakeAudioBackend(
        devices=[
            {"name": "Speakers", "max_input_channels": 0, "hostapi": 0, "default_samplerate": 48000},
            {"name": "USB Mic", "max_input_channels": 1, "hostapi": 0, "default_samplerate": 16000},
            {"name": "Broken Mic", "max_input_channels": 2, "hostapi": 0, "default_samplerate": 44100},
        ],
        default_device=(1, 0),
        failing_check_indices={2},
    )
    mics = list_compatible_microphones(audio_backend=backend)
    assert len(mics) == 1
    assert mics[0].name == "USB Mic"
    assert select_microphone(audio_backend=backend).index == 1
    assert select_microphone("usb", audio_backend=backend).index == 1
    with pytest.raises(ValueError):
        select_microphone(99, audio_backend=backend)

    broken_backend = FakeAudioBackend(devices=[], query_error=RuntimeError("No audio driver"))
    assert list_compatible_microphones(audio_backend=broken_backend) == []
    with pytest.raises(RuntimeError, match="No compatible"):
        select_microphone(audio_backend=broken_backend)


def test_tts_feedback_echo_guard_window() -> None:
    spoken: list[str] = []

    class MockTTS:
        def speak_blocking(self, text: str) -> None:
            spoken.append(text)
            time.sleep(0.08)

    fb = SpeechFeedbackEngine(enabled=True, guard_seconds=0.15, backend=MockTTS())
    try:
        assert fb.is_mic_muted() is False
        assert fb.speak_result(True, "Knight middle") is True
        assert fb.is_mic_muted() is True
        time.sleep(0.32)
        assert fb.is_mic_muted() is False
        assert spoken == ["Deployed. Knight middle"]
    finally:
        fb.close()


def test_tts_queue_overflow_and_missing_backend_graceful() -> None:
    class SlowTTS:
        def speak_blocking(self, text: str) -> None:
            time.sleep(0.05)

    fb = SpeechFeedbackEngine(enabled=True, guard_seconds=0.05, backend=SlowTTS(), max_queue=1)
    try:
        assert fb.speak("") is False
        assert fb.speak("First") is True
        assert fb.speak("Second") is True
        assert fb.speak("Third") is True
        fb.set_enabled(False)
        assert fb.speak("Ignored") is False
    finally:
        fb.close()

    with patch("builtins.__import__", side_effect=ImportError("no pyttsx3")):
        fb_missing = SpeechFeedbackEngine(enabled=False)
        assert fb_missing._ensure_backend() is None


def test_voice_engine_listening_loop_and_config_update() -> None:
    class FakeInputStream:
        def __init__(self, *, callback, **kwargs):
            self.callback = callback

        def __enter__(self):
            quiet = np.full((1600, 1), 0.002, dtype=np.float32)
            loud = np.sin(np.linspace(0, 20 * np.pi, 1600)).astype(np.float32).reshape(-1, 1) * 0.5
            for _ in range(10):
                self.callback(quiet, 1600, None, None)
            for _ in range(4):
                self.callback(loud, 1600, None, None)
            for _ in range(11):
                self.callback(quiet, 1600, None, None)
            return self

        def __exit__(self, *args):
            return False

    class StreamingFakeBackend(FakeAudioBackend):
        def InputStream(self, **kwargs):  # noqa: N802
            return FakeInputStream(**kwargs)

    backend = StreamingFakeBackend(
        devices=[{"name": "Mock Mic", "max_input_channels": 1, "hostapi": 0, "default_samplerate": 16000}],
        default_device=(0, 0),
    )
    results = []
    statuses = []

    engine = OfflineVoiceEngine(
        config=VoiceConfig(model_name="base.en", tts_enabled=False),
        model_factory=lambda *a, **kw: FakeWhisperModel(
            [FakeSegment("Drop Knight in the middle", -0.1, 0.02)]
        ),
        audio_backend=backend,
    )
    mics = engine.get_microphones()
    assert len(mics) == 1
    engine.update_config(model_name="small.en", min_confidence=0.5, tts_enabled=False, cooldown_seconds=1.0)
    mic = engine.start_listening(on_transcription=results.append, on_status=statuses.append)
    assert mic.index == 0
    deadline = time.monotonic() + 2.0
    while not results and time.monotonic() < deadline:
        time.sleep(0.05)
    engine.close()

    assert len(results) == 1
    assert results[0].commands == [{"card": "Knight", "location": "middle", "action": "deploy"}]
    assert any(s.get("listening") is True for s in statuses)


def test_transcribe_empty_and_emergency_stop_branch() -> None:
    empty_eng = OfflineVoiceEngine(
        config=VoiceConfig(tts_enabled=False),
        model_factory=lambda *a, **kw: FakeWhisperModel([]),
    )
    res_empty = empty_eng.transcribe_audio(np.zeros(1600, dtype=np.float32))
    assert res_empty.rejected_reason == "No speech recognized"

    stop_eng = OfflineVoiceEngine(
        config=VoiceConfig(tts_enabled=False),
        model_factory=lambda *a, **kw: FakeWhisperModel([FakeSegment("Emergency stop", -0.1, 0.02)]),
    )
    res_stop = stop_eng.transcribe_audio(np.ones(1600, dtype=np.float32))
    assert res_stop.control_intent == "emergency_stop"


@pytest.mark.real_hardware
def test_real_offline_whisper_model_transcribes_silence_cleanly() -> None:
    if not (DEFAULT_MODEL_DIR / "models--Systran--faster-whisper-base.en").exists():
        pytest.skip("Local base.en model weights not present")
    engine = OfflineVoiceEngine(config=VoiceConfig(model_name="base.en", tts_enabled=False))
    res = engine.transcribe_audio(np.zeros(16000, dtype=np.float32))
    assert res.commands == []
    assert res.latency_ms >= 0.0
