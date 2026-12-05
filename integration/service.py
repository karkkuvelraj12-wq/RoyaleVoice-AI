"""Integration coordinator bridging M1 Voice, M2 Vision, M3 Controller, and M4 WebSocket clients."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

import cv2

from controller import ActionEngine, AuthorizedADBBackend
from vision.screen_capture import ScreenCaptureManager
from vision.vision_engine import VisionEngine
from voice.engine import OfflineVoiceEngine, VoiceConfig, VoiceTranscription

from .protocol import PROTOCOL_VERSION, make_event, validate_ws_message
from .security import ReplayNonceGuard, SlidingWindowRateLimiter, sanitize_log_text

ROOT = Path(__file__).resolve().parents[1]
logger = logging.getLogger("royalevoice.bridge")

MessageHandler = Callable[[Any, dict[str, Any]], Awaitable[None]]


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
        self.controller = self._init_controller(controller, authorized_adb)
        self.voice = voice_engine or OfflineVoiceEngine(config=VoiceConfig())

        self._vision_lock = asyncio.Lock()
        self._clients: set[Any] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._last_capture_latency_ms: float | None = None
        self._replay_guard = ReplayNonceGuard()
        self._handlers: dict[str, MessageHandler] = {
            "get_status": self._handle_get_status,
            "refresh_vision": self._handle_refresh_vision,
            "set_config": self._handle_set_config,
            "start_listening": self._handle_start_listening,
            "stop_listening": self._handle_stop_listening,
            "emergency_stop": self._handle_emergency_stop,
            "resume": self._handle_resume,
            "commands": self._handle_commands,
        }

    @staticmethod
    def _init_controller(controller: ActionEngine | None, authorized_adb: bool) -> ActionEngine:
        if controller is not None:
            return controller
        if authorized_adb:
            return ActionEngine(backend=AuthorizedADBBackend(authorized=True))
        return ActionEngine()

    async def get_vision_state(self, *, force_refresh: bool = False) -> dict[str, Any]:
        """Acquire a live read-only screenshot or calibrated reference frame and run M2."""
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
            return await asyncio.to_thread(
                self.vision.get_game_state,
                frame,
                capture_latency_ms=cap_ms,
                source=source,
                captured_monotonic=cap_mono,
            )

    def build_status_payload(self) -> dict[str, Any]:
        """Build real module health and telemetry payload for M4 dashboard."""
        perception = f"live_{self.capture_manager.backend}" if self.live_mode else "reference_image"
        return make_event(
            "status",
            data={
                "bridge_connected": True,
                "perception_mode": perception,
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
        )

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
                await self.broadcast({"protocol_version": PROTOCOL_VERSION, **result.to_payload()})
                return
            await self.broadcast({"protocol_version": PROTOCOL_VERSION, **result.to_payload()})
            await self.broadcast(self.build_status_payload())

        asyncio.run_coroutine_threadsafe(_dispatch(), loop)

    def _on_voice_status(self, _info: dict[str, Any]) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        asyncio.run_coroutine_threadsafe(self.broadcast(self.build_status_payload()), loop)

    async def _send_json(self, ws: Any, event_type: str, **fields: Any) -> None:
        await ws.send(json.dumps(make_event(event_type, **fields)))

    async def _send_vision(self, ws: Any, state: dict[str, Any]) -> None:
        await self._send_json(ws, "vision_preview", data=state)
        await self._send_json(ws, "vision", data=state)

    async def _handle_get_status(self, ws: Any, _data: dict[str, Any]) -> None:
        await ws.send(json.dumps(self.build_status_payload()))

    async def _handle_refresh_vision(self, ws: Any, _data: dict[str, Any]) -> None:
        try:
            state = await self.get_vision_state(force_refresh=True)
            await self._send_vision(ws, state)
            await ws.send(json.dumps(self.build_status_payload()))
        except Exception as error:
            await self._send_json(ws, "error", message=f"Vision refresh failed: {error}")

    async def _handle_set_config(self, ws: Any, data: dict[str, Any]) -> None:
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
            await self._send_json(ws, "error", message=f"Config error: {error}")

    async def _handle_start_listening(self, ws: Any, _data: dict[str, Any]) -> None:
        if self.controller.emergency_stopped:
            await self._send_json(
                ws,
                "error",
                message="Clear emergency stop before starting voice capture.",
            )
            return
        try:
            await asyncio.to_thread(
                self.voice.start_listening,
                self._on_voice_transcription,
                self._on_voice_status,
            )
            await self.broadcast(self.build_status_payload())
        except Exception as error:
            await self._send_json(ws, "error", message=f"Microphone unavailable: {error}")
            await self.broadcast(self.build_status_payload())

    async def _handle_stop_listening(self, _ws: Any, _data: dict[str, Any]) -> None:
        await asyncio.to_thread(self.voice.stop_listening)
        await self.broadcast(self.build_status_payload())

    async def _handle_emergency_stop(self, _ws: Any, _data: dict[str, Any]) -> None:
        self.controller.trigger_emergency_stop("Dashboard emergency stop")
        await asyncio.to_thread(self.voice.stop_listening)
        self.voice.feedback.speak("Emergency stop activated.")
        await self.broadcast(self.build_status_payload())

    async def _handle_resume(self, _ws: Any, _data: dict[str, Any]) -> None:
        self.controller.clear_emergency_stop()
        await self.broadcast(self.build_status_payload())

    async def _resolve_execution_state(
        self,
        ws: Any,
        commands: list[dict[str, Any]],
        data: dict[str, Any],
    ) -> dict[str, Any] | None:
        if self.live_mode:
            try:
                current_state = await self.get_vision_state(force_refresh=True)
                await self._send_vision(ws, current_state)
                return current_state
            except Exception as error:
                for command in commands:
                    await self._send_json(
                        ws,
                        "action_result",
                        data={
                            "card": command.get("card"),
                            "location": command.get("location"),
                            "status": "failed",
                            "mode": self.controller.execution_mode,
                            "message": f"Capture failed: {error}",
                        },
                    )
                return None

        state_payload = data.get("state")
        if state_payload is not None:
            return dict(state_payload)
        return await self.get_vision_state(force_refresh=False)

    @staticmethod
    def _clone_exec_state(current_state: dict[str, Any]) -> dict[str, Any]:
        exec_state: dict[str, Any] = {
            "elixir": current_state["elixir"],
            "hand": list(current_state["hand"]),
        }
        for key in ("valid", "screen_type", "timestamp_monotonic"):
            if key in current_state:
                exec_state[key] = current_state[key]
        return exec_state

    async def _emit_execution_results(
        self,
        ws: Any,
        commands: list[dict[str, Any]],
        results: list[dict[str, Any]],
        exec_state: dict[str, Any],
        current_state: dict[str, Any],
    ) -> None:
        for command, result in zip(commands, results, strict=True):
            result["location"] = command.get("location")
            result["message"] = result.get(
                "reason",
                f"Executed by M3 ({self.controller.execution_mode})",
            )
            if result["status"] == "skipped":
                result["status"] = "failed"
            if result["status"] == "success":
                exec_state["elixir"] = result["remaining_elixir"]
                exec_state["hand"][result["slot"]] = "Unknown"
            await self._send_json(ws, "action_result", data=result)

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

        await self._send_json(
            ws,
            "vision",
            data={
                **current_state,
                "elixir": exec_state["elixir"],
                "hand": exec_state["hand"],
            },
        )
        await ws.send(json.dumps(self.build_status_payload()))

    async def _handle_commands(self, ws: Any, data: dict[str, Any]) -> None:
        commands = data["commands"]
        current_state = await self._resolve_execution_state(ws, commands, data)
        if current_state is None:
            return

        exec_state = self._clone_exec_state(current_state)
        try:
            results = self.controller.execute(commands, exec_state)
        except Exception as error:
            for command in commands:
                await self._send_json(
                    ws,
                    "action_result",
                    data={
                        "card": command.get("card"),
                        "location": command.get("location"),
                        "status": "failed",
                        "mode": self.controller.execution_mode,
                        "message": str(error),
                    },
                )
            self.voice.feedback.speak_result(False, str(error))
            await ws.send(json.dumps(self.build_status_payload()))
            return

        await self._emit_execution_results(ws, commands, results, exec_state, current_state)

    async def _send_initial_snapshot(self, ws: Any) -> None:
        await ws.send(json.dumps(self.build_status_payload()))
        try:
            state = await self.get_vision_state(force_refresh=True)
            await self._send_vision(ws, state)
            await ws.send(json.dumps(self.build_status_payload()))
        except Exception as error:
            logger.warning("Initial vision error: %s", sanitize_log_text(error))

    async def handle_client(self, ws: Any) -> None:
        """Handle a single dashboard WebSocket session with strict validation and cleanup."""
        self._loop = asyncio.get_running_loop()
        self._clients.add(ws)
        limiter = SlidingWindowRateLimiter()
        logger.info("Dashboard connected")

        try:
            await self._send_initial_snapshot(ws)
            async for raw in ws:
                if not limiter.allow():
                    await self._send_json(
                        ws,
                        "error",
                        message="Rate limit exceeded; slow down requests.",
                    )
                    continue
                try:
                    data = validate_ws_message(raw)
                except Exception as error:
                    await self._send_json(ws, "error", message=f"Invalid message: {error}")
                    continue

                req_id = data.get("request_id")
                if isinstance(req_id, str) and not self._replay_guard.check_and_record(req_id):
                    await self._send_json(ws, "error", message="Duplicate request_id replayed.")
                    continue

                msg_type = data["type"]
                logger.info("WS message received: type=%s", sanitize_log_text(msg_type))
                await self._handlers[msg_type](ws, data)
        finally:
            self._clients.discard(ws)
            if not self._clients:
                with suppress(Exception):
                    await asyncio.to_thread(self.voice.stop_listening)
            logger.info("Dashboard disconnected")
