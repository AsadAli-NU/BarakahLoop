"""Step 3: put scenes, voice-over and subtitles together into one MP4.

Writes out/BarakahLoop_demo.mp4 (subtitles burned in) and out/BarakahLoop_demo.srt
(upload the .srt to YouTube too, so viewers can switch captions on/off).
"""
import json
import subprocess
from pathlib import Path

from script import SCENES

HERE = Path(__file__).parent
BUILD, OUT = HERE / "build", HERE / "out"
OUT.mkdir(exist_ok=True)
FF = Path((BUILD / "ffpath.txt").read_text().strip())
FFMPEG, FFPROBE = str(FF / "ffmpeg.exe"), str(FF / "ffprobe.exe")
TAIL = 0.8
FPS = 30

# How some spoken words should look in the subtitles
SUB_FIX = {"barakahloop dot onrender dot com": "barakahloop.onrender.com", "eighty-five": "85",
           "a hundred and fifty": "150", "a hundred and sixty": "160", "two hundred": "200"}


def run(args):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def duration(path) -> float:
    out = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def cues_for(words, start_at):
    """Group words into short subtitle lines: max 7 words, split at pauses (commas, full stops)."""
    # Merge the spoken web address into one written word, so it is never split across two lines
    merged, i = [], 0
    while i < len(words):
        if [w["text"].lower() for w in words[i:i + 5]] == ["barakahloop", "dot", "onrender", "dot", "com"]:
            merged.append({"start": words[i]["start"], "end": words[i + 4]["end"], "text": "barakahloop.onrender.com"})
            i += 5
        else:
            merged.append(words[i])
            i += 1
    words = merged
    cues, group = [], []
    for i, w in enumerate(words):
        group.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        pause = nxt is None or nxt["start"] - w["end"] > 0.25
        if len(group) >= 7 or pause:
            text = " ".join(x["text"] for x in group)
            for spoken, written in SUB_FIX.items():
                text = text.replace(spoken, written)
            end = min(group[-1]["end"] + 0.35, nxt["start"]) if nxt else group[-1]["end"] + 0.5
            cues.append((start_at + group[0]["start"], start_at + end, text))
            group = []
    return cues


def main():
    parts, cues, clock = [], [], 0.0
    for scene_id, _, _ in SCENES:
        words = json.loads((BUILD / f"{scene_id}.json").read_text())["words"]
        audio = BUILD / f"{scene_id}.mp3"
        length = max(duration(audio), words[-1]["end"]) + TAIL
        offset = float((BUILD / f"{scene_id}.offset").read_text())
        part = BUILD / f"part_{scene_id}.mp4"
        # Cut the scene from the moment the narration starts; hold the last frame if the video is short.
        run([FFMPEG, "-y", "-ss", f"{offset:.3f}", "-i", str(BUILD / f"{scene_id}.webm"), "-i", str(audio),
             "-filter_complex",
             f"[0:v]fps={FPS},tpad=stop_mode=clone:stop_duration=5,trim=duration={length:.3f},setpts=PTS-STARTPTS,"
             f"scale=1280:720,format=yuv420p[v];[1:a]aresample=48000,apad=whole_dur={length:.3f}[a]",
             "-map", "[v]", "-map", "[a]", "-t", f"{length:.3f}",
             "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
             str(part)])
        parts.append(part)
        cues += cues_for(words, clock)
        clock += length
        print(f"{scene_id}: {length:.1f}s")

    # Join the scenes
    (BUILD / "parts.txt").write_text("".join(f"file '{p.name}'\n" for p in parts))
    joined = BUILD / "joined.mp4"
    run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(BUILD / "parts.txt"), "-c", "copy", str(joined)])

    # Subtitles file
    srt = "".join(f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{text}\n\n" for i, (a, b, text) in enumerate(cues, 1))
    (BUILD / "subs.srt").write_text(srt, encoding="utf-8")
    (OUT / "BarakahLoop_demo.srt").write_text(srt, encoding="utf-8")

    # Burn subtitles in, fade from / to black
    style = ("FontName=Segoe UI,FontSize=19,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H99000000,"
             "BackColour=&H99000000,BorderStyle=3,Outline=6,Shadow=0,MarginV=26")
    final = OUT / "BarakahLoop_demo.mp4"
    subprocess.run([FFMPEG, "-y", "-i", "joined.mp4", "-vf",
                    f"subtitles=subs.srt:force_style='{style}',fade=t=in:st=0:d=0.6,fade=t=out:st={clock - 0.8:.2f}:d=0.8",
                    "-af", f"afade=t=out:st={clock - 0.8:.2f}:d=0.8",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-c:a", "aac", "-b:a", "160k",
                    "-movflags", "+faststart", str(final.resolve())],
                   check=True, cwd=BUILD, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    print(f"\nDone: {final} ({clock:.1f}s = {int(clock // 60)}:{int(clock % 60):02d})")


if __name__ == "__main__":
    main()
