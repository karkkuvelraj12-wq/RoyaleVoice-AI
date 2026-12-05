"""CLI entry point for standalone hands-free offline voice recognition."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from voice.audio_utils import list_compatible_microphones  # noqa: E402
from voice.engine import (  # noqa: E402
    ALLOWED_MODELS,
    OfflineVoiceEngine,
    VoiceConfig,
    VoiceTranscription,
)


def _write_ipc_command(output_path: Path, payload: dict[str, Any]) -> None:
    temp_path = output_path.with_suffix(".tmp")
    temp_path.write_text(json.dumps(payload), encoding="utf-8")
    temp_path.replace(output_path)


def start_listening(
    model_name: str = "base.en",
    device: int | str | None = None,
    min_confidence: float = 0.45,
    tts_enabled: bool = True,
) -> None:
    """Run continuous hands-free listening loop in standalone CLI mode."""
    config = VoiceConfig(
        model_name=model_name,
        device=device,
        min_confidence=min_confidence,
        tts_enabled=tts_enabled,
    )
    engine = OfflineVoiceEngine(config=config)
    output_path = ROOT / "voice_command.json"

    def handle_transcription(res: VoiceTranscription) -> None:
        if not res.transcript:
            return
        print(f"\nRecognized ({res.confidence:.2f}): {res.transcript}")
        if res.commands:
            print("COMMAND PARSED:")
            print(json.dumps(res.commands, indent=2))
            _write_ipc_command(output_path, res.to_payload())
            engine.feedback.speak_result(
                True,
                ", ".join(f"{c['card']} {c['location']}" for c in res.commands),
            )
        else:
            print(f"Rejected: {res.rejected_reason}")
        print(f"Processing time: {res.latency_ms:.0f} ms")

    mic = engine.start_listening(on_transcription=handle_transcription)
    print(f"RoyaleVoice AI - M1 Ready | Model: {model_name} | Mic [{mic.index}]: {mic.name}")
    print("Press Ctrl+C to stop.")
    try:
        while engine.is_listening or engine.last_error is None:
            time.sleep(0.25)
    except KeyboardInterrupt:
        print("\nVoice engine stopped.")
    finally:
        engine.close()


def main() -> int:
    """CLI entrypoint supporting microphone listing and model selection."""
    parser = argparse.ArgumentParser(description="RoyaleVoice M1 Offline Voice Engine")
    parser.add_argument("--model", choices=ALLOWED_MODELS, default="base.en")
    parser.add_argument("--device", default=None, help="Microphone index or name substring")
    parser.add_argument("--min-confidence", type=float, default=0.45)
    parser.add_argument("--no-tts", action="store_true")
    parser.add_argument("--list-mics", action="store_true")
    args = parser.parse_args()

    if args.list_mics:
        mics = list_compatible_microphones()
        print(json.dumps([m.to_dict() for m in mics], indent=2))
        return 0

    start_listening(
        model_name=args.model,
        device=args.device,
        min_confidence=args.min_confidence,
        tts_enabled=not args.no_tts,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
