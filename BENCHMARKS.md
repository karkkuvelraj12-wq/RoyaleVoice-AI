# Performance Benchmarks

All measurements were collected locally on Windows 11 (Python 3.11.9) using `python scripts/benchmark.py` and baseline profiling scripts.

## Before vs After Optimization

| Metric | Baseline (Before) | Upgraded (After) | Improvement / Notes |
|---|---:|---:|---|
| Voice session startup (model load) | 2077.92 ms per listen toggle (subprocess respawn) | **0.0128 ms** warm reuse (cold load once: 2721.85 ms) | Eliminated ~2 s reload + 3 s blocking startup calibration |
| Offline Whisper 2s inference (`base.en`, `int8`) | 766.89 ms | 861.48–1477.58 ms (CPU load dependent) | Added confidence/no-speech gating without extra model passes |
| M2 image decode vs CV inference | Combined (`11.66 ms` single call) | Separate: decode `94.26 ms`, inference avg `42.38 ms` (p95 `46.81 ms`) | Added ScreenClassifier + ±6 px sliding match + 10-seg elixir + gray check |
| Elixir bar accuracy on `reference.png` (10/10 bar) | **Incorrect: `6/10`** | **Correct: `10/10`** | Fixed HSV specular highlight blindness |
| M3 controller validation (2 commands) | 0.1697 ms | 0.5931 ms avg (p95 `1.1244 ms`) | Added stale snapshot, screen, duplicate & bounds validation |
| Peak Python traced memory | 20.03 MB (single pass) | 95.73 MB (full multi-case eval + Whisper loaded) | Bounded frame buffer (`maxlen=4`) and audio queue (`maxsize=150`) |

## Independent Vision Evaluation (`scripts/benchmark.py`)

Note: Template matching similarity is never reported as accuracy. Below is pass/fail evaluation across 6 independently constructed/labeled test cases (`reference.png`, shifted, desaturated/grayed-out hand, brightened, `collection.png` deck screen, and blank/corrupted frame):

| Case | Expected Valid Battle | Expected Screen | Result | Elixir | Hand |
|---|---|---|---|---:|---|
| `battle_reference` | `true` | `battle` | **PASS** | 10 | Giant, Knight, Mini P.E.K.K.A., Fireball |
| `battle_shifted_4px` | `true` | `battle` | **PASS** | 10 | Giant, Knight, Mini P.E.K.K.A., Fireball |
| `battle_grayed_hand` | `true` | `battle` | **PASS** | 10 | Giant, Knight, Mini P.E.K.K.A., Fireball |
| `battle_brightened` | `true` | `battle` | **PASS** | 10 | Giant, Knight, Mini P.E.K.K.A., Fireball |
| `collection_deck` | `false` | `deck` | **PASS** | 0 | Rejected cleanly |
| `blank_corrupted` | `false` | `invalid` | **PASS** | 0 | Rejected cleanly |

**Independent Evaluation Score**: **6 / 6 cases passed**.
