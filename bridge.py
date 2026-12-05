"""Hardened local WebSocket bridge connecting M1 (Voice), M2 (Vision), M3 (Controller), and M4 (Dashboard)."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import time
from collections import deque
from contextlib import suppress
from pathlib import Path
from typing import Any

import cv2
import websockets

from controller import ActionEngine, AuthorizedADBBackend
from shared.catalog import CANONICAL_CARDS, CANONICAL_LOCATIONS, canonicalize_card_name, canonicalize_location
from vision.screen_capture import ScreenCaptureManager
from vision.vision_engine import VisionEngine
from voice.engine import ALLOWED_MODELS, OfflineVoiceEngine, VoiceConfig, VoiceTranscription

ROOT = Path(__file__).resolve().parent
MAX_WS_MESSAGE_BYTES = 65_536
RATE_LIMIT_WINDOW_SEC = 5.0
RATE_LIMIT_MAX_MESSAGES = 40
ALLOWED_ORIGINS = {
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://[::1]:5173",
}
if os.environ.get("ROYALE_ALLOWED_ORIGINS"):
    ALLOWED_ORIGINS.update(
        origin.strip()
        for origin in os.environ["ROYALE_ALLOWED_ORIGINS"].split(",")
        if origin.strip()
    )

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("royalevoice.bridge")


def sanitize_log_text(value: Any, max_len: int = 160) -> str:
    """Strip control characters to prevent log injection."""
    text = re.sub(r"[\r\n\t\x00-\x1f\x7f]", " ", str(value))
    return text[:max_len]


def is_allowed_origin(origin: str | None) -> bool:
    """Allow only configured local origins (or absent Origin from non-browser tests)."""
    if origin is None or origin == "":
        return True
    return origin in ALLOWED_ORIGINS


class SlidingWindowRateLimiter:
    """Simple per-connection sliding-window rate limiter."""

    def __init__(self, max_events: int = RATE_LIMIT_MAX_MESSAGES, window_sec: float = RATE_LIMIT_WINDOW_SEC) -> None:
        self.max_events = max_events
        self.window_sec = window_sec
        self._timestamps: deque[float] = deque()

    def allow(self, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_sec
        while self._timestamps and self._timestamps[0] <= cutoff:
            self._timestamps.popleft()
        if len(self._timestamps) >= self.max_events:
            return False
        self._timestamps.append(ts)
        return True


def validate_ws_message(raw: str | bytes) -> dict[str, Any]:
    """Parse and strictly validate incoming WebSocket JSON messages."""
    if isinstance(raw, bytes):
        if len(raw) > MAX_WS_MESSAGE_BYTES:
            raise ValueError("WebSocket message exceeds maximum size limit")
        raw = raw.decode("utf-8")
    elif isinstance(raw, str):
        if len(raw.encode("utf-8")) > MAX_WS_MESSAGE_BYTES:
            raise ValueError("WebSocket message exceeds maximum size limit")
    else:
        raise ValueError("WebSocket payload must be UTF-8 text")

    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("WebSocket message must be a JSON object")

    msg_type = data.get("type")
    if not isinstance(msg_type, str) or msg_type not in {
        "start_listening",
        "stop_listening",
        "commands",
        "set_config",
        "get_status",
        "refresh_vision",
        "emergency_stop",
        "resume",
    }:
        raise ValueError("Unsupported WebSocket message type")

    if msg_type == "commands":
        commands = data.get("commands")
        if isinstance(commands, dict):
            commands = [commands]
        if not isinstance(commands, list) or not commands or len(commands) > 20:
            raise ValueError("commands must be a non-empty list of 1..20 deploy objects")
        validated_cmds = []
        for cmd in commands:
            if not isinstance(cmd, dict) or cmd.get("action") != "deploy":
                raise ValueError("Only 'deploy' commands are allowed")
            card = canonicalize_card_name(cmd.get("card", ""))
            loc = canonicalize_location(cmd.get("location", ""))
            if not card or card not in CANONICAL_CARDS:
                raise ValueError("Unsupported card in command")
            if not loc or loc not in CANONICAL_LOCATIONS:
                raise ValueError("Unsupported location in command")
            validated_cmds.append({"card": card, "location": loc, "action": "deploy"})
        data["commands"] = validated_cmds

        if "state" in data and data["state"] is not None:
            st = data["state"]
            if not isinstance(st, dict):
                raise ValueError("state must be an object")
            hand = st.get("hand")
            elixir = st.get("elixir")
            if not isinstance(hand, list) or len(hand) != 4 or not all(isinstance(c, str) and len(c) <= 60 for c in hand):
                raise ValueError("state.hand must contain 4 card names")
            if isinstance(elixir, bool) or not isinstance(elixir, (int, float)) or not 0 <= elixir <= 10:
                raise ValueError("state.elixir must be between 0 and 10")

    elif msg_type == "set_config":
        if "model" in data and data["model"] not in ALLOWED_MODELS:
            raise ValueError(f"model must be one of {ALLOWED_MODELS}")
        if "min_confidence" in data:
            mc = data["min_confidence"]
            if isinstance(mc, bool) or not isinstance(mc, (int, float)) or not 0.0 <= mc <= 1.0:
                raise ValueError("min_confidence must be in [0.0, 1.0]")
        if "tts_enabled" in data and not isinstance(data["tts_enabled"], bool):
            raise ValueError("tts_enabled must be a boolean")
        if "device" in data and data["device"] is not None and not isinstance(data["device"], (int, str)):
            raise ValueError("device must be an integer index, name string, or null")

    return data


class RoyaleVoiceBridge:
    """Coordinates M1 voice, M2 vision, M3 controller, and M4 WebSocket clients."""

    def __init__(
        self,
        *,
        live_mode: bool = False,
        capture_backend: str = "adb",
        authorized_adb: bool = False,
        voice_engine: OfflineVoiceEngine | None = None,
        vision_engine: VisionEngine | None = None,
        controller: ActionEngine | None = None,
    ) -> None:
        self.live_mode = live_mode
        self.capture_manager = ScreenCaptureManager(backend=capture_backend, cache_ttl_ms=150.0)
        self.vision = vision_engine or VisionEngine()

        if controller is not None:
            self.controller = controller
        elif authorized_adb:
            self.controller = ActionEngine(backend=AuthorizedADBBackend(authorized=True))
        else:
            self.controller = ActionEngine()

        self.voice = voice_engine or OfflineVoiceEngine(config=VoiceConfig())
        self._vision_lock = asyncio.Lock()
        self._clients: set[Any] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._last_capture_latency_ms: float | None = None

    async def get_vision_state(self, *, force_refresh: bool = False) -> dict[str, Any]:
        """Acquire either a live read-only screenshot or calibrated reference frame and run M2."""
        async with self._vision_lock:
            frame: Any
            if self.live_mode:
                snap = await asyncio.to_thread(
                    self.capture_manager.capture,
                    force_refresh=force_refresh,
                )
                frame = snap.frame
                cap_ms = snap.capture_latency_ms
                source = snap.source
                cap_mono = snap.timestamp_monotonic
            else:
                ref_path = ROOT / "assets/screenshots/reference.png"
                cap_start = time.perf_counter()
                frame = await asyncio.to_thread(cv2.imread, str(ref_path))
                cap_ms = round((time.perf_counter() - cap_start) * 1000, 2)
                source = "reference"
                cap_mono = time.monotonic()

            if frame is None or frame.size == 0:
                raise RuntimeError("Screen frame unavailable")

            self._last_capture_latency_ms = cap_ms
            state = await asyncio.to_thread(
                self.vision.get_game_state,
                frame,
                capture_latency_ms=cap_ms,
                source=source,
                captured_monotonic=cap_mono,
            )
            return state

    def build_status_payload(self) -> dict[str, Any]:
        """Build real module health and telemetry payload for M4 dashboard."""
        return {
            "type": "status",
            "data": {
                "bridge_connected": True,
                "perception_mode": f"live_{self.capture_manager.backend}" if self.live_mode else "reference_image",
                "execution_mode": self.controller.execution_mode,
                "emergency_stopped": self.controller.emergency_stopped,
                "controller_status": self.controller.status,
                "voice": {
                    "listening": self.voice.is_listening,
                    "model": self.voice.config.model_name,
                    "min_confidence": self.voice.config.min_confidence,
                    "tts_enabled": self.voice.config.tts_enabled,
                    "device": self.voice.config.device,
                    "microphones": self.voice.get_microphones(),
                    "last_error": self.voice.last_error,
                },
                "metrics": {
                    "speech_latency_ms": self.voice.last_latency_ms,
                    "capture_latency_ms": self._last_capture_latency_ms,
                    "inference_latency_ms": self.vision.last_latency_ms,
                    "controller_latency_ms": self.controller.last_latency_ms,
                },
            },
        }

    async def broadcast(self, payload: dict[str, Any]) -> None:
        """Send JSON message to all connected M4 dashboard clients safely."""
        if not self._clients:
            return
        raw = json.dumps(payload)
        dead: list[Any] = []
        for client in list(self._clients):
            try:
                await client.send(raw)
            except Exception:
                dead.append(client)
        for client in dead:
            self._clients.discard(client)

    def _on_voice_transcription(self, result: VoiceTranscription) -> None:
        """Thread-safe callback invoked from M1 background listener thread."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return

        async def _dispatch() -> None:
            if result.control_intent == "emergency_stop":
                self.controller.trigger_emergency_stop("Voice stop command")
                self.voice.stop_listening()
                self.voice.feedback.speak("Emergency stop activated.")
                await self.broadcast(self.build_status_payload())
                await self.broadcast(result.to_payload())
                return
            await self.broadcast(result.to_payload())
            await self.broadcast(self.build_status_payload())

        asyncio.run_coroutine_threadsafe(_dispatch(), loop)

    def _on_voice_status(self, info: dict[str, Any]) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        asyncio.run_coroutine_threadsafe(self.broadcast(self.build_status_payload()), loop)

    async def _send_vision(self, ws: Any, state: dict[str, Any]) -> None:
        await ws.send(json.dumps({"type": "vision_preview", "data": state}))
        await ws.send(json.dumps({"type": "vision", "data": state}))

    async def handle_client(self, ws: Any) -> None:
        """Handle a single dashboard WebSocket session with strict validation and cleanup."""
        self._loop = asyncio.get_running_loop()
        self._clients.add(ws)
        limiter = SlidingWindowRateLimiter()
        logger.info("Dashboard connected")

        try:
            await ws.send(json.dumps(self.build_status_payload()))
            try:
                state = await self.get_vision_state(force_refresh=True)
                await self._send_vision(ws, state)
                await ws.send(json.dumps(self.build_status_payload()))
            except Exception as error:
                logger.warning("Initial vision error: %s", sanitize_log_text(error))

            async for raw in ws:
                if not limiter.allow():
                    await ws.send(json.dumps({
                        "type": "error",
                        "message": "Rate limit exceeded; slow down requests.",
                    }))
                    continue

                try:
                    data = validate_ws_message(raw)
                except Exception as error:
                    await ws.send(json.dumps({
                        "type": "error",
                        "message": f"Invalid message: {error}",
                    }))
                    continue

                msg_type = data["type"]
                logger.info("WS message received: type=%s", sanitize_log_text(msg_type))

                if msg_type == "get_status":
                    await ws.send(json.dumps(self.build_status_payload()))

                elif msg_type == "refresh_vision":
                    try:
                        state = await self.get_vision_state(force_refresh=True)
                        await self._send_vision(ws, state)
                        await ws.send(json.dumps(self.build_status_payload()))
                    except Exception as error:
                        await ws.send(json.dumps({"type": "error", "message": f"Vision refresh failed: {error}"}))

                elif msg_type == "set_config":
                    try:
                        was_listening = self.voice.is_listening
                        if was_listening:
                            await asyncio.to_thread(self.voice.stop_listening)
                        self.voice.update_config(
                            model_name=data.get("model"),
                            device=data.get("device"),
                            min_confidence=data.get("min_confidence"),
                            tts_enabled=data.get("tts_enabled"),
                        )
                        if was_listening:
                            await asyncio.to_thread(
                                self.voice.start_listening,
                                self._on_voice_transcription,
                                self._on_voice_status,
                            )
                        await self.broadcast(self.build_status_payload())
                    except Exception as error:
                        await ws.send(json.dumps({"type": "error", "message": f"Config error: {error}"}))

                elif msg_type == "start_listening":
                    if self.controller.emergency_stopped:
                        await ws.send(json.dumps({
                            "type": "error",
                            "message": "Clear emergency stop before starting voice capture.",
                        }))
                        continue
                    try:
                        await asyncio.to_thread(
                            self.voice.start_listening,
                            self._on_voice_transcription,
                            self._on_voice_status,
                        )
                        await self.broadcast(self.build_status_payload())
                    except Exception as error:
                        await ws.send(json.dumps({
                            "type": "error",
                            "message": f"Microphone unavailable: {error}",
                        }))
                        await self.broadcast(self.build_status_payload())

                elif msg_type == "stop_listening":
                    await asyncio.to_thread(self.voice.stop_listening)
                    await self.broadcast(self.build_status_payload())

                elif msg_type == "emergency_stop":
                    self.controller.trigger_emergency_stop("Dashboard emergency stop")
                    await asyncio.to_thread(self.voice.stop_listening)
                    self.voice.feedback.speak("Emergency stop activated.")
                    await self.broadcast(self.build_status_payload())

                elif msg_type == "resume":
                    self.controller.clear_emergency_stop()
                    await self.broadcast(self.build_status_payload())

                elif msg_type == "commands":
                    commands = data["commands"]
                    if self.live_mode:
                        try:
                            current_state = await self.get_vision_state(force_refresh=True)
                            await self._send_vision(ws, current_state)
                        except Exception as error:
                            for command in commands:
                                await ws.send(json.dumps({
                                    "type": "action_result",
                                    "data": {
                                        "card": command.get("card"),
                                        "location": command.get("location"),
                                        "status": "failed",
                                        "mode": self.controller.execution_mode,
                                        "message": f"Capture failed: {error}",
                                    },
                                }))
                            continue
                    else:
                        state_payload = data.get("state")
                        if state_payload is None:
                            current_state = await self.get_vision_state(force_refresh=False)
                        else:
                            current_state = state_payload

                    # Clone state so simulator mutations never corrupt live snapshots
                    exec_state = {
                        "elixir": current_state["elixir"],
                        "hand": list(current_state["hand"]),
                    }
                    if "valid" in current_state:
                        exec_state["valid"] = current_state["valid"]
                    if "screen_type" in current_state:
                        exec_state["screen_type"] = current_state["screen_type"]
                    if "timestamp_monotonic" in current_state:
                        exec_state["timestamp_monotonic"] = current_state["timestamp_monotonic"]

                    try:
                        results = self.controller.execute(commands, exec_state)
                    except Exception as error:
                        for command in commands:
                            await ws.send(json.dumps({
                                "type": "action_result",
                                "data": {
                                    "card": command.get("card"),
                                    "location": command.get("location"),
                                    "status": "failed",
                                    "mode": self.controller.execution_mode,
                                    "message": str(error),
                                },
                            }))
                        self.voice.feedback.speak_result(False, str(error))
                        await ws.send(json.dumps(self.build_status_payload()))
                        continue

                    for command, result in zip(commands, results, strict=True):
                        result["location"] = command.get("location")
                        result["message"] = result.get("reason", f"Executed by M3 ({self.controller.execution_mode})")
                        if result["status"] == "skipped":
                            result["status"] = "failed"
                        if result["status"] == "success":
                            exec_state["elixir"] = result["remaining_elixir"]
                            exec_state["hand"][result["slot"]] = "Unknown"

                        await ws.send(json.dumps({"type": "action_result", "data": result}))

                    succeeded = [r for r in results if r["status"] == "success"]
                    if succeeded and len(succeeded) == len(results):
                        self.voice.feedback.speak_result(
                            True,
                            ", ".join(f"{r['card']} {r['location']}" for r in succeeded),
                        )
                    else:
                        failed_reason = next(
                            (r.get("message", "Command failed") for r in results if r["status"] != "success"),
                            "Command failed",
                        )
                        self.voice.feedback.speak_result(False, failed_reason)

                    await ws.send(json.dumps({
                        "type": "vision",
                        "data": {
                            **current_state,
                            "elixir": exec_state["elixir"],
                            "hand": exec_state["hand"],
                        },
                    }))
                    await ws.send(json.dumps(self.build_status_payload()))
        finally:
            self._clients.discard(ws)
            if not self._clients:
                with suppress(Exception):
                    await asyncio.to_thread(self.voice.stop_listening)
            logger.info("Dashboard disconnected")


async def process_ws_request(connection: Any, request: Any) -> Any:
    """Validate Origin header before upgrading WebSocket connections."""
    origin = request.headers.get("Origin") if hasattr(request, "headers") else None
    if not is_allowed_origin(origin):
        logger.warning("Rejected WebSocket connection from disallowed origin: %s", sanitize_log_text(origin))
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
    parser.add_argument("--authorized-adb", action="store_true", help="Enable real ADB taps only in authorized test env")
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
