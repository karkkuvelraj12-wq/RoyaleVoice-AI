
import queue
import json
import sounddevice as sd
from vosk import Model, KaldiRecognizer
from pathlib import Path

MODEL_PATH = (
    Path(__file__).resolve().parent.parent
    / "models"
    / "vosk-model-small-en-us-0.15"
)

audio_queue = queue.Queue()

def callback(indata, frames, time, status):
    if status:
        print(status)
    audio_queue.put(bytes(indata))

def start_listening():
    print("Loading offline AI model...")

    model = Model(str(MODEL_PATH))

    grammar = [
        "deploy knight",
        "drop valkyrie",
        "fireball",
        "archers",
        "giant",
        "mini pekka",
        "hog rider",
        "wizard",
        "left",
        "right",
        "middle",
        "bridge",
        "on the",
        "in the",
        "then",
        "left bridge",
        "right bridge",
        "[unk]"
    ]

    recognizer = KaldiRecognizer(
        model, 16000, json.dumps(grammar)
    )

    print("\nRoyaleVoice AI - M1")
    print("Using Realtek laptop microphone")
    print("Listening to your voice...")
    print("Press Ctrl+C to stop.\n")

    try:
        with sd.RawInputStream(
            device=2,
            samplerate=16000,
            blocksize=1600,
            dtype="int16",
            channels=1,
            callback=callback
        ):
            while True:
                data = audio_queue.get()

                if recognizer.AcceptWaveform(data):
                    result = json.loads(
                        recognizer.Result()
                    )
                    text = result.get("text", "")

                    if text:
                        print("Recognized:", text)

    except KeyboardInterrupt:
        print("\nVoice engine stopped.")

if __name__ == "__main__":
    start_listening()
