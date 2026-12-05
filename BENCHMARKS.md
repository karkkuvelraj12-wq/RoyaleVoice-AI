# Performance Benchmarks

All measurements were collected locally on Windows 11 (Python 3.11.9) using `python scripts/benchmark.py`.

## Before vs After Refactoring & Optimization

| Metric | Original Baseline | Pre-Refactor Upgrade | Final Refactored | Notes |
|---|---:|---:|---:|---|
| Voice session model load | 2077.92 ms per listen toggle | 0.0128 ms warm reuse | **0.012 ms** warm reuse (cold once: 3436.72 ms) | Persistent cached `WhisperModel` |
| Offline Whisper 2s inference (`base.en`, `int8`) | 766.89 ms | 1477.58 ms | **1224.52 ms** | Confidence & no-speech gating |
| M2 image decode vs CV inference | 11.66 ms combined | Decode 94.26 ms / Infer 42.38 ms | **Decode 98.14 ms / Infer 38.62 ms** (p95: 41.53 ms) | ScreenClassifier + ±6 px match + 10-seg elixir |
| Elixir detection on `reference.png` (10/10 bar) | **6/10 (incorrect)** | 10/10 (correct) | **10/10 (correct)** | Specular highlight-aware 10-seg mask |
| M3 controller validation (2 commands) | 0.1697 ms | 0.5931 ms | **0.3687 ms avg** (p95: 0.6043 ms) | Typed state, bounds, stale & dup guards |
| Peak Python traced memory | 20.03 MB (single pass) | 95.73 MB | **95.73 MB** | Bounded audio & frame ring buffers |

## Independent Vision Evaluation (`scripts/benchmark.py`)

Template similarity is never reported as accuracy. Evaluation across 6 labeled cases (`reference.png`, shifted, desaturated/grayed-out hand, brightened, `collection.png` deck screen, and blank/corrupted frame):

| Case | Expected Valid Battle | Expected Screen | Result | Elixir | Hand |
|---|---|---|---|---:|---|
| `battle_reference` | `true` | `battle` | **PASS** | 10 | Giant, Knight, Mini P.E.K.K.A., Fireball |
| `battle_shifted_4px` | `true` | `battle` | **PASS** | 10 | Giant, Knight, Mini P.E.K.K.A., Fireball |
| `battle_grayed_hand` | `true` | `battle` | **PASS** | 10 | Giant, Knight, Mini P.E.K.K.A., Fireball |
| `battle_brightened` | `true` | `battle` | **PASS** | 10 | Giant, Knight, Mini P.E.K.K.A., Fireball |
| `collection_deck` | `false` | `deck` | **PASS** | 0 | Rejected cleanly |
| `blank_corrupted` | `false` | `invalid` | **PASS** | 0 | Rejected cleanly |

**Independent Evaluation Score**: **6 / 6 cases passed**.
