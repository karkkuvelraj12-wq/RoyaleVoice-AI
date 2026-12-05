"""CLI runner for M3 local deployment simulator."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from controller import ActionEngine

ROOT = Path(__file__).resolve().parent


def main() -> int:
    """Execute commands from a JSON fixture against the local simulator."""
    parser = argparse.ArgumentParser(description="RoyaleVoice M3 local deployment simulator")
    parser.add_argument("--input", type=Path, default=ROOT / "example.json")
    args = parser.parse_args()
    try:
        payload = json.loads(args.input.read_text(encoding="utf-8"))
        engine = ActionEngine()
        results = engine.execute(payload["commands"], payload["state"])
        output = {
            "mode": engine.execution_mode,
            "results": results,
            "deployments": engine.backend.deployments,
        }
        print(json.dumps(output, indent=2))
        return 0 if all(item["status"] == "success" for item in results) else 1
    except (ValueError, KeyError, OSError, json.JSONDecodeError) as error:
        print(f"Input error: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
