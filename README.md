# RoyaleVoice — M4 dashboard

Local browser frontend for the hackathon. No dependency installation required beyond Node.js. It does not control a device or live game. This is a browser dashboard; embedding or rewriting it in PySide6 is separate integration work.

## Run

From this folder in PowerShell:

```powershell
npm run dev
```

Open http://127.0.0.1:5173. To check JavaScript and command contracts:

```powershell
npm run check
node --test tests/commands.test.cjs
```

## Working demo

Type `Drop Valkyrie in the middle, then Fireball the right bridge.` and press Enter. Commands run sequentially, place markers in the arena, spend simulated elixir, and appear in the activity log. Refill elixir manually. Reset session cancels remaining simulated actions. Action history exports JSON. Four demo cards are supported: Valkyrie, Fireball, Knight, Archers. Locations: middle, left, right, back, left bridge, right bridge. The hand does not cycle. Timing includes a deliberate 400 ms preview pause and is not speech-recognition or real-device latency.

## M1/M2/M3 integration

The dashboard exposes `window.RoyaleVoice` for an embedding host or JavaScript adapter:

```javascript
await window.RoyaleVoice.submitCommands([
  {card: 'Valkyrie', location: 'middle', action: 'deploy'}
]);
window.RoyaleVoice.updateVision({
  elixir: 10, hand: ['Valkyrie', 'Fireball', 'Knight', 'Archers']
});
window.RoyaleVoice.ingestAction({
  card: 'Valkyrie', status: 'success', latency_ms: 125
});
```

Values above are examples, not measured outcomes. `submitCommands` always uses the simulator. `ingestAction` displays a backend result without simulating a second deployment. `getState()` returns a copy of the current state.

Connections accepts a local WebSocket URL (default `ws://127.0.0.1:8765`). **A Python bridge is not included**; the teammate integrating the backend must implement these messages. The frontend sends:

```json
{"type":"start_listening"}
{"type":"stop_listening"}
```

The bridge may send:

```json
{"type":"voice","transcript":"Drop Valkyrie in the middle","commands":[{"card":"Valkyrie","location":"middle","action":"deploy"}]}
{"type":"vision","data":{"elixir":10,"hand":["Valkyrie","Fireball","Knight","Archers"]}}
{"type":"action_result","data":{"card":"Valkyrie","status":"success","latency_ms":125}}
```

`location` and `message` are optional on action results. Microphone capture and offline Vosk recognition belong to M1. A connected bridge does not prove that Vosk or the microphone is ready. The browser never sends deployment requests to an external controller. Incoming voice commands run in the simulator. Elixir and hand are snapshot inputs; simulator actions locally consume that snapshot. Unsupported cards can be displayed from vision but cannot be deployed by this demo.

The interface uses optional Google Fonts with system fallbacks; its functions and locally drawn card/arena graphics work without that network request. No cloud speech service is used.
