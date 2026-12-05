"""Security primitives for the RoyaleVoice WebSocket integration bridge."""

from __future__ import annotations

import os
import re
import time
from collections import deque
from typing import Any

MAX_WS_MESSAGE_BYTES = 65_536
RATE_LIMIT_WINDOW_SEC = 5.0
RATE_LIMIT_MAX_MESSAGES = 40
REPLAY_WINDOW_SEC = 10.0

DEFAULT_ALLOWED_ORIGINS = frozenset(
    {
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://[::1]:5173",
    }
)


def load_allowed_origins() -> set[str]:
    """Build allowlist of permitted WebSocket Origin headers."""
    origins = set(DEFAULT_ALLOWED_ORIGINS)
    extra = os.environ.get("ROYALE_ALLOWED_ORIGINS", "")
    for item in extra.split(","):
        cleaned = item.strip()
        if cleaned:
            origins.add(cleaned)
    return origins


ALLOWED_ORIGINS = load_allowed_origins()


def sanitize_log_text(value: Any, max_len: int = 160) -> str:
    """Strip ASCII control characters to prevent log injection."""
    text = re.sub(r"[\r\n\t\x00-\x1f\x7f]", " ", str(value))
    return text[:max_len]


def is_allowed_origin(origin: str | None) -> bool:
    """Allow only configured local origins (or absent Origin from non-browser tests)."""
    if origin is None or origin == "":
        return True
    return origin in ALLOWED_ORIGINS


class SlidingWindowRateLimiter:
    """Per-connection sliding-window rate limiter preventing message floods."""

    def __init__(
        self,
        max_events: int = RATE_LIMIT_MAX_MESSAGES,
        window_sec: float = RATE_LIMIT_WINDOW_SEC,
    ) -> None:
        self.max_events = max_events
        self.window_sec = window_sec
        self._timestamps: deque[float] = deque()

    def allow(self, now: float | None = None) -> bool:
        """Return True if request is within rate limit, else False."""
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_sec
        while self._timestamps and self._timestamps[0] <= cutoff:
            self._timestamps.popleft()
        if len(self._timestamps) >= self.max_events:
            return False
        self._timestamps.append(ts)
        return True


class ReplayNonceGuard:
    """Bounded replay protection cache for optional request_id/nonce fields."""

    def __init__(self, ttl_sec: float = REPLAY_WINDOW_SEC, max_entries: int = 256) -> None:
        self.ttl_sec = ttl_sec
        self.max_entries = max_entries
        self._seen: dict[str, float] = {}

    def check_and_record(self, nonce: str, now: float | None = None) -> bool:
        """Return True if nonce is fresh and record it; False if replayed within TTL."""
        ts = time.monotonic() if now is None else now
        expired = [k for k, t in self._seen.items() if (ts - t) > self.ttl_sec]
        for key in expired:
            del self._seen[key]
        if nonce in self._seen:
            return False
        if len(self._seen) >= self.max_entries:
            oldest = min(self._seen, key=lambda k: self._seen[k])
            del self._seen[oldest]
        self._seen[nonce] = ts
        return True
