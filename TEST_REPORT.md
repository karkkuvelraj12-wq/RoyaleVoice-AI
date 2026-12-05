# Automated Test Report

## Summary

- **Python Test Suite (`pytest`)**: **86 passed, 0 failed** (mocked/unit/integration suite) + **1 passed** (`@pytest.mark.real_hardware` offline Faster-Whisper `base.en` test) = **87/87 passed**.
- **Core Code Coverage (`pytest-cov`)**: **90% overall** across `shared/`, `controller/`, `vision/`, `voice/`, `bridge.py`, and `main.py` (1,621 statements, 160 missed).
- **Frontend & Server Tests (`node --test`)**: **7/7 passed** (`tests/commands.test.cjs` + `tests/server.test.cjs`).
- **Static Analysis & Linting**: `ruff check .` passed (`0` errors); `mypy shared controller vision voice bridge.py main.py` passed (`0` issues in 27 files); `npm run check` passed.

## Coverage Breakdown by Module

| Module | Statements | Missed | Coverage |
|---|---:|---:|---:|
| `controller/__init__.py` | 3 | 0 | 100% |
| `controller/action_engine.py` | 179 | 13 | 93% |
| `controller/arena_mapping.py` | 36 | 2 | 94% |
| `main.py` | 20 | 0 | 100% |
| `shared/__init__.py` | 2 | 0 | 100% |
| `shared/catalog.py` | 56 | 3 | 95% |
| `vision/__init__.py` | 6 | 0 | 100% |
| `vision/card_detector.py` | 114 | 8 | 93% |
| `vision/elixir_detector.py` | 58 | 2 | 97% |
| `vision/screen_capture.py` | 91 | 17 | 81% |
| `vision/screen_classifier.py` | 67 | 3 | 96% |
| `vision/vision_engine.py` | 59 | 11 | 81% |
| `voice/__init__.py` | 5 | 0 | 100% |
| `voice/audio_utils.py` | 147 | 7 | 95% |
| `voice/command_parser.py` | 146 | 7 | 95% |
| `voice/engine.py` | 204 | 30 | 85% |
| `voice/feedback.py` | 111 | 16 | 86% |
| `bridge.py` | 317 | 41 | 87% |
| **Total** | **1621** | **160** | **90%** |

## Mocked vs Real Hardware Separation

- **Mocked / Fixture-Based Tests (`-m "not real_hardware"`)**: Mock `sounddevice`, `WhisperModel` (for deterministic confidence/error injection), `adb` subprocess calls, and `mss` screen capture so CI runs fast and reproducibly without physical microphones or phones.
- **Real Asset & Local Model Tests**: `tests/test_vision.py` runs real OpenCV detection against `assets/screenshots/reference.png` and `assets/screenshots/collection.png`; `tests/test_voice_engine.py::test_real_offline_whisper_model_transcribes_silence_cleanly` (`@pytest.mark.real_hardware`) runs real `faster_whisper.WhisperModel('base.en', local_files_only=True)`.
