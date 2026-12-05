# Architecture Overview

## End-to-End Pipeline

```text
[Microphone 16kHz] -> voice/audio_utils.py (Lazy Sounddevice + DI, EMA Noise, Segmenter)
                   -> voice/engine.py (Cached Faster-Whisper base.en / small.en, Confidence Gate)
                   -> voice/command_parser.py (Normalize, Aliases, Conflict Check, Dedup)
                   -> integration/service.py (RoyaleVoiceBridge over ws://127.0.0.1:8765)
                   -> frontend/*.js + app.js (Modular Accessible M4 Control Room)

[Screen / Reference] -> vision/screen_capture.py (Single-flight ADB/MSS + Frame Buffer)
                     -> vision/screen_classifier.py (Battle vs Deck / Menu / Match Result)
                     -> vision/card_detector.py (Offset-tolerant CLAHE Multi-Template + Gray Check)
                     -> vision/elixir_detector.py (10-Segment Magenta + Highlight Detector)
                     -> vision/vision_engine.py (Timestamped Validated Game State Snapshot)

[Validated Commands + Fresh Snapshot]
                     -> controller/action_engine.py (Strict State, Stale, Dup, Cost, E-Stop Checks)
                     -> controller/arena_mapping.py (ArenaBounds Normalized Coordinate Transform)
                     -> controller/backends.py (Simulator OR explicitly gated AuthorizedADBBackend)
                     -> voice/feedback.py (Offline TTS + Mic Mute Guard) + M4 UI Updates
```

## Module Responsibilities

### Shared Core (`shared/`)
- `shared/catalog.json` & `shared/catalog.py`: Single source of truth for the 9 canonical cards, elixir costs, recognition aliases, UI colors/glyphs, and 8 canonical arena deployment locations with normalized and SVG coordinates.

### M1: Offline Voice Recognition (`voice/`)
- `voice/audio_utils.py`: Lazy-loads `sounddevice` only when hardware access is requested, exposes `AudioInputBackend` dependency injection for headless testing, checks 16 kHz mono float32 support via `check_device_compatibility()`, tracks background RMS drift with `AdaptiveNoiseTracker`, and segments utterances cleanly with `SpeechSegmenter`.
- `voice/command_parser.py`: `parse_commands_detailed()` handles natural-language and short commands, ordered multi-command clauses, negative/uncertainty rejection, conflicting location rejection, and `CommandDeduplicator` cooldown filtering.
- `voice/engine.py`: `OfflineVoiceEngine` caches loaded `WhisperModel` instances (`base.en` / `small.en`, `local_files_only=True`) across listening sessions and computes confidence from `avg_logprob` and `no_speech_prob`.
- `voice/feedback.py`: `SpeechFeedbackEngine` queues offline `pyttsx3` confirmations/alerts in a background thread and asserts `is_mic_muted()` during playback plus a `0.45 s` post-speech guard window.

### M2: Computer Vision (`vision/`)
- `vision/screen_classifier.py`: Fast `180x320` multi-cue classifier separating `battle` screens from `deck`, `match_result`, `menu`, and `invalid` frames.
- `vision/card_detector.py`: Caches preprocessed `54x64` template inner cores at startup and slides them against `66x76` CLAHE-normalized slot crops for `±6 px` crop-offset tolerance, reporting confidence, margin, and `grayed_out` saturation state.
- `vision/elixir_detector.py`: Evaluates 10 discrete segments across the center band of the elixir bar using magenta HSV + specular highlight masks, counting contiguous filled segments clamped to `0..10`.
- `vision/screen_capture.py`: `ScreenCaptureManager` serializes `adb exec-out screencap -p` and `mss` captures behind a `threading.Lock` with a configurable TTL frame buffer (`FrameSnapshot`).
- `vision/vision_engine.py`: Produces timestamped snapshots (`snapshot_id`, `timestamp`, `timestamp_monotonic`, `capture_latency_ms`, `inference_latency_ms`) and validates freshness via `is_snapshot_fresh()`.

### M3: Controller (`controller/`)
- `controller/arena_mapping.py`: `ArenaBounds` + `coordinates()` maps canonical locations to calibrated pixel coordinates.
- `controller/backends.py`: Isolates `Simulator` (default) from `AuthorizedADBBackend` (strictly gated by `authorized=True` and `ROYALE_ALLOW_ADB_EXECUTION=1`).
- `controller/action_engine.py`: `ActionEngine` enforces non-battle rejection, snapshot age limits, duplicate command blocking, card/elixir/location checks, and emergency stop (`trigger_emergency_stop` / `clear_emergency_stop`).

### M4: Integration & Modular Dashboard (`integration/`, `bridge.py`, `frontend/`, `server.cjs`)
- `integration/security.py`: Origin allowlist validation, log control-char sanitization, sliding-window rate limiting, and `ReplayNonceGuard` (`request_id` replay protection).
- `integration/protocol.py`: Versioned WebSocket protocol (`PROTOCOL_VERSION = "2.0"`) with strict per-message-type validators.
- `integration/service.py` & `bridge.py`: `RoyaleVoiceBridge` coordinates M1, M2, M3, and M4 clients with clean handler dispatch and session cleanup.
- `frontend/catalog.js`, `frontend/parser.js`, `frontend/a11y.js`, `frontend/render.js`, `frontend/bridge-client.js`, `app.js`: Modular browser UI with dialog focus trapping, live ARIA alerts, SVG rendering, and strict inbound WebSocket event validation.
- `server.cjs`: Static HTTP server with strict CSP, security headers, `/healthz`, and `/shared/catalog.json`.
