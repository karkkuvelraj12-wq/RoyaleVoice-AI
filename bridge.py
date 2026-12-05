"""CLI entrypoint and compatibility exports for the RoyaleVoice WebSocket bridge."""

from __future__ import annotations

import argparse
import asyncio
import logging
from typing import Any

import websockets

from integration import (
    ALLOWED_ORIGINS,
    MAX_WS_MESSAGE_BYTES,
    PROTOCOL_VERSION,
    RATE_LIMIT_MAX_MESSAGES,
    RATE_LIMIT_WINDOW_SEC,
    ReplayNonceGuard,
    RoyaleVoiceBridge,
    SlidingWindowRateLimiter,
    is_allowed_origin,
    make_event,
    sanitize_log_text,
    validate_ws_message,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("royalevoice.bridge")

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
    "process_ws_request",
    "sanitize_log_text",
    "serve_bridge",
    "validate_ws_message",
]


async def process_ws_request(connection: Any, request: Any) -> Any:
    """Validate Origin header before upgrading WebSocket connections."""
    origin = request.headers.get("Origin") if hasattr(request, "headers") else None
    if not is_allowed_origin(origin):
        logger.warning(
            "Rejected WebSocket connection from disallowed origin: %s",
            sanitize_log_text(origin),
        )
        return connection.respond(403, "Forbidden origin\n")
    return None


async def serve_bridge(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    live_mode: bool = False,
    capture_backend: str = "adb",
    authorized_adb: bool = False,
) -> None:
    """Start the hardened localhost-only WebSocket integration bridge."""
    bridge = RoyaleVoiceBridge(
        live_mode=live_mode,
        capture_backend=capture_backend,
        authorized_adb=authorized_adb,
    )
    print("=" * 50)
    print("RoyaleVoice AI Integration Bridge")
    print("Perception:", f"LIVE ({capture_backend})" if live_mode else "REFERENCE / SIMULATOR")
    print("Execution :", bridge.controller.execution_mode)
    print(f"WebSocket : ws://{host}:{port}")
    print("=" * 50)

    try:
        async with websockets.serve(
            bridge.handle_client,
            host,
            port,
            max_size=MAX_WS_MESSAGE_BYTES,
            process_request=process_ws_request,
        ):
            await asyncio.Future()
    finally:
        bridge.voice.close()


def main() -> None:
    """CLI entrypoint for bridge server."""
    parser = argparse.ArgumentParser(description="RoyaleVoice AI WebSocket Integration Bridge")
    parser.add_argument("--live", action="store_true", help="Enable live read-only perception")
    parser.add_argument("--capture-backend", choices=("adb", "mss"), default="adb")
    parser.add_argument(
        "--authorized-adb",
        action="store_true",
        help="Enable real ADB taps only in authorized test env",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    asyncio.run(
        serve_bridge(
            host=args.host,
            port=args.port,
            live_mode=args.live,
            capture_backend=args.capture_backend,
            authorized_adb=args.authorized_adb,
        )
    )


if __name__ == "__main__":
    main()
