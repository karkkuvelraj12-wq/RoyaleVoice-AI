"""M1 offline voice recognition, parsing, and spoken feedback modules."""

from .audio_utils import (
    AdaptiveNoiseTracker,
    MicDeviceInfo,
    SpeechSegmenter,
    list_compatible_microphones,
    prepare_audio,
    select_microphone,
)
from .command_parser import (
    CARDS,
    LOCATIONS,
    CommandDeduplicator,
    DeployCommand,
    ParseResult,
    normalize,
    parse_commands,
    parse_commands_detailed,
)
from .engine import ALLOWED_MODELS, OfflineVoiceEngine, VoiceConfig, VoiceTranscription
from .feedback import SpeechFeedbackEngine

__all__ = [
    "ALLOWED_MODELS",
    "AdaptiveNoiseTracker",
    "CARDS",
    "CommandDeduplicator",
    "DeployCommand",
    "LOCATIONS",
    "MicDeviceInfo",
    "OfflineVoiceEngine",
    "ParseResult",
    "SpeechFeedbackEngine",
    "SpeechSegmenter",
    "VoiceConfig",
    "VoiceTranscription",
    "list_compatible_microphones",
    "normalize",
    "parse_commands",
    "parse_commands_detailed",
    "prepare_audio",
    "select_microphone",
]
