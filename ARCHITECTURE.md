# Architecture Overview

## End-to-End Pipeline

```text
[Microphone 16kHz] -> voice/audio_utils.py (Compatibility Check, EMA Noise, Segmenter)
                   -> voice/engine.py (Cached Faster-Whisper base.en / small.en, Confidence Gate)
                   -> voice/command_parser.py (Normalize, Aliases, Conflict Check, Dedup)
                   -> bridge.py (WebSocket Server ws://127.0.0.1:8765)
                   -> M4 Dashboard (index.html / app.js)

[Screen / Reference] -> vision/screen_capture.py (Single-flight ADB/MSS + Frame Buffer)
                     -> vision/screen_classifier.py (Battle vs Deck / Menu / Match Result)
                     -> vision/card_detector.py (Offset-tolerant CLAHE Multi-Template + Gray Check)
                     -> vision/elixir_detector.py (10-Segment Magenta + Highlight Detector)
                     -> vision/vision_engine.py (Timestamped Validated Game State Snapshot)

[Validated Commands + Fresh Snapshot]
                     -> controller/action_engine.py (Strict State, Stale, Dup, Cost, E-Stop Checks)
                     -> controller/arena_mapping.py (ArenaBounds Normalized Coordinate Transform)
                     -> Simulator (default) OR AuthorizedADBBackend (explicitly gated)
                     -> voice/feedback.py (Offline TTS + Mic Mute Guard) + M4 UI Updates
```

## Module Responsibilities

### Shared Core (`shared/`)
- `shared/catalog.json` & `shared/catalog.py`: Single source of truth for the 9 canonical cards, elixir costs, recognition aliases, UI colors/glyphs, and 8 canonical arena deployment locations with normalized and SVG coordinates.

### M1: Offline Voice Recognition (`voice/`)
- `voice/audio_utils.py`: `list_compatible_microphones()` tests 16 kHz mono float32 support via `sounddevice.check_input_settings`; `AdaptiveNoiseTracker` learns background RMS floor and tracks drift via EMA; `SpeechSegmenter` enforces 2-block onset confirmation, hangover silence frames, and pre-roll while preserving natural audio frequencies.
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
- `controller/action_engine.py`: `ActionEngine` enforces non-battle rejection, snapshot age limits, duplicate command blocking, card/elixir/location checks, emergency stop (`trigger_emergency_stop` / `clear_emergency_stop`), and strict isolation between `Simulator` and `AuthorizedADBBackend`.

### M4: Integration Bridge & Dashboard (`bridge.py`, `server.cjs`, `index.html`, `styles.css`, `app.js`)
- `bridge.py`: Localhost WebSocket server coordinating M1, M2, M3, and M4 with Origin validation, schema checking, rate limiting, and real latency telemetry.
- `server.cjs`: Static HTTP server with strict security headers, `/healthz`, and `/shared/catalog.json` serving.
