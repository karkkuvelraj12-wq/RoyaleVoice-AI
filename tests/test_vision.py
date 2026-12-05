"""Tests for M2 computer vision: screen classification, cards, elixir, capture, and freshness."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
import pytest

from vision import (
    CardDetector,
    ElixirDetector,
    ScreenCaptureManager,
    VisionEngine,
)

ROOT = Path(__file__).resolve().parents[1]


def _make_synthetic_elixir_bar(ref_frame: np.ndarray, filled_segments: int) -> np.ndarray:
    """Create a synthetic frame with 0..10 filled elixir segments based on reference.png geometry."""
    frame = ref_frame.copy()
    h, w = frame.shape[:2]
    # Darken segments beyond filled_segments inside the elixir region
    r = ElixirDetector().region
    x = int(r["x"] * w)
    y = int(r["y"] * h)
    ew = int(r["w"] * w)
    eh = int(r["h"] * h)
    cutoff = x + int((filled_segments / 10.0) * ew)
    frame[y : y + eh, cutoff : x + ew] = (25, 20, 30)
    return frame


def test_real_reference_battle_screenshot_perception() -> None:
    frame = cv2.imread(str(ROOT / "assets/screenshots/reference.png"))
    assert frame is not None
    engine = VisionEngine()
    state = engine.get_game_state(frame, capture_latency_ms=0.0, source="reference")

    assert state["valid"] is True
    assert state["screen_type"] == "battle"
    assert state["elixir"] == 10
    assert state["hand"] == ["Giant", "Knight", "Mini P.E.K.K.A.", "Fireball"]
    assert all(d["confidence"] >= 0.85 for d in state["card_details"])
    assert engine.is_snapshot_fresh(state) is True


def test_real_collection_deck_screen_rejected() -> None:
    frame = cv2.imread(str(ROOT / "assets/screenshots/collection.png"))
    assert frame is not None
    engine = VisionEngine()
    state = engine.get_game_state(frame)

    assert state["valid"] is False
    assert state["screen_type"] == "deck"
    assert state["hand"] == ["Unknown", "Unknown", "Unknown", "Unknown"]
    assert engine.is_snapshot_fresh(state) is False


@pytest.mark.parametrize(
    "bad_frame",
    [None, np.array([]), np.zeros((50, 50, 3), dtype=np.uint8), np.full((600, 300, 3), 120, dtype=np.uint8)],
)
def test_corrupted_and_blank_screenshots_rejected(bad_frame) -> None:
    engine = VisionEngine()
    state = engine.get_game_state(bad_frame)
    assert state["valid"] is False
    assert state["screen_type"] == "invalid"


def test_menu_and_match_result_screens_rejected() -> None:
    engine = VisionEngine()
    # Non-battle noisy menu frame
    rng = np.random.default_rng(42)
    menu_frame = rng.integers(30, 90, size=(800, 450, 3), dtype=np.uint8)
    menu_state = engine.get_game_state(menu_frame)
    assert menu_state["valid"] is False
    assert menu_state["screen_type"] in ("menu", "invalid")

    # Darkened match-result overlay with bright gold/red center banner
    result_frame = np.full((800, 450, 3), 35, dtype=np.uint8)
    result_frame[260:440, 70:380] = (0, 200, 255)  # Bright gold BGR banner
    result_frame[680:790, :] = (40, 40, 45)  # Dimmed bottom tray
    res_state = engine.get_game_state(result_frame)
    assert res_state["valid"] is False
    assert res_state["screen_type"] == "match_result"


def test_shifted_and_grayed_out_cards_recognized() -> None:
    ref = cv2.imread(str(ROOT / "assets/screenshots/reference.png"))
    assert ref is not None
    detector = CardDetector()

    # Shift card regions by 4 pixels horizontally/vertically
    shifted = np.roll(ref, shift=(4, -4), axis=(0, 1))
    shifted_res = detector.detect_detailed(shifted)
    assert [m.card for m in shifted_res] == ["Giant", "Knight", "Mini P.E.K.K.A.", "Fireball"]

    # Desaturate & darken bottom card tray (simulating grayed-out unaffordable cards)
    gray_frame = ref.copy()
    h = gray_frame.shape[0]
    tray = gray_frame[int(0.84 * h) :, :]
    gray_vals = cv2.cvtColor(tray, cv2.COLOR_BGR2GRAY)
    darkened = (gray_vals * 0.65).astype(np.uint8)
    gray_frame[int(0.84 * h) :, :] = cv2.cvtColor(darkened, cv2.COLOR_GRAY2BGR)

    gray_res = detector.detect_detailed(gray_frame)
    assert [m.card for m in gray_res] == ["Giant", "Knight", "Mini P.E.K.K.A.", "Fireball"]
    assert all(m.grayed_out is True for m in gray_res)


@pytest.mark.parametrize("expected_elixir", [0, 2, 5, 7, 10])
def test_elixir_detector_levels_and_bounds(expected_elixir: int) -> None:
    ref = cv2.imread(str(ROOT / "assets/screenshots/reference.png"))
    assert ref is not None
    detector = ElixirDetector()
    synth = _make_synthetic_elixir_bar(ref, expected_elixir)
    detected = detector.detect(synth)
    assert 0 <= detected <= 10
    assert abs(detected - expected_elixir) <= 1


def test_missing_templates_and_strict_threshold_rejection(tmp_path: Path) -> None:
    detector = CardDetector(cards_dir=tmp_path)
    ref = cv2.imread(str(ROOT / "assets/screenshots/reference.png"))
    assert detector.detect(ref) == ["Unknown", "Unknown", "Unknown", "Unknown"]

    strict = CardDetector(threshold=0.999)
    assert strict.detect(ref) == ["Unknown", "Unknown", "Unknown", "Unknown"]


def test_snapshot_freshness_rejects_stale() -> None:
    engine = VisionEngine(max_snapshot_age_ms=500.0)
    ref = cv2.imread(str(ROOT / "assets/screenshots/reference.png"))
    snap = engine.get_game_state(ref, captured_monotonic=100.0)
    assert engine.is_snapshot_fresh(snap, now_monotonic=100.2) is True
    assert engine.is_snapshot_fresh(snap, now_monotonic=101.0) is False


def test_screen_capture_manager_caching_and_adb_errors() -> None:
    dummy_png = cv2.imencode(".png", np.zeros((100, 100, 3), dtype=np.uint8))[1].tobytes()
    proc_ok = MagicMock(returncode=0, stdout=dummy_png, stderr=b"")

    with (
        patch("vision.screen_capture.shutil.which", return_value="adb"),
        patch("vision.screen_capture.subprocess.run", return_value=proc_ok) as run_mock,
    ):
        mgr = ScreenCaptureManager(backend="adb", cache_ttl_ms=5000.0)
        s1 = mgr.capture()
        s2 = mgr.capture()
        assert s1.frame_id == s2.frame_id
        assert run_mock.call_count == 1  # Cached within TTL

    with patch("vision.screen_capture.shutil.which", return_value=None):
        mgr = ScreenCaptureManager(backend="adb")
        with pytest.raises(RuntimeError, match="ADB executable"):
            mgr.capture(force_refresh=True)

    # Test ADB non-zero returncode, invalid PNG bytes, MSS backend, latest/clear
    proc_err = MagicMock(returncode=1, stdout=b"", stderr=b"unauthorized")
    with (
        patch("vision.screen_capture.shutil.which", return_value="adb"),
        patch("vision.screen_capture.subprocess.run", return_value=proc_err),
    ):
        with pytest.raises(RuntimeError, match="unauthorized"):
            ScreenCaptureManager(backend="adb").capture(force_refresh=True)

    proc_bad_img = MagicMock(returncode=0, stdout=b"not-a-png", stderr=b"")
    with (
        patch("vision.screen_capture.shutil.which", return_value="adb"),
        patch("vision.screen_capture.subprocess.run", return_value=proc_bad_img),
    ):
        with pytest.raises(RuntimeError, match="decode"):
            ScreenCaptureManager(backend="adb").capture(force_refresh=True)

    fake_bgra = np.zeros((100, 100, 4), dtype=np.uint8)
    fake_sct = MagicMock()
    fake_sct.monitors = [None, {"top": 0, "left": 0, "width": 100, "height": 100}]
    fake_sct.grab.return_value = fake_bgra
    fake_sct.__enter__ = MagicMock(return_value=fake_sct)
    fake_sct.__exit__ = MagicMock(return_value=False)
    with patch("mss.mss", return_value=fake_sct):
        mgr_mss = ScreenCaptureManager(backend="mss")
        assert mgr_mss.latest() is None
        snap = mgr_mss.capture()
        assert snap.source == "live_mss"
        assert mgr_mss.latest() is snap
        mgr_mss.clear()
        assert mgr_mss.latest() is None


def test_card_detector_margin_ambiguity_and_blank_crop() -> None:
    detector = CardDetector(threshold=0.5, min_margin=0.99)
    ref = cv2.imread(str(ROOT / "assets/screenshots/reference.png"))
    res = detector.detect_detailed(ref)
    assert all(m.card == "Unknown" and "Ambiguous margin" in (m.rejected_reason or "") for m in res)

    blank = np.zeros_like(ref)
    res_blank = detector.detect_detailed(blank)
    assert all(m.card == "Unknown" for m in res_blank)
