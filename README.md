# RoyaleVoice AI

### Speak. Deploy. Conquer.

An offline AI-powered gaming accessibility controller that converts natural voice commands into validated gameplay actions.

## Problem Statement

Traditional touchscreen gaming can be difficult for people with limited motor mobility. RoyaleVoice AI aims to make gaming more accessible through natural voice interaction.

## Key Features

- Offline speech recognition using Faster Whisper.
- Natural language command parsing.
- Multiple commands in a single sentence.
- Computer vision-based card recognition.
- HSV-based elixir detection.
- Context-aware command validation.
- Automatic microphone activation and deactivation.
- Interactive simulator dashboard.
- Local WebSocket communication.

## System Architecture

| Module | Responsibility | Technology |
|---|---|---|
| M1 | Voice recognition | Faster Whisper, NLP, RapidFuzz |
| M2 | Computer vision | OpenCV, NumPy |
| M3 | Action validation and execution | Python |
| M4 | Dashboard and integration | HTML, CSS, JavaScript, WebSocket |

Voice Input → Command Parsing → Context Validation → Simulator Execution → Dashboard

## Installation

Requirements: Python 3.11, Node.js and a microphone.

Clone this repository and open its root folder.

Run the following commands in Windows CMD:

    python -m venv .venv
    .venv\Scripts\activate
    python -m pip install -r requirements.txt
    npm install

Download the speech recognition model once:

    python -c "from faster_whisper import WhisperModel; WhisperModel('base.en', device='cpu', compute_type='int8', download_root='models')"

Internet access is required for initial dependency installation and model downloading. Speech inference subsequently runs locally.

## Running the Project

Terminal 1:

    npm start

Terminal 2:

    .venv\Scripts\activate
    python bridge.py

Open http://127.0.0.1:5173.

Connect the dashboard to ws://127.0.0.1:8765.

Click Reset, activate the microphone and speak a command.

## Example Commands

- Drop Knight in the middle.
- Drop Valkyrie at the left bridge.
- Drop Knight in the middle, then Fireball the right bridge.

## Measured Performance

| Component | Observed Processing Time |
|---|---:|
| Voice processing | 800 ms |
| Computer vision | 5.01 ms |
| Simulator controller | 0.021 ms |

These are individual prototype test measurements, not average or end-to-end latency.

Eight card templates are loaded. All four cards in the calibrated reference image were successfully recognized.

## Novelty

Unlike basic voice-to-click controllers, RoyaleVoice AI validates instructions against card availability, elixir balance and deployment locations before execution.

The player makes the decisions. AI enables the interaction.

## Current Status

- Offline voice recognition: Working
- Reference-image computer vision: Verified
- Simulator controller: Working
- Dashboard microphone control: Working
- Invalid command rejection: Verified
- WebSocket integration: Working

## Limitations and Future Scope

- Continuous live computer vision requires further development.
- Actual mobile gameplay execution is not implemented.
- Card cycling requires further development.
- Recognition accuracy requires independent testing.
- Microphone device selection may require configuration on different computers.

The current prototype executes actions exclusively in a local simulator.

## Vision

We are not building an AI that plays for the player. We are building an AI that empowers the player to play.