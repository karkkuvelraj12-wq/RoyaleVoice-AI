"""Reproducible benchmark and independent vision evaluation script for RoyaleVoice AI."""

from __future__ import annotations

import json
import sys
import time
import tracemalloc
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from controller import ActionEngine  # noqa: E402
from vision import VisionEngine  # noqa: E402
from voice.engine import DEFAULT_MODEL_DIR, OfflineVoiceEngine, VoiceConfig  # noqa: E402


def benchmark_vision(engine: VisionEngine) -> dict:
    """Measure M2 capture/decode latency separately from inference latency and independent eval."""
    ref_path = ROOT / "assets/screenshots/reference.png"
    col_path = ROOT / "assets/screenshots/collection.png"

    cap_times = []
    inf_times = []
    for _ in range(10):
        t0 = time.perf_counter()
        frame = cv2.imread(str(ref_path))
        cap_times.append((time.perf_counter() - t0) * 1000)

        t1 = time.perf_counter()
        engine.get_game_state(frame, capture_latency_ms=cap_times[-1], source="reference")
        inf_times.append((time.perf_counter() - t1) * 1000)

    # Independent labeled evaluation set (beyond exact reference template crop)
    ref = cv2.imread(str(ref_path))
    col = cv2.imread(str(col_path))
    assert ref is not None and col is not None

    shifted = np.roll(ref, shift=(4, -4), axis=(0, 1))

    gray_tray = ref.copy()
    h, w = gray_tray.shape[:2]
    # Gray out only the 4 card slots (blue HUD & elixir bar remain colored in Clash Royale)
    cards_box = gray_tray[int(0.855 * h) : int(0.958 * h), int(0.215 * w) : int(0.97 * w)]
    g = (cv2.cvtColor(cards_box, cv2.COLOR_BGR2GRAY) * 0.65).astype(np.uint8)
    gray_tray[int(0.855 * h) : int(0.958 * h), int(0.215 * w) : int(0.97 * w)] = cv2.cvtColor(
        g, cv2.COLOR_GRAY2BGR
    )

    bright_shifted = np.clip(ref.astype(np.int16) + 25, 0, 255).astype(np.uint8)
    blank = np.full((800, 450, 3), 120, dtype=np.uint8)

    cases = [
        ("battle_reference", ref, True, "battle", ["Giant", "Knight", "Mini P.E.K.K.A.", "Fireball"], 10),
        (
            "battle_shifted_4px",
            shifted,
            True,
            "battle",
            ["Giant", "Knight", "Mini P.E.K.K.A.", "Fireball"],
            10,
        ),
        (
            "battle_grayed_hand",
            gray_tray,
            True,
            "battle",
            ["Giant", "Knight", "Mini P.E.K.K.A.", "Fireball"],
            10,
        ),
        (
            "battle_brightened",
            bright_shifted,
            True,
            "battle",
            ["Giant", "Knight", "Mini P.E.K.K.A.", "Fireball"],
            10,
        ),
        ("collection_deck", col, False, "deck", None, None),
        ("blank_corrupted", blank, False, "invalid", None, None),
    ]

    eval_results = []
    passed_cases = 0
    for name, img, exp_valid, exp_screen, exp_hand, exp_elixir in cases:
        st = engine.get_game_state(img)
        ok = st["valid"] == exp_valid and st["screen_type"] == exp_screen
        if exp_hand is not None:
            ok = ok and st["hand"] == exp_hand
        if exp_elixir is not None:
            ok = ok and st["elixir"] == exp_elixir
        if ok:
            passed_cases += 1
        eval_results.append(
            {
                "case": name,
                "passed": ok,
                "screen_type": st["screen_type"],
                "valid": st["valid"],
                "elixir": st["elixir"],
                "hand": st["hand"],
            }
        )

    return {
        "image_decode_avg_ms": round(sum(cap_times) / len(cap_times), 2),
        "inference_avg_ms": round(sum(inf_times) / len(inf_times), 2),
        "inference_p95_ms": round(float(np.percentile(inf_times, 95)), 2),
        "independent_eval_passed": passed_cases,
        "independent_eval_total": len(cases),
        "cases": eval_results,
    }


def benchmark_controller() -> dict:
    """Measure M3 controller validation and simulator execution latency."""
    engine = ActionEngine()
    state = {
        "elixir": 10,
        "hand": ["Valkyrie", "Fireball", "Knight", "Archers"],
        "valid": True,
        "screen_type": "battle",
        "timestamp_monotonic": time.monotonic(),
    }
    cmds = [
        {"card": "Valkyrie", "location": "middle", "action": "deploy"},
        {"card": "Fireball", "location": "right bridge", "action": "deploy"},
    ]
    times = []
    for i in range(100):
        state["timestamp_monotonic"] = time.monotonic()
        t0 = time.perf_counter()
        engine.execute(cmds, state, allow_duplicate=True, now_monotonic=state["timestamp_monotonic"])
        times.append((time.perf_counter() - t0) * 1000)
        if i % 20 == 0:
            engine.backend.reset()
    return {
        "controller_avg_ms": round(sum(times) / len(times), 4),
        "controller_p95_ms": round(float(np.percentile(times, 95)), 4),
    }


def benchmark_voice() -> dict:
    """Measure cold load vs warm cached session start and 2s silence inference."""
    if not (DEFAULT_MODEL_DIR / "models--Systran--faster-whisper-base.en").exists():
        return {"skipped": "Local base.en weights not downloaded"}

    engine = OfflineVoiceEngine(config=VoiceConfig(model_name="base.en", tts_enabled=False))
    t0 = time.perf_counter()
    engine.ensure_model_loaded("base.en")
    cold_load_ms = round((time.perf_counter() - t0) * 1000, 2)

    t1 = time.perf_counter()
    engine.ensure_model_loaded("base.en")
    warm_reuse_ms = round((time.perf_counter() - t1) * 1000, 4)

    silence = np.zeros(16000 * 2, dtype=np.float32)
    res = engine.transcribe_audio(silence)
    engine.close()

    return {
        "cold_model_load_ms": cold_load_ms,
        "warm_model_reuse_ms": warm_reuse_ms,
        "whisper_2s_infer_ms": res.latency_ms,
    }


def main() -> None:
    tracemalloc.start()
    vision_engine = VisionEngine()
    report = {
        "voice": benchmark_voice(),
        "vision": benchmark_vision(vision_engine),
        "controller": benchmark_controller(),
    }
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    report["python_traced_peak_mb"] = round(peak / (1024 * 1024), 2)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
