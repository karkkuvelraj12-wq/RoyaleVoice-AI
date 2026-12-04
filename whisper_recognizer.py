
import sounddevice as sd
import numpy as np
from faster_whisper import WhisperModel
from command_parser import parse_commands
from pathlib import Path
import time
import json

SAMPLE_RATE = 16000
DEVICE = 1
DURATION = 5

MODEL_DIR = Path(__file__).resolve().parent.parent / "models"

print("Loading AI model...")

model = WhisperModel(
    "base.en",
    device="cpu",
    compute_type="int8",
    download_root=str(MODEL_DIR),
    local_files_only=True
)

print("RoyaleVoice AI - M1 Ready!")

try:
    while True:
        input("\nPress ENTER when ready to speak...")
        print("SPEAK NOW!")

        audio = sd.rec(
            int(DURATION * SAMPLE_RATE),
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            device=DEVICE
        )

        sd.wait()
        audio = audio.flatten()

        audio = (
            np.diff(audio, prepend=audio[0]) * 0.5
            + audio * 0.5
        )

        peak = np.max(np.abs(audio))

        if peak < 0.005:
            print("Audio too quiet.")
            continue

        audio = audio / peak * 0.9

        start = time.perf_counter()

        segments, info = model.transcribe(
            audio,
            language="en",
            beam_size=3,
            vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt=(
                "Clash Royale game commands. "
                "Knight, Valkyrie, Fireball, Giant, "
                "Archers, Hog Rider, left, right, "
                "middle, bridge, deploy, drop."
            )
        )

        text = " ".join(
            s.text for s in segments
        ).strip()

        print("\nRecognized:", text)

        commands = parse_commands(text)

        if commands:
            print("COMMAND PARSED:")
            print(json.dumps(commands, indent=4))
        else:
            print("Invalid or ambiguous command.")

        elapsed = (time.perf_counter() - start) * 1000

        print(f"Processing time: {elapsed:.0f} ms")

except KeyboardInterrupt:
    print("\nVoice engine stopped.")
