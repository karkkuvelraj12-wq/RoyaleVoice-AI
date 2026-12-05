"""Tests for M1 offline voice engine, audio segmentation, mic checks, and TTS echo guard."""

from __future__ import annotations

import time
from dataclasses import dataclass
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest

from voice.audio_utils import (
    AdaptiveNoiseTracker,
    SpeechSegmenter,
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

    # Low confidence rejected fail-closed
    low_conf_engine = OfflineVoiceEngine(
        config=VoiceConfig(min_confidence=0.60, tts_enabled=False),
        model_factory=lambda *a, **kw: FakeWhisperModel([FakeSegment("Knight middle", -1.2, 0.1)]),
    )
    res_low = low_conf_engine.transcribe_audio(np.ones(1600, dtype=np.float32))
    assert res_low.commands == []
    assert "Low recognition confidence" in (res_low.rejected_reason or "")

    # High no_speech_prob rejected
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
        model_factory=lambda *a, **kw: FakeWhisperModel([FakeSegment("Drop Valkyrie in the middle", -0.15, 0.02)]),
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
    # 2 quiet blocks -> no utterance
    assert segmenter.push_block(quiet[0]) is None
    assert segmenter.push_block(quiet[0]) is None

    # 4 loud speech blocks followed by 3 silent hangover blocks -> emits audio
    loud = np.sin(np.linspace(0, 20 * np.pi, 1600)).astype(np.float32) * 0.4
    for _ in range(4):
        assert segmenter.push_block(loud) is None
    assert segmenter.push_block(quiet[0]) is None
    assert segmenter.push_block(quiet[0]) is None
    utterance = segmenter.push_block(quiet[0])
    assert utterance is not None
    assert float(np.max(np.abs(utterance))) == pytest.approx(0.9, abs=0.05)

    # Silent audio returns None in prepare_audio
    assert prepare_audio([np.zeros(1600, dtype=np.float32)]) is None


def test_microphone_discovery_and_failure_handling() -> None:
    fake_devices = [
        {"name": "Speakers", "max_input_channels": 0, "hostapi": 0, "default_samplerate": 48000},
        {"name": "USB Mic", "max_input_channels": 1, "hostapi": 0, "default_samplerate": 16000},
        {"name": "Broken Mic", "max_input_channels": 2, "hostapi": 0, "default_samplerate": 44100},
    ]
    fake_apis = [{"name": "MME"}]

    def fake_check(device, samplerate, channels, dtype):
        if device == 2:
            raise RuntimeError("Unsupported format")

    with (
        patch("voice.audio_utils.sd.query_devices", return_value=fake_devices),
        patch("voice.audio_utils.sd.query_hostapis", return_value=fake_apis),
        patch("voice.audio_utils.sd.check_input_settings", side_effect=fake_check),
        patch("voice.audio_utils.sd.default", SimpleNamespace(device=(1, 0))),
    ):
        mics = list_compatible_microphones()
        assert len(mics) == 1
        assert mics[0].name == "USB Mic"
        assert select_microphone().index == 1
        assert select_microphone("usb").index == 1
        with pytest.raises(ValueError):
            select_microphone(99)

    with patch("voice.audio_utils.sd.query_devices", side_effect=RuntimeError("No audio driver")):
        assert list_compatible_microphones() == []
        with pytest.raises(RuntimeError, match="No compatible"):
            select_microphone()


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
        # Immediately muted so mic ignores TTS playback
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
            # Feed 10 quiet blocks for calibration, then 4 loud blocks + 10 quiet blocks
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

    fake_mic = {"name": "Mock Mic", "max_input_channels": 1, "hostapi": 0, "default_samplerate": 16000}
    results = []
    statuses = []

    engine = OfflineVoiceEngine(
        config=VoiceConfig(model_name="base.en", tts_enabled=False),
        model_factory=lambda *a, **kw: FakeWhisperModel([FakeSegment("Drop Knight in the middle", -0.1, 0.02)]),
    )
    with (
        patch("voice.audio_utils.sd.query_devices", return_value=[fake_mic]),
        patch("voice.audio_utils.sd.query_hostapis", return_value=[{"name": "MME"}]),
        patch("voice.audio_utils.sd.check_input_settings"),
        patch("voice.audio_utils.sd.default", SimpleNamespace(device=(0, 0))),
        patch("voice.engine.sd.InputStream", side_effect=FakeInputStream),
    ):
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
