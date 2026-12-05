"""Tests for M3 controller validation, arena mapping, emergency stop, and execution backends."""

from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

import pytest

from controller import ActionEngine, ArenaBounds, AuthorizedADBBackend, coordinates


def _base_state() -> dict:
    return {
        "elixir": 10,
        "hand": ["Valkyrie", "Fireball", "Knight", "Archers"],
        "valid": True,
        "screen_type": "battle",
        "timestamp_monotonic": 100.0,
    }


def test_sequence_execution_and_state_immutability() -> None:
    engine = ActionEngine()
    state = _base_state()
    cmds = [
        {"card": "Valkyrie", "location": "middle", "action": "deploy"},
        {"card": "Fireball", "location": "right bridge", "action": "deploy"},
    ]
    res = engine.execute(cmds, state, now_monotonic=100.1)
    assert [r["status"] for r in res] == ["success", "success"]
    assert res[-1]["remaining_elixir"] == 2
    assert state["elixir"] == 10  # Caller state is not mutated
    assert len(engine.backend.deployments) == 2


def test_insufficient_elixir_stops_sequence() -> None:
    engine = ActionEngine()
    state = _base_state()
    state["elixir"] = 3
    cmds = [
        {"card": "Valkyrie", "location": "middle", "action": "deploy"},
        {"card": "Knight", "location": "left", "action": "deploy"},
    ]
    res = engine.execute(cmds, state, now_monotonic=100.1)
    assert [r["status"] for r in res] == ["failed", "skipped"]
    assert engine.backend.deployments == []


def test_used_card_unavailable_and_unknown_card_rejected() -> None:
    engine = ActionEngine()
    state = _base_state()
    cmd = {"card": "Valkyrie", "location": "middle", "action": "deploy"}
    res = engine.execute([cmd, cmd], state, now_monotonic=100.1)
    assert [r["status"] for r in res] == ["success", "failed"]

    bad_card = engine.execute(
        {"card": "Mega Knight", "location": "middle", "action": "deploy"}, state, now_monotonic=100.1
    )
    assert bad_card[0]["status"] == "failed"


def test_invalid_card_cost_rejected() -> None:
    engine = ActionEngine(costs={"Valkyrie": 99})
    res = engine.execute(
        {"card": "Valkyrie", "location": "middle", "action": "deploy"},
        _base_state(),
        now_monotonic=100.1,
    )
    assert res[0]["status"] == "failed"
    assert "Invalid configured card cost" in res[0]["reason"]


def test_arena_coordinate_boundaries_and_bounds() -> None:
    with pytest.raises(ValueError):
        coordinates("middle", width=0, height=800)
    with pytest.raises(ValueError):
        coordinates("unknown")
    with pytest.raises(ValueError):
        ArenaBounds(x_min=0.8, x_max=0.2)

    x, y = coordinates("back right", width=600, height=800)
    assert 0 <= x < 600
    assert 0 <= y < 800

    bounded = coordinates("middle", width=1000, height=2000, bounds=ArenaBounds(0.1, 0.2, 0.9, 0.8))
    assert bounded == (500, 1180 - 1 + 0 if False else round((0.2 + 0.65 * 0.6) * 1999))


def test_duplicate_command_and_stale_snapshot_protection() -> None:
    engine = ActionEngine(max_snapshot_age_ms=500.0, duplicate_cooldown_seconds=2.0)
    state = _base_state()
    cmd = [{"card": "Knight", "location": "middle", "action": "deploy"}]

    first = engine.execute(cmd, state, now_monotonic=100.2)
    assert first[0]["status"] == "success"

    dup = engine.execute(cmd, state, now_monotonic=100.4)
    assert dup[0]["status"] == "failed"
    assert "Duplicate" in dup[0]["reason"]

    with pytest.raises(ValueError, match="Stale game snapshot"):
        engine.execute(cmd, state, now_monotonic=105.0)

    non_battle = dict(state, screen_type="deck", valid=False)
    with pytest.raises(ValueError, match="Non-battle"):
        engine.execute(cmd, non_battle, now_monotonic=100.3)


def test_invalid_state_inputs_raise_value_error() -> None:
    engine = ActionEngine()
    cmd = {"card": "Valkyrie", "location": "middle", "action": "deploy"}
    with pytest.raises(ValueError):
        engine.execute(cmd, dict(_base_state(), elixir=float("nan")))
    with pytest.raises(ValueError):
        engine.execute(cmd, dict(_base_state(), elixir=True))
    with pytest.raises(ValueError):
        engine.execute(cmd, dict(_base_state(), hand=["Knight", "Archers"]))


def test_emergency_stop_and_backend_failure() -> None:
    engine = ActionEngine()
    engine.trigger_emergency_stop("Safety halt")
    res = engine.execute(
        {"card": "Knight", "location": "middle", "action": "deploy"},
        _base_state(),
        now_monotonic=100.1,
    )
    assert res[0]["status"] == "failed"
    assert "Emergency stop" in res[0]["reason"]

    engine.clear_emergency_stop()
    res2 = engine.execute(
        {"card": "Knight", "location": "middle", "action": "deploy"},
        _base_state(),
        now_monotonic=100.1,
    )
    assert res2[0]["status"] == "success"

    class BrokenBackend:
        mode = "simulator"

        def deploy(self, *args):
            raise RuntimeError("Backend crashed")

    broken = ActionEngine(BrokenBackend()).execute(
        [
            {"card": "Knight", "location": "middle", "action": "deploy"},
            {"card": "Archers", "location": "left", "action": "deploy"},
        ],
        _base_state(),
        now_monotonic=100.1,
    )
    assert [r["status"] for r in broken] == ["failed", "skipped"]


def test_authorized_adb_backend_gating_and_no_silent_fallback() -> None:
    with pytest.raises(PermissionError):
        AuthorizedADBBackend(authorized=False)

    with (
        patch.dict(os.environ, {"ROYALE_ALLOW_ADB_EXECUTION": "1"}),
        patch("controller.backends.shutil.which", return_value="adb"),
        patch("controller.backends.subprocess.run", return_value=MagicMock(returncode=0)) as run_mock,
    ):
        adb = AuthorizedADBBackend(authorized=True)
        engine = ActionEngine(backend=adb)
        res = engine.execute(
            {"card": "Knight", "location": "middle", "action": "deploy"},
            _base_state(),
            now_monotonic=100.1,
        )
        assert res[0]["status"] == "success"
        assert res[0]["mode"] == "authorized_adb"
        assert run_mock.call_count == 2  # Card tap + arena tap

    # If ADB fails during deploy, it MUST fail visibly and never substitute simulator
    with (
        patch.dict(os.environ, {"ROYALE_ALLOW_ADB_EXECUTION": "1"}),
        patch("controller.backends.shutil.which", return_value="adb"),
        patch(
            "controller.backends.subprocess.run",
            return_value=MagicMock(returncode=1, stderr=b"device offline"),
        ),
    ):
        adb = AuthorizedADBBackend(authorized=True)
        engine = ActionEngine(backend=adb)
        res = engine.execute(
            {"card": "Knight", "location": "middle", "action": "deploy"},
            _base_state(),
            now_monotonic=100.1,
        )
        assert res[0]["status"] == "failed"
        assert res[0]["mode"] == "authorized_adb"


def test_arena_bounds_json_and_simulator_reset(tmp_path) -> None:
    bounds_file = tmp_path / "bounds.json"
    bounds_file.write_text('{"x_min": 0.1, "y_min": 0.2, "x_max": 0.9, "y_max": 0.8}', encoding="utf-8")
    bounds = ArenaBounds.from_json(bounds_file)
    assert bounds.x_min == 0.1
    engine = ActionEngine(arena_bounds=bounds)
    engine.execute(
        {"card": "Knight", "location": "middle", "action": "deploy"}, _base_state(), now_monotonic=100.1
    )
    assert len(engine.backend.deployments) == 1
    engine.backend.reset()
    assert engine.backend.deployments == []
