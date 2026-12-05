"""Tests for WebSocket bridge security, schema validation, e2e execution, and main.py CLI."""

from __future__ import annotations

import asyncio
import json
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

import bridge
import main as cli_main
from voice.engine import OfflineVoiceEngine, VoiceConfig, VoiceTranscription


class FakeWebSocket:
    """In-memory async WebSocket stub so bridge integration tests run in any sandbox/CI."""

    def __init__(self, incoming_messages: list[str]) -> None:
        self._incoming = list(incoming_messages)
        self.sent: list[dict] = []

    async def send(self, raw: str) -> None:
        self.sent.append(json.loads(raw))

    def __aiter__(self):
        return self._iter_messages()

    async def _iter_messages(self):
        for msg in self._incoming:
            yield msg
            await asyncio.sleep(0)


def test_origin_validation_rate_limit_and_log_sanitization() -> None:
    assert bridge.is_allowed_origin("http://127.0.0.1:5173") is True
    assert bridge.is_allowed_origin("http://localhost:5173") is True
    assert bridge.is_allowed_origin("https://evil.example") is False
    assert bridge.sanitize_log_text("bad\r\n[INFO] forged") == "bad  [INFO] forged"

    limiter = bridge.SlidingWindowRateLimiter(max_events=2, window_sec=5.0)
    assert limiter.allow(now=1.0) is True
    assert limiter.allow(now=2.0) is True
    assert limiter.allow(now=3.0) is False
    assert limiter.allow(now=7.0) is True


def test_process_ws_request_origin_enforcement() -> None:
    async def check() -> None:
        conn = MagicMock()
        conn.respond.return_value = "403_RESPONSE"

        ok_req = SimpleNamespace(headers={"Origin": "http://127.0.0.1:5173"})
        assert await bridge.process_ws_request(conn, ok_req) is None

        bad_req = SimpleNamespace(headers={"Origin": "https://evil.example"})
        assert await bridge.process_ws_request(conn, bad_req) == "403_RESPONSE"
        conn.respond.assert_called_once_with(403, "Forbidden origin\n")

    asyncio.run(check())


def test_ws_message_schema_validation() -> None:
    valid = bridge.validate_ws_message(
        json.dumps(
            {"type": "commands", "commands": [{"card": "Knight", "location": "middle", "action": "deploy"}]}
        )
    )
    assert valid["type"] == "commands"

    for bad_raw in [
        "{not json",
        json.dumps([1, 2, 3]),
        json.dumps({"type": "exec_shell"}),
        json.dumps({"type": "commands", "commands": []}),
        json.dumps(
            {"type": "commands", "commands": [{"card": "Dragon", "location": "middle", "action": "deploy"}]}
        ),
        json.dumps(
            {"type": "commands", "commands": [{"card": "Knight", "location": "middle", "action": "delete"}]}
        ),
        json.dumps({"type": "set_config", "model": "gpt-4"}),
        json.dumps({"type": "set_config", "min_confidence": 2.0}),
        "x" * (bridge.MAX_WS_MESSAGE_BYTES + 10),
    ]:
        with pytest.raises((ValueError, json.JSONDecodeError)):
            bridge.validate_ws_message(bad_raw)


def test_end_to_end_bridge_handler_simulator_and_security() -> None:
    async def scenario() -> None:
        voice_engine = OfflineVoiceEngine(
            config=VoiceConfig(tts_enabled=False),
            model_factory=lambda *a, **kw: MagicMock(),
        )
        srv_bridge = bridge.RoyaleVoiceBridge(live_mode=False, voice_engine=voice_engine)

        ws = FakeWebSocket(
            [
                "{bad json",
                json.dumps(
                    {
                        "type": "commands",
                        "commands": [{"card": "Knight", "location": "middle", "action": "deploy"}],
                        "state": {"elixir": 10, "hand": ["Giant", "Knight", "Mini P.E.K.K.A.", "Fireball"]},
                    }
                ),
                json.dumps({"type": "emergency_stop"}),
                json.dumps(
                    {
                        "type": "commands",
                        "commands": [{"card": "Fireball", "location": "right bridge", "action": "deploy"}],
                        "state": {"elixir": 7, "hand": ["Giant", "Unknown", "Mini P.E.K.K.A.", "Fireball"]},
                    }
                ),
                json.dumps({"type": "resume"}),
                json.dumps(
                    {"type": "set_config", "model": "small.en", "min_confidence": 0.55, "tts_enabled": False}
                ),
                json.dumps({"type": "start_listening"}),
                json.dumps({"type": "refresh_vision"}),
                json.dumps({"type": "get_status"}),
            ]
        )

        with (
            patch.object(voice_engine, "get_microphones", return_value=[]),
            patch.object(voice_engine, "start_listening", side_effect=RuntimeError("No mic found")),
        ):
            await srv_bridge.handle_client(ws)

        types = [m["type"] for m in ws.sent]
        assert "status" in types
        assert "vision" in types
        assert "error" in types
        assert "action_result" in types

        errors = [m["message"] for m in ws.sent if m["type"] == "error"]
        assert any("Invalid message" in e for e in errors)
        assert any("Microphone unavailable" in e for e in errors)

        actions = [m["data"] for m in ws.sent if m["type"] == "action_result"]
        assert actions[0]["status"] == "success"
        assert actions[0]["remaining_elixir"] == 7.0
        assert actions[1]["status"] == "failed"
        assert "Emergency stop" in actions[1]["message"]

        assert voice_engine.config.model_name == "small.en"
        assert voice_engine.config.min_confidence == 0.55

        # Verify voice callback schedules broadcast safely when loop is active
        ws_live = FakeWebSocket([])
        srv_bridge._clients.add(ws_live)
        srv_bridge._loop = asyncio.get_running_loop()
        srv_bridge._on_voice_transcription(
            VoiceTranscription(
                transcript="Drop Archers left",
                commands=[{"card": "Archers", "location": "left", "action": "deploy"}],
                confidence=0.91,
                no_speech_prob=0.02,
                latency_ms=110.0,
            )
        )
        await asyncio.sleep(0.05)
        assert any(m["type"] == "voice" and m["commands"][0]["card"] == "Archers" for m in ws_live.sent)

        # Verify voice emergency stop callback halts controller and broadcasts status
        srv_bridge._on_voice_transcription(
            VoiceTranscription(
                transcript="Emergency stop",
                commands=[],
                confidence=0.95,
                no_speech_prob=0.01,
                latency_ms=80.0,
                rejected_reason="Control stop requested",
                control_intent="emergency_stop",
            )
        )
        await asyncio.sleep(0.05)
        assert srv_bridge.controller.emergency_stopped is True

    asyncio.run(scenario())


def test_bridge_live_mode_rate_limit_and_error_paths() -> None:
    async def scenario() -> None:
        from pathlib import Path

        import cv2

        from vision.screen_capture import FrameSnapshot

        ref = cv2.imread(str(Path(__file__).resolve().parents[1] / "assets/screenshots/reference.png"))
        assert ref is not None

        voice_engine = OfflineVoiceEngine(
            config=VoiceConfig(tts_enabled=False),
            model_factory=lambda *a, **kw: MagicMock(),
        )
        srv_bridge = bridge.RoyaleVoiceBridge(
            live_mode=True, capture_backend="mss", voice_engine=voice_engine
        )

        # 1. Live capture success followed by commands using live vision state (no client state)
        snap = FrameSnapshot(
            frame=ref,
            timestamp_monotonic=1000.0,
            captured_at="2026-12-05T00:00:00+00:00",
            capture_latency_ms=5.0,
            source="live_mss",
            frame_id=1,
        )
        msgs = [
            json.dumps({"type": "stop_listening"}),
            json.dumps(
                {
                    "type": "commands",
                    "commands": [{"card": "Knight", "location": "middle", "action": "deploy"}],
                }
            ),
        ] + [json.dumps({"type": "get_status"}) for _ in range(45)]

        ws = FakeWebSocket(msgs)
        with (
            patch.object(voice_engine, "get_microphones", return_value=[]),
            patch.object(srv_bridge.capture_manager, "capture", return_value=snap),
            patch("integration.service.time.monotonic", return_value=1000.1),
        ):
            await srv_bridge.handle_client(ws)

        assert any(m["type"] == "action_result" and m["data"]["status"] == "success" for m in ws.sent)
        assert any(m["type"] == "error" and "Rate limit exceeded" in m["message"] for m in ws.sent)

        # 2. Live capture failure reports failed action_result visibly
        ws_err = FakeWebSocket(
            [
                json.dumps(
                    {
                        "type": "commands",
                        "commands": [{"card": "Knight", "location": "middle", "action": "deploy"}],
                    }
                ),
            ]
        )
        with (
            patch.object(voice_engine, "get_microphones", return_value=[]),
            patch.object(srv_bridge.capture_manager, "capture", side_effect=RuntimeError("ADB disconnected")),
        ):
            await srv_bridge.handle_client(ws_err)
        assert any(
            m["type"] == "action_result"
            and m["data"]["status"] == "failed"
            and "Capture failed" in m["data"]["message"]
            for m in ws_err.sent
        )

    asyncio.run(scenario())


def test_bridge_broadcast_removes_dead_clients() -> None:
    async def check() -> None:
        voice_engine = OfflineVoiceEngine(
            config=VoiceConfig(tts_enabled=False),
            model_factory=lambda *a, **kw: MagicMock(),
        )
        srv_bridge = bridge.RoyaleVoiceBridge(live_mode=False, voice_engine=voice_engine)

        class DeadWS:
            async def send(self, _raw: str) -> None:
                raise ConnectionError("closed")

        dead = DeadWS()
        srv_bridge._clients.add(dead)
        await srv_bridge.broadcast({"type": "ping"})
        assert dead not in srv_bridge._clients

    asyncio.run(check())


def test_bridge_config_errors_and_controller_exception_handling() -> None:
    async def scenario() -> None:
        voice_engine = OfflineVoiceEngine(
            config=VoiceConfig(tts_enabled=False),
            model_factory=lambda *a, **kw: MagicMock(),
        )
        srv_bridge = bridge.RoyaleVoiceBridge(live_mode=False, voice_engine=voice_engine)

        ws = FakeWebSocket(
            [
                json.dumps({"type": "set_config", "device": "missing-mic"}),
                json.dumps(
                    {
                        "type": "commands",
                        "commands": [{"card": "Knight", "location": "middle", "action": "deploy"}],
                        "state": {
                            "elixir": 10,
                            "hand": ["Giant", "Knight", "Mini P.E.K.K.A.", "Fireball"],
                            "screen_type": "deck",
                            "valid": False,
                        },
                    }
                ),
            ]
        )
        with (
            patch.object(voice_engine, "get_microphones", return_value=[]),
            patch.object(voice_engine, "update_config", side_effect=ValueError("bad device")),
        ):
            await srv_bridge.handle_client(ws)

        assert any(m["type"] == "error" and "Config error" in m["message"] for m in ws.sent)
        assert any(
            m["type"] == "action_result"
            and m["data"]["status"] == "failed"
            and "Non-battle" in m["data"]["message"]
            for m in ws.sent
        )

    asyncio.run(scenario())


def test_bridge_validate_extra_branches() -> None:
    for bad in [
        b"{bad",
        123,  # type: ignore[arg-type]
        json.dumps(
            {
                "type": "commands",
                "commands": {"card": "Knight", "location": "middle", "action": "deploy"},
                "state": "bad",
            }
        ),
        json.dumps(
            {
                "type": "commands",
                "commands": {"card": "Knight", "location": "middle", "action": "deploy"},
                "state": {"hand": ["Knight"], "elixir": 5},
            }
        ),
        json.dumps(
            {
                "type": "commands",
                "commands": {"card": "Knight", "location": "middle", "action": "deploy"},
                "state": {"hand": ["Knight", "Archers", "Giant", "Fireball"], "elixir": 99},
            }
        ),
        json.dumps({"type": "set_config", "tts_enabled": "yes"}),
        json.dumps({"type": "set_config", "device": [1, 2]}),
    ]:
        with pytest.raises((ValueError, json.JSONDecodeError)):
            bridge.validate_ws_message(bad)  # type: ignore[arg-type]


def test_cli_main_simulator_runner(tmp_path) -> None:
    with patch.object(sys, "argv", ["main.py"]):
        assert cli_main.main() == 0

    bad_file = tmp_path / "missing.json"
    with patch.object(sys, "argv", ["main.py", "--input", str(bad_file)]):
        assert cli_main.main() == 2
