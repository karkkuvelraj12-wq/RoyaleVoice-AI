# Changelog

## v2.0.0 — Comprehensive Upgrade (2026-12-05)

### Added
- `shared/catalog.json` and `shared/catalog.py` as single source of truth for all 9 cards, costs, aliases, and 8 arena locations.
- `voice/audio_utils.py`, `voice/engine.py`, `voice/feedback.py`: automatic microphone compatibility discovery, EMA adaptive noise tracking, reliable onset/hangover speech segmentation, warm in-memory Faster-Whisper caching (`base.en` / `small.en`), confidence gating, duplicate cooldowns, and offline TTS with microphone mute guard.
- `vision/screen_classifier.py`: battle vs deck/menu/match-result/invalid screen classification.
- `scripts/benchmark.py`: reproducible latency, memory, and independent evaluation benchmark suite.
- Hardened WebSocket bridge (`bridge.py`) with Origin allowlist, schema validation, rate limiting, emergency stop, and separate M1/M2/M3 telemetry.
- Accessible M4 dashboard (`index.html`, `styles.css`, `app.js`, `server.cjs`) with health chips, transcript/confidence display, card recognition confidence badges, mic/model settings, text-size/high-contrast/reduced-motion controls, and security headers.
- Comprehensive `pytest` (87 tests, 90% coverage) + `node --test` (7 tests) + `ruff` + `mypy` + GitHub Actions CI + `Dockerfile`.

### Fixed
- Fixed `ElixirDetector` undercounting full 10/10 elixir bars as `6/10` by handling bright specular pink/white highlights across all 10 segments.
- Fixed `CardDetector` crop-offset brittleness by matching `54x64` template inner cores against `66x76` search windows (`±6 px` tolerance) and supporting grayed-out cards.
- Fixed hardcoded `DEVICE = 9` microphone crashes and removed stale root-level duplicate scripts and backup clutter.
- Fixed offline CSS font import and CSP compliance in `styles.css` / `server.cjs`.
