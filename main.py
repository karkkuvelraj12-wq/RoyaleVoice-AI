import argparse
import json
from pathlib import Path
from controller import ActionEngine

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="RoyaleVoice M3 local deployment simulator")
    parser.add_argument("--input", type=Path, default=ROOT / "example.json")
    args = parser.parse_args()
    try:
        payload = json.loads(args.input.read_text(encoding="utf-8"))
        engine = ActionEngine()
        results = engine.execute(payload["commands"], payload["state"])
        output = {"mode": "simulator", "results": results, "deployments": engine.backend.deployments}
        print(json.dumps(output, indent=2))
        (ROOT / "last_result.json").write_text(json.dumps(output, indent=2), encoding="utf-8")
        return 0 if all(item["status"] == "success" for item in results) else 1
    except (ValueError, KeyError, OSError) as error:
        print(f"Input error: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
