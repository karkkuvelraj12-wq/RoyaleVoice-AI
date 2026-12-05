"""Property-based tests, security regression tests, and branch-coverage completions."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import bridge
from controller import ActionEngine, AuthorizedADBBackend, coordinates
from integration.protocol import PROTOCOL_VERSION, make_event, validate_ws_message
from integration.security import ReplayNonceGuard, load_allowed_origins
from shared.catalog import CANONICAL_CARDS, CANONICAL_LOCATIONS, canonicalize_card_name, canonicalize_location
from vision import CardDetector, VisionEngine
from voice import handsfree
from voice.command_parser import normalize, parse_commands
from voice.engine import OfflineVoiceEngine, VoiceConfig
from voice.feedback import SpeechFeedbackEngine


@given(st.text(max_size=120))
@settings(max_examples=80, deadline=None)
def test_property_normalize_idempotent_and_parser_safe(text: str) -> None:
    norm = normalize(text)
    assert normalize(norm) == norm
    cmds = parse_commands(text)
    for cmd in cmds:
        assert cmd["card"] in CANONICAL_CARDS
        assert cmd["location"] in CANONICAL_LOCATIONS
        assert cmd["action"] == "deploy"


@given(
    loc=st.sampled_from(list(CANONICAL_LOCATIONS)),
    width=st.integers(min_value=1, max_value=4000),
    height=st.integers(min_value=1, max_value=4000),
)
@settings(max_examples=60)
def test_property_arena_coordinates_always_in_bounds(loc: str, width: int, height: int) -> None:
    x, y = coordinates(loc, width=width, height=height)
    assert 0 <= x < width
    assert 0 <= y < height


@given(
    elixir=st.integers(min_value=0, max_value=10),
    cards=st.lists(st.sampled_from(list(CANONICAL_CARDS)), min_size=1, max_size=5),
    loc=st.sampled_from(list(CANONICAL_LOCATIONS)),
)
@settings(max_examples=60)
def test_property_controller_never_negative_elixir_and_stops_on_fail(
    elixir: int,
    cards: list[str],
    loc: str,
) -> None:
    engine = ActionEngine()
    state = {"elixir": elixir, "hand": ["Knight", "Archers", "Fireball", "Valkyrie"]}
    cmds = [{"card": c, "location": loc, "action": "deploy"} for c in cards]
    results = engine.execute(cmds, state, allow_duplicate=True)

    failed_seen = False
    for r in results:
        if r["status"] == "success":
            assert not failed_seen
            assert 0 <= r["remaining_elixir"] <= 10
        elif r["status"] == "failed":
            failed_seen = True
        elif r["status"] == "skipped":
            assert failed_seen


@given(st.text(max_size=200))
@settings(max_examples=60)
def test_property_ws_validation_never_crashes_unhandled(raw: str) -> None:
    try:
        msg = validate_ws_message(raw)
        assert isinstance(msg, dict)
        assert "type" in msg
    except (ValueError, json.JSONDecodeError):
        pass


def test_replay_nonce_guard_and_allowed_origins_env() -> None:
    guard = ReplayNonceGuard(ttl_sec=2.0, max_entries=2)
    assert guard.check_and_record("n1", now=10.0) is True
    assert guard.check_and_record("n1", now=11.0) is False
    assert guard.check_and_record("n2", now=11.5) is True
    assert guard.check_and_record("n3", now=11.8) is True  # Evicts oldest (n1)
    assert guard.check_and_record("n1", now=12.5) is True  # Expired / evicted

    with patch.dict(os.environ, {"ROYALE_ALLOWED_ORIGINS": "http://127.0.0.1:8080, "}):
        origins = load_allowed_origins()
        assert "http://127.0.0.1:8080" in origins


def test_ws_protocol_request_id_and_replay_rejection() -> None:
    with pytest.raises(ValueError, match="request_id"):
        validate_ws_message(json.dumps({"type": "get_status", "request_id": ""}))

    ev = make_event("status", data={"ok": True})
    assert ev["protocol_version"] == PROTOCOL_VERSION

    class StubWS:
        def __init__(self, msgs: list[str]) -> None:
            self._msgs = msgs
            self.sent: list[dict] = []

        async def send(self, raw: str) -> None:
            self.sent.append(json.loads(raw))

        def __aiter__(self):
            return self._iter()

        async def _iter(self):
            for m in self._msgs:
                yield m
                await asyncio.sleep(0)

    async def scenario() -> None:
        ve = OfflineVoiceEngine(
            config=VoiceConfig(tts_enabled=False),
            model_factory=lambda *a, **kw: MagicMock(),
        )
        srv = bridge.RoyaleVoiceBridge(live_mode=False, voice_engine=ve)
        ws = StubWS(
            [
                json.dumps({"type": "get_status", "request_id": "req-1"}),
                json.dumps({"type": "get_status", "request_id": "req-1"}),
                json.dumps({"type": "start_listening"}),
            ]
        )
        srv.controller.trigger_emergency_stop("locked")
        with patch.object(ve, "get_microphones", return_value=[]):
            await srv.handle_client(ws)

        errors = [m["message"] for m in ws.sent if m["type"] == "error"]
        assert any("Duplicate request_id" in e for e in errors)
        assert any("Clear emergency stop" in e for e in errors)

    asyncio.run(scenario())


def test_bridge_set_config_restarts_listener_and_refresh_error() -> None:
    class StubWS:
        def __init__(self, msgs: list[str]) -> None:
            self._msgs = msgs
            self.sent: list[dict] = []

        async def send(self, raw: str) -> None:
            self.sent.append(json.loads(raw))

        def __aiter__(self):
            return self._iter()

        async def _iter(self):
            for m in self._msgs:
                yield m
                await asyncio.sleep(0)

    async def scenario() -> None:
        ve = OfflineVoiceEngine(
            config=VoiceConfig(tts_enabled=False),
            model_factory=lambda *a, **kw: MagicMock(),
        )
        srv = bridge.RoyaleVoiceBridge(live_mode=False, voice_engine=ve)
        ve.is_listening = True
        ws = StubWS(
            [
                json.dumps(
                    {"type": "set_config", "model": "small.en", "min_confidence": 0.5, "tts_enabled": False}
                ),
                json.dumps({"type": "refresh_vision"}),
            ]
        )
        with (
            patch.object(ve, "get_microphones", return_value=[]),
            patch.object(ve, "stop_listening") as stop_mock,
            patch.object(ve, "start_listening") as start_mock,
            patch.object(srv, "get_vision_state", side_effect=RuntimeError("camera lost")),
        ):
            await srv.handle_client(ws)
            assert stop_mock.called
            assert start_mock.called

        assert any(m["type"] == "error" and "Vision refresh failed" in m["message"] for m in ws.sent)

    asyncio.run(scenario())


def test_bridge_cli_and_serve_bridge_lifecycle() -> None:
    async def check() -> None:
        class FakeServeCtx:
            async def __aenter__(self):
                return None

            async def __aexit__(self, *args):
                return False

        async def cancel_future():
            raise asyncio.CancelledError()

        with (
            patch("bridge.websockets.serve", return_value=FakeServeCtx()),
            patch("bridge.asyncio.Future", side_effect=cancel_future),
        ):
            with pytest.raises(asyncio.CancelledError):
                await bridge.serve_bridge(host="127.0.0.1", port=8765)

    asyncio.run(check())

    with (
        patch.object(sys, "argv", ["bridge.py", "--port", "9999"]),
        patch("bridge.asyncio.run", side_effect=lambda coro: coro.close()) as run_mock,
    ):
        bridge.main()
        assert run_mock.called


def test_controller_extra_branches_and_adb_edge_cases() -> None:
    engine = ActionEngine()
    state = {"elixir": 10, "hand": ["Knight", "Archers", "Fireball", "Valkyrie"]}
    with pytest.raises(ValueError, match="non-empty"):
        engine.execute([], state)
    with pytest.raises(ValueError, match="maximum length"):
        engine.execute([{"card": "Knight", "location": "middle", "action": "deploy"}] * 21, state)

    bad_cmd = engine.execute([{"card": 123, "location": "middle", "action": "deploy"}], state)  # type: ignore[list-item]
    assert bad_cmd[0]["status"] == "failed"

    bad_loc = engine.execute([{"card": "Knight", "location": 456, "action": "deploy"}], state)  # type: ignore[list-item]
    assert bad_loc[0]["status"] == "failed"

    with (
        patch.dict(os.environ, {"ROYALE_ALLOW_ADB_EXECUTION": "1"}),
        patch("controller.backends.shutil.which", return_value=None),
    ):
        with pytest.raises(RuntimeError, match="ADB executable"):
            AuthorizedADBBackend(authorized=True)

    with (
        patch.dict(os.environ, {"ROYALE_ALLOW_ADB_EXECUTION": "1"}),
        patch("controller.backends.shutil.which", return_value="adb"),
    ):
        adb = AuthorizedADBBackend(authorized=True)
        with pytest.raises(ValueError, match="Invalid hand slot"):
            adb.deploy("Knight", 9, (100, 100))


def test_vision_extra_branches_and_catalog_edges(tmp_path: Path) -> None:
    assert canonicalize_card_name(123) is None  # type: ignore[arg-type]
    assert canonicalize_location(123) is None  # type: ignore[arg-type]

    # Unreadable PNG template skipped cleanly
    (tmp_path / "Knight.png").write_text("not-an-image", encoding="utf-8")
    det = CardDetector(cards_dir=tmp_path)
    assert det.templates == {}

    # 2D grayscale frame rejected by ScreenClassifier & VisionEngine
    ve = VisionEngine()
    gray_2d = np.zeros((200, 200), dtype=np.uint8)
    st_2d = ve.get_game_state(gray_2d)
    assert st_2d["valid"] is False
    assert st_2d["screen_type"] == "invalid"
    assert ve.is_snapshot_fresh("not-a-dict") is False  # type: ignore[arg-type]
    assert ve.is_snapshot_fresh({"valid": True, "screen_type": "battle"}) is False


def test_voice_handsfree_and_feedback_worker_branches(tmp_path: Path) -> None:
    out_file = tmp_path / "voice_command.json"
    handsfree._write_ipc_command(out_file, {"type": "voice", "commands": []})
    assert json.loads(out_file.read_text(encoding="utf-8"))["type"] == "voice"

    with (
        patch.object(sys, "argv", ["handsfree.py", "--list-mics"]),
        patch("voice.handsfree.list_compatible_microphones", return_value=[]),
    ):
        assert handsfree.main() == 0

    fake_engine = MagicMock()
    fake_engine.is_listening = True
    fake_engine.last_error = None

    def capture_cb(*, on_transcription):
        on_transcription(
            SimpleNamespace(
                transcript="",
                commands=[],
                confidence=0.0,
                rejected_reason="No speech",
                latency_ms=10.0,
            )
        )
        on_transcription(
            SimpleNamespace(
                transcript="Drop Knight middle",
                commands=[{"card": "Knight", "location": "middle", "action": "deploy"}],
                confidence=0.9,
                rejected_reason=None,
                latency_ms=15.0,
                to_payload=lambda: {
                    "type": "voice",
                    "commands": [{"card": "Knight", "location": "middle", "action": "deploy"}],
                },
            )
        )
        on_transcription(
            SimpleNamespace(
                transcript="bad input",
                commands=[],
                confidence=0.8,
                rejected_reason="Missing arena location",
                latency_ms=12.0,
            )
        )
        return SimpleNamespace(index=1, name="Mock Mic")

    fake_engine.start_listening.side_effect = capture_cb
    with (
        patch.object(sys, "argv", ["handsfree.py", "--no-tts"]),
        patch("voice.handsfree.OfflineVoiceEngine", return_value=fake_engine),
        patch("voice.handsfree.time.sleep", side_effect=KeyboardInterrupt),
        patch("voice.handsfree._write_ipc_command") as ipc_mock,
    ):
        assert handsfree.main() == 0
        assert ipc_mock.called
        assert fake_engine.close.called


def test_screen_capture_max_bytes_and_vision_main(capsys) -> None:
    from vision import screen_capture, vision_engine

    oversized = MagicMock(returncode=0, stdout=b"x" * (screen_capture.MAX_CAPTURE_BYTES + 1), stderr=b"")
    with (
        patch("vision.screen_capture.shutil.which", return_value="adb"),
        patch("vision.screen_capture.subprocess.run", return_value=oversized),
    ):
        with pytest.raises(RuntimeError, match="maximum allowed size"):
            screen_capture.capture_screen(backend="adb", force_refresh=True)

    fake_bgra = np.zeros((100, 100, 4), dtype=np.uint8)
    fake_sct = MagicMock()
    fake_sct.monitors = [None, {"top": 0, "left": 0, "width": 100, "height": 100}]
    fake_sct.grab.return_value = fake_bgra
    fake_sct.__enter__ = MagicMock(return_value=fake_sct)
    fake_sct.__exit__ = MagicMock(return_value=False)
    with patch("mss.mss", return_value=fake_sct):
        img = screen_capture.capture_screen(backend="mss")
        assert img.shape == (100, 100, 3)

    vision_engine.main()
    captured = capsys.readouterr().out
    assert "Inference latency" in captured


def test_bridge_authorized_adb_init_and_closed_loop_callbacks() -> None:
    ve = OfflineVoiceEngine(
        config=VoiceConfig(tts_enabled=False),
        model_factory=lambda *a, **kw: MagicMock(),
    )
    with (
        patch.dict(os.environ, {"ROYALE_ALLOW_ADB_EXECUTION": "1"}),
        patch("controller.backends.shutil.which", return_value="adb"),
    ):
        srv = bridge.RoyaleVoiceBridge(authorized_adb=True, voice_engine=ve)
        assert srv.controller.execution_mode == "authorized_adb"

    # Loop is None -> callbacks return safely without raising
    srv._loop = None
    srv._on_voice_transcription(
        SimpleNamespace(control_intent=None, to_payload=lambda: {"type": "voice"})  # type: ignore[arg-type]
    )
    srv._on_voice_status({})

    class BoomTTS:
        def speak_blocking(self, text: str) -> None:
            raise RuntimeError("audio device busy")

    fb = SpeechFeedbackEngine(enabled=True, guard_seconds=0.05, backend=BoomTTS())
    try:
        fb.speak("Test error branch")
        import time

        time.sleep(0.15)
        assert len(fb.spoken_history) == 1
    finally:
        fb.close()

    # Verify OfflineVoiceEngine rejects duplicate start_listening and ignores closed loop callbacks
    eng = OfflineVoiceEngine(
        config=VoiceConfig(tts_enabled=False),
        model_factory=lambda *a, **kw: MagicMock(),
    )
    eng.is_listening = True
    eng._active_mic = SimpleNamespace(index=0)  # type: ignore[assignment]
    assert eng.start_listening(lambda _: None) is eng._active_mic
    eng._active_mic = None
    with pytest.raises(RuntimeError, match="already listening"):
        eng.start_listening(lambda _: None)
    eng.is_listening = False
