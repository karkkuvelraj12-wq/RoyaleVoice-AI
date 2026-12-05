# Changelog

## v2.1.0 — Architecture, Security, Testing & Accessibility Hardening (2026-12-05)

### Refactored & Cleaned
- Split `bridge.py` (`555` lines, Radon MI C) into focused `integration/security.py`, `integration/protocol.py`, `integration/service.py`, and slim CLI `bridge.py` (`37` lines, Radon MI A).
- Extracted `controller/backends.py` from `controller/action_engine.py` and refactored parser/vision/voice hotspots so zero D/E/F complexity functions remain and all modules achieve Radon Maintainability Index **A**.
- Split monolithic `app.js` (`866` lines) into `frontend/catalog.js`, `frontend/parser.js`, `frontend/a11y.js`, `frontend/render.js`, `frontend/bridge-client.js`, and coordinator `app.js`.
- Removed obsolete legacy scripts (`voice/recognizer.py`, `voice/whisper_recognizer.py`, `voice/audio_test.py`, `vision/crop_collection.py`, `vision/add_templates.py`, `vision/live_test.py`).

### Added & Hardened
- Lazy-loaded `sounddevice` with `AudioInputBackend` dependency injection so headless Linux CI and simulator runs never fail on missing PulseAudio/PortAudio.
- Added versioned WebSocket protocol (`PROTOCOL_VERSION = "2.0"`), `ReplayNonceGuard` (`request_id` replay protection), and hardened HTTP CSP (`object-src 'none'`, `base-uri 'self'`, `frame-ancestors 'none'`).
- Added modal `<dialog>` Tab focus trapping & focus restoration in `frontend/a11y.js`.
- Added Hypothesis property-based tests, `jsdom` + `axe-core` WCAG 2.2 AA tests, ESLint, Radon complexity gate, and Bandit static analysis (`93%` combined Python line+branch coverage across 101+1 tests, 10/10 Node.js tests).

## v2.0.0 — Comprehensive Upgrade (2026-12-05)
- Unified `shared/catalog.json`, upgraded M1–M4 modules, fixed 10/10 elixir highlight detection, added screen classifier, Docker/Cloud Run simulator setup, and initial CI pipeline.
