# Automated Test Report

## Summary

- **Python Test Suite (`pytest`)**: **101 passed, 0 failed** (mocked, unit, integration, and Hypothesis property-based suite) + **1 passed** (`@pytest.mark.real_hardware` offline Faster-Whisper `base.en` test) = **102/102 passed**.
- **Line & Branch Coverage (`pytest --cov --cov-branch`)**: **93% combined line + branch coverage** (`95%` line coverage across `1,810` statements, `94` missed, `464` branches, `63` partial).
- **Frontend, Server & Accessibility Tests (`node --test`)**: **10/10 passed** (`tests/commands.test.cjs`, `tests/server.test.cjs`, `tests/frontend_a11y.test.cjs` with `jsdom` + `axe-core`).
- **Static Analysis & Security**:
  - `ruff check .` & `ruff format --check .`: **0 errors**
  - `mypy shared controller vision voice integration bridge.py main.py`: **0 errors**
  - `radon cc -n D`: **0 high-complexity (D/E/F) blocks**; all modules **Radon Maintainability Index A**
  - `eslint .`: **0 errors**
  - `bandit -ll`: **0 Medium/High findings**
  - `pip-audit` & `npm audit`: **0 known vulnerabilities**

## Coverage Breakdown by Module (Line + Branch)

| Module | Stmts | Miss | Branch | BrPart | Combined Cover |
|---|---:|---:|---:|---:|---:|
| `bridge.py` | 37 | 0 | 2 | 0 | 100% |
| `controller/__init__.py` | 3 | 0 | 0 | 0 | 100% |
| `controller/action_engine.py` | 150 | 7 | 48 | 7 | 93% |
| `controller/arena_mapping.py` | 36 | 2 | 10 | 2 | 91% |
| `controller/backends.py` | 43 | 0 | 8 | 0 | 100% |
| `integration/__init__.py` | 4 | 0 | 0 | 0 | 100% |
| `integration/protocol.py` | 82 | 3 | 48 | 3 | 95% |
| `integration/security.py` | 58 | 2 | 16 | 2 | 95% |
| `integration/service.py` | 227 | 8 | 56 | 8 | 94% |
| `main.py` | 20 | 0 | 0 | 0 | 100% |
| `shared/__init__.py` | 2 | 0 | 0 | 0 | 100% |
| `shared/catalog.py` | 56 | 1 | 16 | 1 | 97% |
| `vision/__init__.py` | 6 | 0 | 0 | 0 | 100% |
| `vision/card_detector.py` | 108 | 5 | 20 | 4 | 93% |
| `vision/elixir_detector.py` | 58 | 2 | 10 | 2 | 94% |
| `vision/screen_capture.py` | 91 | 13 | 18 | 1 | 85% |
| `vision/screen_classifier.py` | 69 | 2 | 16 | 1 | 96% |
| `vision/vision_engine.py` | 59 | 2 | 10 | 2 | 94% |
| `voice/__init__.py` | 5 | 0 | 0 | 0 | 100% |
| `voice/audio_utils.py` | 167 | 6 | 42 | 7 | 94% |
| `voice/command_parser.py` | 160 | 8 | 64 | 9 | 92% |
| `voice/engine.py` | 204 | 18 | 46 | 6 | 90% |
| `voice/feedback.py` | 111 | 14 | 24 | 6 | 85% |
| `voice/handsfree.py` | 54 | 1 | 10 | 2 | 95% |
| **Total** | **1810** | **94** | **464** | **63** | **93%** |

## Mocked vs Real Hardware Separation

- **Mocked / Dependency-Injected Tests (`-m "not real_hardware"`)**: Use `FakeAudioBackend`, `FakeWhisperModel`, mocked `adb`/`mss` captures, and `Hypothesis` property generation so CI runs deterministically on headless Linux without PortAudio/PulseAudio hardware.
- **Real Asset & Local Model Tests**: `tests/test_vision.py` executes real OpenCV perception on `assets/screenshots/reference.png` and `collection.png`; `tests/test_voice_engine.py::test_real_offline_whisper_model_transcribes_silence_cleanly` (`@pytest.mark.real_hardware`) runs real `faster_whisper.WhisperModel('base.en', local_files_only=True)`.
