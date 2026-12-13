"""Step 1: make the voice-over for every scene, with word timings for sync and subtitles."""
import asyncio
import json
from pathlib import Path

import edge_tts

from script import RATE, SCENES, VOICE

BUILD = Path(__file__).parent / "build"
BUILD.mkdir(exist_ok=True)


async def make(scene_id: str, text: str) -> None:
    words = []
    with open(BUILD / f"{scene_id}.mp3", "wb") as audio:
        async for chunk in edge_tts.Communicate(text, VOICE, rate=RATE, boundary="WordBoundary").stream():
            if chunk["type"] == "audio":
                audio.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append({"start": chunk["offset"] / 1e7, "end": (chunk["offset"] + chunk["duration"]) / 1e7,
                              "text": chunk["text"]})
    (BUILD / f"{scene_id}.json").write_text(json.dumps({"text": text, "words": words}, indent=1))
    print(f"{scene_id}: {words[-1]['end']:.1f}s, {len(words)} words")


async def main():
    for scene_id, _, text in SCENES:
        done = BUILD / f"{scene_id}.json"
        if done.exists() and json.loads(done.read_text())["text"] == text:
            continue  # already made with the same words
        for attempt in range(5):  # the free voice service sometimes drops a request
            try:
                await make(scene_id, text)
                break
            except Exception as e:
                print(f"{scene_id}: retry {attempt + 1} ({type(e).__name__})")
                await asyncio.sleep(5 * (attempt + 1))
        else:
            raise SystemExit(f"Could not make the voice for {scene_id}")


asyncio.run(main())
