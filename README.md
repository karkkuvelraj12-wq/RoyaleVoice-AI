# RoyaleVoice M3

Working local controller simulator for the four-member hackathon project.
Python 3.11.9 Windows x64 portable runtime is included. No package installation is required.

## Run

Double-click `run_demo.bat`, or open this folder in VS Code and run these PowerShell commands.

```powershell
.\runtime\python.exe --version
.\runtime\python.exe main.py
.\runtime\python.exe -m unittest discover -s tests -v
```

Edit `example.json` to change commands or the simulated M2 snapshot. Run a separate input with `--input path.json`. Output is printed and saved to `last_result.json`.

## M1 and M4 integration

```python
from controller import ActionEngine

engine = ActionEngine()
results = engine.execute(
    [{"card": "Valkyrie", "location": "middle", "action": "deploy"}],
    {"elixir": 10, "hand": ["Valkyrie", "Fireball", "Knight", "Archers"]},
)
```

The M2 hand must be ordered left to right. Slots in results are zero-based. Each result includes card, status and latency_ms. Additional fields describe position and remaining elixir or the failure reason. A failed command stops the sequence and remaining commands are skipped.

M4 should serialize submissions and supply a fresh M2 snapshot for every call. Repeating a submission executes it again. The controller conservatively marks a deployed card unavailable for the remainder of a sequence because replacement cards are unknown. It does not predict elixir regeneration. Invalid state raises ValueError for the caller to display.

## Arena mapping

The simulator uses a 600 by 800 coordinate space with the player at the bottom. Supported names are middle, center, left bridge, right bridge, back left and back right. Coordinates are illustrative simulator positions. Device deployment requires calibration against the actual authorized test screen, including viewport offsets and card slots.

## Scope and measurements

Simulator success means a deployment was recorded locally. The simulator stores deployments in memory and the CLI exports them to JSON. Latency measures local validation and simulator execution with perf_counter. It excludes speech recognition, vision, device transport and game confirmation.

The four demo card costs are configured in controller/action_engine.py. Pass a verified costs dictionary to ActionEngine to extend the deck. All commands come from the caller. The controller makes no strategic choices.

Real gameplay execution is limited to an authorized testing environment. This delivery uses the local simulator because authorization has not been provided. A future device backend must implement deploy(card, slot, position), calibrate its input coordinates, handle partial tap failures and verify outcomes before reporting confirmed deployment. ADB and scrcpy are not needed for this local demo.

The included embedded Python runtime supports this standard-library project. Full Python installation is needed for the team's later pip and virtual-environment workflow.
