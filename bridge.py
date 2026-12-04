import asyncio
import json
import subprocess
import sys
import cv2
import websockets

from pathlib import Path
from contextlib import suppress
from vision.vision_engine import VisionEngine
from controller import ActionEngine

ROOT = Path(__file__).resolve().parent

vision = VisionEngine()
controller = ActionEngine()


async def handler(ws):
    voice_process = None
    voice_path = ROOT / "voice_command.json"

    print("Dashboard connected!")

    # M2 COMPUTER VISION
    frame = cv2.imread(
        str(ROOT / "assets/screenshots/reference.png")
    )

    state = vision.get_game_state(frame)

    await ws.send(json.dumps({
        "type": "vision_preview",
        "data": {
            **state,
            "latency_ms": vision.last_latency_ms
        }
    }))

    await ws.send(json.dumps({
        "type": "vision",
        "data": state
    }))

    print("M2 vision state sent!")
    print("Vision latency:", vision.last_latency_ms, "ms")

    # MICROPHONE STOP FUNCTION
    async def stop_microphone():
        nonlocal voice_process

        if voice_process is not None:
            if voice_process.poll() is None:
                voice_process.terminate()
                await asyncio.to_thread(voice_process.wait)

            voice_process = None

        voice_path.unlink(missing_ok=True)
        print("Microphone stopped!")

    # M1 VOICE COMMAND FORWARDING
    async def forward_voice():
        while True:
            if voice_path.exists():
                try:
                    data = json.loads(
                        voice_path.read_text(encoding="utf-8")
                    )

                    voice_path.unlink()

                    await ws.send(json.dumps(data))

                    print("Voice command sent!")

                except Exception as error:
                    print("Voice error:", error)

            await asyncio.sleep(0.1)

    voice_task = asyncio.create_task(forward_voice())

    try:
        async for raw in ws:
            try:
                data = json.loads(raw)

                print("Received:", data)

                message_type = data.get("type")

                # START MICROPHONE
                if message_type == "start_listening":

                    if (
                        voice_process is None
                        or voice_process.poll() is not None
                    ):
                        voice_path.unlink(missing_ok=True)

                        voice_process = subprocess.Popen(
                            [
                                sys.executable,
                                "-u",
                                str(ROOT / "voice/handsfree.py")
                            ],
                            cwd=str(ROOT)
                        )

                        print("Microphone started!")

                    continue

                # STOP MICROPHONE
                if message_type == "stop_listening":

                    await stop_microphone()

                    continue

                # M3 COMMAND EXECUTION
                if message_type == "commands":

                    commands = data["commands"]
                    current_state = data["state"]

                    results = controller.execute(
                        commands,
                        current_state
                    )

                    for command, result in zip(
                        commands, results
                    ):
                        result["location"] = command["location"]

                        result["message"] = result.get(
                            "reason",
                            "Executed by M3 simulator"
                        )

                        if result["status"] == "skipped":
                            result["status"] = "failed"

                        if result["status"] == "success":

                            current_state["elixir"] = result[
                                "remaining_elixir"
                            ]

                            current_state["hand"][
                                result["slot"]
                            ] = "Unknown"

                        await ws.send(json.dumps({
                            "type": "action_result",
                            "data": result
                        }))

                        print("Action result:", result)

                    # UPDATE SIMULATOR STATE
                    await ws.send(json.dumps({
                        "type": "vision",
                        "data": current_state
                    }))

                    print("M3 execution completed!")

            except Exception as error:
                print("Bridge error:", error)

    finally:

        voice_task.cancel()

        with suppress(asyncio.CancelledError):
            await voice_task

        await stop_microphone()

        print("Dashboard disconnected!")


async def main():

    print("=" * 45)
    print("RoyaleVoice AI Integration Bridge")
    print("M1 - Offline Voice Recognition")
    print("M2 - Computer Vision")
    print("M3 - Simulator Controller")
    print("M4 - Dashboard")
    print("=" * 45)
    print("WebSocket: ws://127.0.0.1:8765")

    async with websockets.serve(
        handler,
        "127.0.0.1",
        8765
    ):
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())