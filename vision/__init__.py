"""M2 computer vision perception package."""

from .card_detector import (
    CardDetector,
    CardMatch,
    is_crop_grayed_out,
    preprocess_search_crop,
    preprocess_template,
)
from .elixir_detector import ElixirDetector, ElixirReading
from .screen_capture import FrameSnapshot, ScreenCaptureManager, capture_screen
from .screen_classifier import ScreenClassification, ScreenClassifier
from .vision_engine import VisionEngine

__all__ = [
    "CardDetector",
    "CardMatch",
    "ElixirDetector",
    "ElixirReading",
    "FrameSnapshot",
    "ScreenCaptureManager",
    "ScreenClassification",
    "ScreenClassifier",
    "VisionEngine",
    "capture_screen",
    "is_crop_grayed_out",
    "preprocess_search_crop",
    "preprocess_template",
]
