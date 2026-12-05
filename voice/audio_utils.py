"""Microphone compatibility discovery, adaptive noise calibration, and speech segmentation."""

from __future__ import annotations

import importlib
import logging
from collections import deque
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

logger = logging.getLogger(__name__)


class AudioInputBackend(Protocol):
    """Protocol for audio capture backends (e.g., sounddevice or mocked test stub)."""

    default: Any

    def query_devices(self) -> Any:
        """Return available audio devices."""

    def query_hostapis(self) -> Any:
        """Return available host audio APIs."""

    def check_input_settings(
        self,
        *,
        device: int,
        samplerate: int,
        channels: int,
        dtype: str,
    ) -> None:
        """Validate input device settings."""

    def InputStream(self, **kwargs: Any) -> Any:  # noqa: N802 - matches sounddevice API
        """Create a streaming audio input context manager."""


def get_sounddevice() -> Any | None:
    """Lazily import sounddevice only when audio hardware access is requested."""
    try:
        return importlib.import_module("sounddevice")
    except Exception as exc:
        logger.warning("Audio backend unavailable (%s); microphone disabled", exc)
        return None


@dataclass(frozen=True)
class MicDeviceInfo:
    """Validated audio input device descriptor."""

    index: int
    name: str
    hostapi: str
    max_input_channels: int
    default_samplerate: float
    is_default: bool
    compatible_16k: bool

    def to_dict(self) -> dict[str, Any]:
        """Serialize device descriptor for WebSocket / UI selection."""
        return {
            "index": self.index,
            "name": self.name,
            "hostapi": self.hostapi,
            "max_input_channels": self.max_input_channels,
            "default_samplerate": self.default_samplerate,
            "is_default": self.is_default,
            "compatible_16k": self.compatible_16k,
        }


def compute_rms(block: np.ndarray) -> float:
    """Compute root-mean-square energy of an audio block safely."""
    if block.size == 0:
        return 0.0
    arr = np.asarray(block, dtype=np.float32)
    return float(np.sqrt(np.mean(arr * arr)))


def check_device_compatibility(
    device_index: int,
    sample_rate: int = 16000,
    *,
    audio_backend: Any | None = None,
) -> bool:
    """Check whether an input device supports mono float32 capture at sample_rate."""
    backend = audio_backend if audio_backend is not None else get_sounddevice()
    if backend is None:
        return False
    try:
        backend.check_input_settings(
            device=device_index,
            samplerate=sample_rate,
            channels=1,
            dtype="float32",
        )
        return True
    except Exception:
        return False


def list_compatible_microphones(
    sample_rate: int = 16000,
    *,
    audio_backend: Any | None = None,
) -> list[MicDeviceInfo]:
    """Discover all input microphones and verify 16 kHz mono compatibility."""
    backend = audio_backend if audio_backend is not None else get_sounddevice()
    if backend is None:
        return []
    try:
        devices = backend.query_devices()
        hostapis = backend.query_hostapis()
        default_dev = backend.default.device
        default_in = default_dev[0] if isinstance(default_dev, (list, tuple)) else default_dev
    except Exception:
        return []

    compatible: list[MicDeviceInfo] = []
    for idx, dev in enumerate(devices):
        max_ch = int(dev.get("max_input_channels", 0))
        if max_ch < 1:
            continue
        is_compat = check_device_compatibility(
            idx,
            sample_rate=sample_rate,
            audio_backend=backend,
        )
        if not is_compat:
            continue
        api_idx = int(dev.get("hostapi", 0))
        api_name = str(hostapis[api_idx].get("name", "")) if 0 <= api_idx < len(hostapis) else ""
        compatible.append(
            MicDeviceInfo(
                index=idx,
                name=str(dev.get("name", f"Device {idx}")),
                hostapi=api_name,
                max_input_channels=max_ch,
                default_samplerate=float(dev.get("default_samplerate", sample_rate)),
                is_default=(idx == default_in),
                compatible_16k=True,
            )
        )

    compatible.sort(key=lambda item: (not item.is_default, item.index))
    return compatible


def _select_by_preference(devices: list[MicDeviceInfo], preferred: int | str) -> MicDeviceInfo:
    if isinstance(preferred, int) or (isinstance(preferred, str) and preferred.lstrip("-").isdigit()):
        target_idx = int(preferred)
        match = next((dev for dev in devices if dev.index == target_idx), None)
        if match is None:
            raise ValueError(f"Requested microphone index {target_idx} is unavailable or incompatible")
        return match

    target_name = str(preferred).strip().lower()
    match = next((dev for dev in devices if target_name in dev.name.lower()), None)
    if match is None:
        raise ValueError(f"Requested microphone '{preferred}' was not found")
    return match


def select_microphone(
    preferred: int | str | None = None,
    sample_rate: int = 16000,
    *,
    audio_backend: Any | None = None,
) -> MicDeviceInfo:
    """Select preferred compatible microphone or fall back to default compatible input."""
    devices = list_compatible_microphones(
        sample_rate=sample_rate,
        audio_backend=audio_backend,
    )
    if not devices:
        raise RuntimeError("No compatible 16 kHz mono input microphone detected")
    if preferred is not None and preferred != "":
        return _select_by_preference(devices, preferred)
    return next((dev for dev in devices if dev.is_default), devices[0])


class AdaptiveNoiseTracker:
    """Tracks ambient noise floor and adapts speech activation threshold smoothly."""

    def __init__(
        self,
        min_threshold: float = 0.010,
        max_threshold: float = 0.080,
        snr_multiplier: float = 2.2,
        ema_alpha: float = 0.08,
    ) -> None:
        self.min_threshold = float(min_threshold)
        self.max_threshold = float(max_threshold)
        self.snr_multiplier = float(snr_multiplier)
        self.ema_alpha = float(ema_alpha)
        self.noise_floor = 0.004
        self.threshold = self.min_threshold
        self._calibrated = False

    def calibrate_from_blocks(self, blocks: list[np.ndarray]) -> float:
        """Compute initial background noise floor from silent calibration blocks."""
        if not blocks:
            return self.threshold
        levels = [compute_rms(b) for b in blocks]
        self.noise_floor = float(np.percentile(levels, 60))
        self._calibrated = True
        self._recompute_threshold()
        return self.threshold

    def update_silence(self, rms: float) -> float:
        """Adapt noise floor upward/downward slowly during non-speech periods."""
        if rms <= self.threshold * 1.1:
            self.noise_floor = (1.0 - self.ema_alpha) * self.noise_floor + self.ema_alpha * rms
            self._recompute_threshold()
        return self.threshold

    def _recompute_threshold(self) -> None:
        raw = max(self.min_threshold, self.noise_floor * self.snr_multiplier)
        self.threshold = min(self.max_threshold, raw)


class SpeechSegmenter:
    """Reliable onset/hangover speech segmenter with pre-roll and natural audio prep."""

    def __init__(
        self,
        noise_tracker: AdaptiveNoiseTracker | None = None,
        pre_roll_blocks: int = 6,
        onset_blocks: int = 2,
        silence_blocks: int = 10,
        min_blocks: int = 4,
        max_blocks: int = 100,
    ) -> None:
        self.noise_tracker = noise_tracker or AdaptiveNoiseTracker()
        self.pre_roll: deque[np.ndarray] = deque(maxlen=pre_roll_blocks)
        self.onset_blocks = max(1, int(onset_blocks))
        self.silence_blocks = max(2, int(silence_blocks))
        self.min_blocks = max(2, int(min_blocks))
        self.max_blocks = max(self.min_blocks + 1, int(max_blocks))

        self._recording = False
        self._onset_streak = 0
        self._silence_count = 0
        self._recorded: list[np.ndarray] = []

    def reset(self) -> None:
        """Reset segmenter state without losing learned noise floor."""
        self._recording = False
        self._onset_streak = 0
        self._silence_count = 0
        self._recorded.clear()
        self.pre_roll.clear()

    def push_block(self, block: np.ndarray) -> np.ndarray | None:
        """Feed one 100 ms audio block; return prepared utterance array when complete."""
        arr = np.asarray(block, dtype=np.float32).flatten()
        rms = compute_rms(arr)
        threshold = self.noise_tracker.threshold

        if not self._recording:
            self.pre_roll.append(arr)
            if rms > threshold:
                self._onset_streak += 1
                if self._onset_streak >= self.onset_blocks:
                    self._recording = True
                    self._recorded = list(self.pre_roll)
                    self._silence_count = 0
                    self._onset_streak = 0
            else:
                self._onset_streak = 0
                self.noise_tracker.update_silence(rms)
            return None

        self._recorded.append(arr)
        if rms < threshold:
            self._silence_count += 1
        else:
            self._silence_count = 0

        if self._silence_count >= self.silence_blocks or len(self._recorded) >= self.max_blocks:
            utterance = list(self._recorded)
            self.reset()
            if len(utterance) < self.min_blocks:
                return None
            return prepare_audio(utterance)
        return None


def prepare_audio(blocks: list[np.ndarray], min_peak: float = 0.005) -> np.ndarray | None:
    """Remove DC offset and normalize amplitude while preserving natural frequencies."""
    if not blocks:
        return None
    audio = np.concatenate(blocks).astype(np.float32, copy=False)
    audio = audio - float(np.mean(audio))
    peak = float(np.max(np.abs(audio)))
    if peak < min_peak:
        return None
    return (audio / peak * 0.9).astype(np.float32, copy=False)
