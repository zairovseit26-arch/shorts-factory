#!/usr/bin/env python3
"""Assemble a voiceless, music-free Short from manifest.json.

Usage:  python3 assemble.py manifest.json locked.mp4
Needs:  ffmpeg with the drawtext filter, plus the clip and SFX files named in the manifest.
Font:   set FONT=/path/to/font.ttf to override the default.
"""
import json
import os
import subprocess
import sys
import tempfile
import textwrap

FONT = os.environ.get("FONT", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
FONT_SIZE = 72
TEXT_COLOR = "white"
BORDER_COLOR = "black"  # thin dark outline
TEXT_Y = "(h-text_h)/2"  # vertically centered, clear of Shorts UI at top and bottom
WRAP_CHARS = 18
FADE_OUT = 0.5  # audio fades to silence over the last 0.5s (end of beat 8)


def run(cmd):
    r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if r.returncode != 0:
        sys.exit(f"ffmpeg failed ({r.returncode}):\n{r.stderr[-2000:]}")


def build_segment(beat, base, tmp, w, h, fps):
    d = beat["end"] - beat["start"]
    clip = os.path.join(base, beat["clip"])
    if not os.path.exists(clip):
        sys.exit(f"Missing clip: {clip}")
    txt = os.path.join(tmp, f"t{beat['id']}.txt")
    with open(txt, "w", encoding="utf-8") as f:
        f.write(textwrap.fill(beat["text"], WRAP_CHARS))
    seg = os.path.join(tmp, f"s{beat['id']}.mp4")
    vf = (
        f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps},"
        f"tpad=stop_mode=clone:stop_duration={d},"
        f"drawtext=fontfile={FONT}:textfile={txt}:fontsize={FONT_SIZE}:"
        f"fontcolor={TEXT_COLOR}:borderw=2:bordercolor={BORDER_COLOR}:line_spacing=12:text_align=center:"
        f"x=(w-text_w)/2:y={TEXT_Y}:enable='between(t,0.2,{d - 0.2})'"
    )
    run(["ffmpeg", "-y", "-i", clip, "-vf", vf, "-t", str(d), "-an",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", seg])
    return seg


def build_audio(m, base, tmp):
    total = m["duration"]
    inputs, chains = [], []
    for b in m["beats"]:
        for s in b.get("sfx", []):
            path = os.path.join(base, s["file"])
            if not os.path.exists(path):
                print(f"Warning: missing SFX {path}, skipped")
                continue
            ms = int((b["start"] + s["offset"]) * 1000)
            i = len(chains)
            inputs += ["-i", path]
            chains.append(
                f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,"
                f"adelay={ms}|{ms}[a{i}]"
            )
    out = os.path.join(tmp, "audio.wav")
    if not inputs:
        run(["ffmpeg", "-y", "-f", "lavfi", "-t", str(total),
             "-i", "anullsrc=r=44100:cl=stereo", out])
        return out
    labels = "".join(f"[a{i}]" for i in range(len(chains)))
    fc = (";".join(chains) +
          f";{labels}amix=inputs={len(chains)}:normalize=0,"
          f"apad=whole_dur={total},atrim=0:{total},"
          f"afade=t=out:st={total - FADE_OUT}:d={FADE_OUT}[mix]")
    run(["ffmpeg", "-y", *inputs, "-filter_complex", fc, "-map", "[mix]", out])
    return out


def main():
    manifest = sys.argv[1] if len(sys.argv) > 1 else "manifest.json"
    out = sys.argv[2] if len(sys.argv) > 2 else "output.mp4"
    base = os.path.dirname(os.path.abspath(manifest))
    with open(manifest, encoding="utf-8") as f:
        m = json.load(f)
    w, h = map(int, m["resolution"].split("x"))
    tmp = tempfile.mkdtemp()

    segs = [build_segment(b, base, tmp, w, h, m["fps"]) for b in m["beats"]]
    lst = os.path.join(tmp, "list.txt")
    with open(lst, "w") as f:
        f.writelines(f"file '{s}'\n" for s in segs)
    video = os.path.join(tmp, "video.mp4")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", video])

    audio = build_audio(m, base, tmp)
    run(["ffmpeg", "-y", "-i", video, "-i", audio, "-map", "0:v", "-map", "1:a",
         "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", str(m["duration"]), out])
    print(f"Done: {out}")


if __name__ == "__main__":
    main()
