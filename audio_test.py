
import sounddevice as sd
import numpy as np
import wave

DEVICE = 1
RATE = 16000
DURATION = 5

input("Press ENTER when ready...")
print("Speak now!")

audio = sd.rec(
    RATE * DURATION,
    samplerate=RATE,
    channels=1,
    dtype="float32",
    device=DEVICE
)

sd.wait()

print("Peak volume:", np.max(np.abs(audio)))
print("Playing your recording...")

sd.play(audio, RATE)
sd.wait()

pcm = (np.clip(audio, -1, 1) * 32767).astype("int16")

with wave.open("test_voice.wav", "wb") as f:
    f.setnchannels(1)
    f.setsampwidth(2)
    f.setframerate(RATE)
    f.writeframes(pcm.tobytes())

print("Recording saved: test_voice.wav")
