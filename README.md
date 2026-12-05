# RoyaleVoice AI

### Speak. Validate. Deploy.

An offline-first AI-powered gaming accessibility controller that converts natural voice commands into validated gameplay actions in a local arena simulator (or an explicitly authorized test device).

---

## Problem Statement

Fast-paced touchscreen games like Clash Royale require rapid, precise multi-point taps and drags under time pressure, creating barriers for players with limited motor mobility, tremor, or temporary upper-limb impairment. Simple voice-to-tap macros fail when cards are unavailable, elixir is insufficient, or speech recognition mishears a command.

## Proposed Solution

RoyaleVoice AI implements a player-directed, fail-closed accessibility pipeline:

`Voice Input → Offline Speech Recognition (M1) → NLP & Conflict Rejection → Computer Vision State Perception (M2) → Card, Elixir & Freshness Validation (M3) → Arena Mapping → Local Simulator / Explicitly Authorized Test Execution → Accessible Visual & Spoken Feedback (M4)`

**The controller never makes independent strategic decisions.** Every action is initiated by the player, validated against current game state, and executed in strict spoken order.

## Unique Features

- **100% Offline Inference**: Faster-Whisper (`base.en` / `small.en`, `local_files_only=True`) and local offline TTS (`pyttsx3`) run without internet access after initial setup.
- **Warm Model Retention**: `OfflineVoiceEngine` keeps `WhisperModel` cached in memory across listening sessions (`0.01 ms` reuse vs `~2.0–2.7 s` cold reload).
- **Acoustic Echo Guard**: Spoken confirmation and error feedback automatically mute microphone capture during speech plus a configurable guard window (`0.45 s`).
- **Context-Aware Vision Validation**: M2 classifies battle vs deck/menu/match-result screens (`ScreenClassifier`), detects colored and grayed-out cards with `±6 px` offset-tolerant CLAHE matching, measures all 10 elixir segments accurately, and attaches monotonic freshness timestamps.
- **Fail-Closed Safety & Emergency Stop**: Rejects negative instructions, conflicting locations, low-confidence speech, stale snapshots, duplicate triggers, and non-battle screens, with a one-click / voice-activated Emergency Stop.
- **WCAG 2.2 AA Accessible Dashboard**: Keyboard-navigable control room with skip links, live ARIA announcements, text scaling (`16px`/`18px`/`20px`), high-contrast mode, reduced-motion support, and text command alternatives.

## System Architecture

```text
+-------------------------------------------------------------------------+
|                        M4 Dashboard (index.html / app.js)               |
|  - Real-time transcript & confidence   - Module health & separate ms    |
|  - Current hand, elixir & card conf.   - Emergency stop & a11y settings |
+-----------------------------------+-------------------------------------+
                                    | Localhost WebSocket (ws://127.0.0.1:8765)
                                    | Origin check + Schema validation + Rate limit
+-----------------------------------v-------------------------------------+
|                     Integration Bridge (bridge.py)                      |
+-------------------+-------------------------------+---------------------+
| M1 Voice (voice/) |        M2 Vision (vision/)    | M3 Controller       |
| - Faster-Whisper  | - ScreenClassifier            | - ActionEngine      |
| - Mic check & EMA | - Multi-template CardDetector | - ArenaBounds map   |
| - NLP parser      | - 10-seg ElixirDetector       | - Stale/Dup guards  |
| - Offline TTS     | - Single-flight ADB/MSS       | - Simulator / Auth  |
+-------------------+-------------------------------+---------------------+
                                    |
                    +---------------+---------------+
                    | Shared Catalog (shared/)      |
                    | Canonical cards, costs, locs  |
                    +-------------------------------+
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for detailed module contracts and data flows.

## Technology Stack

| Layer | Technologies |
|---|---|
| M1 Voice | Python 3.11, `faster-whisper`, `sounddevice`, `numpy`, `rapidfuzz`, `pyttsx3` |
| M2 Vision | Python 3.11, `opencv-python`, `numpy`, `mss`, read-only `adb screencap` |
| M3 Controller | Python 3.11, `dataclasses`, `threading.RLock`, calibrated `shared/catalog.json` |
| M4 Dashboard | Node.js 22 (`server.cjs`), semantic HTML5, CSS3, vanilla JavaScript, `websockets` |
| QA & Tooling | `pytest`, `pytest-cov`, `node:test`, `ruff`, `mypy`, `pip-audit`, GitHub Actions, Docker |

## Module Explanations

- **M1 (`voice/`)**: `audio_utils.py` lazy-loads `sounddevice`, supports `AudioInputBackend` DI, checks 16 kHz mono mic compatibility, tracks ambient RMS via EMA, and segments utterances cleanly; `command_parser.py` enforces unambiguous card + location parsing; `engine.py` caches Faster-Whisper weights and gates on segment confidence; `feedback.py` provides offline TTS with microphone mute gating.
- **M2 (`vision/`)**: `screen_classifier.py` blocks deck/menu/match-result/blank frames; `card_detector.py` runs offset-tolerant CLAHE multi-template matching with confidence & margin checks and grayed-out detection; `elixir_detector.py` evaluates all 10 elixir bar segments; `screen_capture.py` provides single-flight locked ADB/MSS capture with bounded frame caching.
- **M3 (`controller/`)**: `action_engine.py` validates state freshness, battle screen status, card availability, elixir costs, and duplicate cooldowns; `backends.py` isolates `Simulator` (default) from `AuthorizedADBBackend` (opt-in test environment only); `arena_mapping.py` maps 8 canonical locations using normalized calibrated `ArenaBounds`.
- **M4 (`integration/`, `bridge.py`, `frontend/`, `index.html`, `app.js`, `server.cjs`)**: `integration/` separates WebSocket security, versioned protocol validation (`PROTOCOL_VERSION = "2.0"`), and bridge orchestration; `frontend/` modularizes catalog, parsing, WCAG 2.2 AA dialog focus management, SVG rendering, and auto-reconnecting WebSocket client; `server.cjs` serves static assets with hardened CSP.

## Installation

### Prerequisites
- Python 3.11
- Node.js 22+
- A working microphone (optional for simulator-only text testing)

### Local Setup (Windows PowerShell / CMD)

```bash
git clone https://github.com/karkkuvelraj12-wq/RoyaleVoice-AI.git
cd RoyaleVoice-AI

python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

Download the offline Faster-Whisper model once (internet required only for this step):

```bash
python -c "from faster_whisper import WhisperModel; WhisperModel('base.en', device='cpu', compute_type='int8', download_root='models')"
```

Optional higher-accuracy model:

```bash
python -c "from faster_whisper import WhisperModel; WhisperModel('small.en', device='cpu', compute_type='int8', download_root='models')"
```

## Example Commands

**Natural-language commands:**
- `Drop Knight in the middle.`
- `Deploy Valkyrie at the left bridge.`
- `Cast Fireball on the right bridge.`
- `Place Archers in back left.`

**Short commands:**
- `Knight middle`
- `Fireball right bridge`
- `Mini Pekka back`

**Ordered multi-command sequences:**
- `Drop Valkyrie in the middle, then Fireball the right bridge.`
- `Knight left bridge, followed by Archers back left.`

**Safety rejections (fail-closed):**
- `Do not drop Knight in the middle` → Rejected (negative instruction)
- `Knight left or right` → Rejected (ambiguous location)
- `Valkyrie Knight middle` → Rejected (multiple cards in one clause)

## Running the Demo

1. **Terminal 1 — Start the M4 Dashboard:**
   ```bash
   npm start
   ```
2. **Terminal 2 — Start the M1–M3 Integration Bridge:**
   ```bash
   .venv\Scripts\activate
   python bridge.py
   ```
   - Add `--live --capture-backend mss` (or `adb`) for read-only live screen perception.
3. Open `http://127.0.0.1:5173`, open **Settings & Bridge**, and click **Connect bridge** (`ws://127.0.0.1:8765`).
4. Click **Try a demo**, type a command, or tap the microphone button to speak.

**CLI Simulator Smoke Test:**
```bash
python main.py --input example.json
```

## Testing

```bash
# Python unit, integration & property tests with line + branch coverage
.venv\Scripts\python.exe -m pytest --cov --cov-branch --cov-report=term-missing -m "not real_hardware"

# Real local Faster-Whisper model check (requires downloaded models/)
.venv\Scripts\python.exe -m pytest -m real_hardware -v

# Linting, formatting, type checking, complexity, security, and dependency audit
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m mypy shared controller vision voice integration bridge.py main.py
.venv\Scripts\python.exe -m radon cc -n D -s shared controller vision voice integration bridge.py main.py
.venv\Scripts\python.exe -m bandit -r shared controller vision voice integration bridge.py main.py -ll -q
.venv\Scripts\python.exe -m pip_audit

# Frontend ESLint, syntax, jsdom interaction, and axe-core accessibility tests
npm run lint
npm run check
npm test
```

See [TEST_REPORT.md](TEST_REPORT.md) for complete test results and coverage breakdown.

## Security Architecture

- Localhost-only default binding (`127.0.0.1:5173` and `127.0.0.1:8765`)
- WebSocket `Origin` allowlist check rejecting cross-site connections with HTTP `403`
- Strict JSON schema validation, `64 KiB` message size cap, and sliding-window rate limiting
- Strict command allowlists (`deploy` action, canonical cards & locations only)
- No shell execution (`shell=False`), sanitized logs, and CSP/nosniff/DENY headers
- Real device taps disabled unless `authorized=True` and `ROYALE_ALLOW_ADB_EXECUTION=1`

See [SECURITY.md](SECURITY.md) for the full threat model and audit summary.

## Accessibility Features

- Hands-free voice control with offline TTS spoken feedback and echo prevention
- Full keyboard navigation, skip link, and `:focus-visible` outlines on all controls
- Semantic landmarks, `aria-live` status/alert regions, and non-color-dependent status labels
- Configurable text size (`16px` / `18px` / `20px`), high-contrast toggle, and `prefers-reduced-motion` support

See [ACCESSIBILITY.md](ACCESSIBILITY.md) for WCAG 2.2 AA verification details.

## Measured Performance

Measured on Windows 11 (Python 3.11.9) via `python scripts/benchmark.py` (see [BENCHMARKS.md](BENCHMARKS.md)):

| Metric | Measured Result | Notes |
|---|---:|---|
| Cold Faster-Whisper `base.en` load | 3436.72 ms | Loaded once per bridge process |
| Warm model reuse (between sessions) | 0.012 ms | Cached in `OfflineVoiceEngine` |
| Offline Whisper 2s audio inference | 1224.52 ms | CPU `int8` (`base.en`) |
| M2 image decode (reference PNG) | 98.14 ms | Separated from CV inference |
| M2 CV inference avg / p95 | 38.62 ms / 41.53 ms | Classifier + 4 cards + 10-seg elixir |
| M3 controller validation avg / p95 | 0.3687 ms / 0.6043 ms | 2-command sequence in simulator |
| Peak traced Python memory | 95.73 MB | During full pipeline benchmark |

## Actual Limitations

- Currently supports 9 canonical deck cards (`Knight`, `Archers`, `Giant`, `Fireball`, `Valkyrie`, `Mini P.E.K.K.A.`, `Musketeer`, `Arrows`, `Minions`) and 8 player-side arena locations.
- Card templates in `assets/cards/` cover 8 of the 9 cards; `Valkyrie` uses simulator/parser support until a live battle crop is captured via `vision/save_templates.py`.
- Independent M2 accuracy evaluation currently relies on the calibrated battle screenshot (`reference.png`), shifted/brightened/grayed-out variants, and the real collection screenshot (`collection.png`); broader multi-match real screenshot validation requires capturing additional live matches.
- Live hardware ADB/microphone tests depend on local hardware availability and are separated from CI via the `real_hardware` pytest marker.

## Deployment

- **Local Hardware Mode**: Run `npm start` + `python bridge.py` locally on the player's machine so microphone and optional ADB/MSS access stay 100% local.
- **Cloud-Hosted Simulator Demo (Cloud Run compatible)**: Build `Dockerfile` to host the M4 Simulator Dashboard without claiming remote access to a user's local microphone or phone:
  ```bash
  docker build -t royalevoice-dashboard .
  docker run --rm -p 8080:8080 royalevoice-dashboard
  ```

## Future Improvements

- Expand template library across all Clash Royale cards and arenas via community-contributed labeled battle screenshots.
- Add adaptive per-deck elixir cost configuration from the dashboard UI.
- Support optional push-to-talk hotkey binding alongside continuous VAD listening.
