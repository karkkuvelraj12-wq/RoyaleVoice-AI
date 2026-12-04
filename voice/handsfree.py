
import queue
import json
import time
import numpy as np
import sounddevice as sd

from pathlib import Path
from collections import deque
from faster_whisper import WhisperModel
from command_parser import parse_commands

SAMPLE_RATE = 16000
DEVICE = 1
BLOCK_SIZE = 1600

SILENCE_BLOCKS = 7
MAX_BLOCKS = 80
MIN_BLOCKS = 4

audio_queue = queue.Queue(maxsize=150)

MODEL_DIR = (
    Path(__file__).resolve().parent.parent
    / "models"
)


def callback(indata, frames, time_info, status):
    try:
        audio_queue.put_nowait(
            indata.copy().flatten()
        )
    except queue.Full:
        pass


def get_volume(block):
    return float(np.sqrt(np.mean(block ** 2)))


def calibrate_noise():
    print("\nCalibrating background noise...")
    print("Please remain silent for 3 seconds.")

    levels = []

    for _ in range(30):
        block = audio_queue.get()
        levels.append(get_volume(block))

    noise = float(np.median(levels))
    threshold = max(0.012, noise * 2.0)

    print(f"Background noise: {noise:.4f}")
    print(f"Speech threshold: {threshold:.4f}")
    print("Calibration completed!")

    return threshold


def process_audio(model, recorded):

    audio = np.concatenate(recorded)

    # Reduce DC offset
    audio = audio - np.mean(audio)

    # Audio preprocessing
    audio = (
        np.diff(audio, prepend=audio[0]) * 0.5
        + audio * 0.5
    )

    peak = np.max(np.abs(audio))

    if peak < 0.005:
        return

    audio = audio / peak * 0.9

    start = time.perf_counter()

    segments, _ = model.transcribe(
        audio,
        language="en",
        beam_size=3,
        vad_filter=True,
        condition_on_previous_text=False,
        initial_prompt=(
            "Clash Royale game commands. "
            "Drop, deploy, place, cast, then. "
            "Knight, Archers, Giant, Valkyrie, "
            "Fireball, Mini Pekka, Hog Rider, "
            "Wizard, Musketeer, Arrows, Witch. "
            "Left bridge, right bridge, "
            "upper middle, lower middle, "
            "upper left, upper right, "
            "lower left, lower right, "
            "left middle, right middle."
        )
    )

    segments = list(segments)

    text = " ".join(
        s.text for s in segments
    ).strip()

    if not text:
        return

    print("\nRecognized:", text)

    commands = parse_commands(text)

    
    if commands:
        print("COMMAND PARSED:")
        print(json.dumps(commands, indent=4))

        output = {
            "type": "voice",
            "transcript": text,
            "commands": commands
        }

        output_path = MODEL_DIR.parent / "voice_command.json"
        temp_path = output_path.with_suffix(".tmp")

        temp_path.write_text(
            json.dumps(output),
            encoding="utf-8"
        )

        temp_path.replace(output_path)

        print("Command saved for bridge!")

    else:
        print("Invalid command. Please repeat.")


    

    latency = (
        time.perf_counter() - start
    ) * 1000

    print(f"Processing time: {latency:.0f} ms")


def start_listening():

    print("Loading offline AI model...")

    model = WhisperModel(
        "base.en",
        device="cpu",
        compute_type="int8",
        download_root=str(MODEL_DIR),
        local_files_only=True
    )

    recording = False
    recorded = []
    silence = 0

    pre_roll = deque(maxlen=4)

    print("\nRoyaleVoice AI - Enhanced Mode")
    print("Press Ctrl+C to stop.")

    try:
        with sd.InputStream(
            device=DEVICE,
            samplerate=SAMPLE_RATE,
            blocksize=BLOCK_SIZE,
            channels=1,
            dtype="float32",
            callback=callback
        ):

            threshold = calibrate_noise()

            print("\nListening...")

            while True:

                block = audio_queue.get()
                volume = get_volume(block)

                if not recording:

                    pre_roll.append(block)

                    if volume > threshold:

                        recording = True
                        recorded = list(pre_roll)
                        silence = 0

                        print("Speech detected...")

                else:

                    recorded.append(block)

                    if volume < threshold:
                        silence += 1
                    else:
                        silence = 0

                    if (
                        silence >= SILENCE_BLOCKS
                        or len(recorded) >= MAX_BLOCKS
                    ):

                        if len(recorded) >= MIN_BLOCKS:

                            print("Processing...")
                            process_audio(model, recorded)

                        recording = False
                        recorded = []
                        silence = 0

                        pre_roll.clear()

                        while True:
                            try:
                                audio_queue.get_nowait()
                            except queue.Empty:
                                break

                        print("\nListening...")

    except KeyboardInterrupt:
        print("\nVoice engine stopped.")


if __name__ == "__main__":
    start_listening()
