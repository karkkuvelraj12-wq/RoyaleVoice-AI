"""Integration layer connecting M1, M2, M3, and M4 over hardened WebSocket."""

from .protocol import PROTOCOL_VERSION, make_event, validate_ws_message
from .security import (
    ALLOWED_ORIGINS,
    MAX_WS_MESSAGE_BYTES,
    RATE_LIMIT_MAX_MESSAGES,
    RATE_LIMIT_WINDOW_SEC,
    ReplayNonceGuard,
    SlidingWindowRateLimiter,
    is_allowed_origin,
    sanitize_log_text,
)
from .service import RoyaleVoiceBridge

__all__ = [
    "ALLOWED_ORIGINS",
    "MAX_WS_MESSAGE_BYTES",
    "PROTOCOL_VERSION",
    "RATE_LIMIT_MAX_MESSAGES",
    "RATE_LIMIT_WINDOW_SEC",
    "ReplayNonceGuard",
    "RoyaleVoiceBridge",
    "SlidingWindowRateLimiter",
    "is_allowed_origin",
    "make_event",
    "sanitize_log_text",
    "validate_ws_message",
]
