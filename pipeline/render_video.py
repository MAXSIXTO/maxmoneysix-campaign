"""Render queue scripts into vertical 9:16 Shorts with ffmpeg. Local only.

Pipeline: TTS voiceover (Windows System.Speech) -> Ken Burns scenes from
product photos with burned captions (primary hook first, store end card
last) -> concat -> mux audio -> videos/<day>.mp4.

Graceful at every step: no photos -> solid brand card, TTS failure ->
silent video at script length. Never raises past render_day's return dict.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import textwrap
import urllib.request
import wave
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUEUE_DIR = ROOT / "queue"
VIDEO_DIR = ROOT / "videos"
IMG_CACHE = ROOT / "pipeline" / "state" / "imgs"
WIDTH, HEIGHT, FPS = 720, 1200, 30
FONT_CANDIDATES = [
    Path(r"C:\Windows\Fonts\arialbd.ttf"),
    Path(r"C:\Windows\Fonts\segoeuib.ttf"),
    Path(r"C:\Windows\Fonts\consolab.ttf"),
]
BRAND_BG = "0x111111"


def resolve_font() -> Path | None:
    for candidate in FONT_CANDIDATES:
        if candidate.exists():
            return candidate
    return None


def build_scenes(payload: dict, hook_text: str = "", voice_seconds: float | None = None) -> list[dict]:
    """Pure timeline: hook scene -> one scene per shot -> store end card."""
    video = payload.get("video") or {}
    total = float(voice_seconds or video.get("seconds") or 30)
    product = payload.get("product") or {}
    product_img = product.get("image_url") or ""
    shots = list(video.get("shots") or [])
    hook = (hook_text or "").strip()
    if not hook:
        lines = video.get("spoken_lines") or []
        hook = lines[0] if lines else str(product.get("name") or "MAXMONEYSIX")
    hook_d = 3.0
    end_d = 3.0
    if total < 14:
        hook_d = end_d = max(2.0, round(total * 0.18, 2))
    middle = max(total - hook_d - end_d, 3.0)
    per = middle / max(len(shots), 1)
    scenes = [{"kind": "hook", "image": product_img, "caption": hook, "duration": hook_d}]
    for shot in shots:
        scenes.append({
            "kind": "shot",
            "image": shot.get("image_url") or product_img,
            "caption": str(shot.get("on_screen") or product.get("name") or ""),
            "duration": round(per, 3),
        })
    link = str(product.get("link") or "")
    end_caption = f"MAXMONEYSIX\n{product.get('name', '')}\n{link}\nPAID LINK"
    scenes.append({"kind": "end", "image": product_img, "caption": end_caption,
                   "duration": end_d})
    return scenes


def fetch_image(url: str, cache: Path | None = None) -> Path | None:
    if not url:
        return None
    store = cache or IMG_CACHE
    store.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    suffix = ".png" if ".png" in url.lower() else ".jpg"
    target = store / f"{digest}{suffix}"
    if target.exists() and target.stat().st_size > 0:
        return target
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        data = urllib.request.urlopen(request, timeout=30).read()
        if len(data) < 1000:
            return None
        target.write_bytes(data)
        return target
    except Exception:
        return None


def tts(script: str, workdir: Path) -> Path | None:
    """Windows System.Speech voiceover -> workdir/voice.wav. None on failure."""
    if not script.strip():
        return None
    wav = workdir / "voice.wav"
    ps1 = workdir / "tts.ps1"
    safe = script.replace("'", "''")
    ps1.write_text(
        "Add-Type -AssemblyName System.Speech\n"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
        f"$s.SetOutputToWaveFile('{wav.as_posix()}')\n"
        f"$s.Speak('{safe}')\n"
        "$s.Dispose()\n",
        encoding="utf-8-sig",
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1)],
            capture_output=True, timeout=180, check=True,
        )
    except Exception:
        return None
    if wav.exists() and wav.stat().st_size > 1000:
        return wav
    return None


def wav_seconds(wav: Path) -> float:
    with wave.open(str(wav), "rb") as handle:
        return handle.getnframes() / handle.getframerate()


def _scene_clip(scene: dict, image: Path | None, caption_file: Path,
                font: Path, out: Path, workdir: Path) -> None:
    frames = max(int(scene["duration"] * FPS), FPS)
    caption = scene["caption"] or ""
    wrapped = "\n".join(
        "\n".join(textwrap.wrap(line, width=30)) if line else ""
        for line in caption.splitlines()
    ) or " "
    caption_file.write_text(wrapped, encoding="utf-8")
    size = 46 if scene["kind"] == "hook" else (40 if scene["kind"] == "shot" else 42)
    y_pos = "(h-th)/2" if scene["kind"] in ("hook", "end") else "h-th-170"
    draw = (
        f"drawtext=fontfile={font.name}:textfile={caption_file.name}:"
        f"fontsize={size}:fontcolor=white:box=1:boxcolor=black@0.55:"
        f"boxborderw=16:x=(w-tw)/2:y={y_pos}"
    )
    if image is not None:
        vf = (
            f"scale={WIDTH * 2}:{HEIGHT * 2}:force_original_aspect_ratio=increase,"
            f"crop={WIDTH * 2}:{HEIGHT * 2},"
            f"zoompan=z='min(1+0.0011*on,1.16)':d={frames}:"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={WIDTH}x{HEIGHT}:fps={FPS},"
            f"{draw},format=yuv420p"
        )
        cmd = ["ffmpeg", "-loglevel", "error", "-y", "-loop", "1", "-framerate", str(FPS),
               "-i", str(image), "-t", f"{scene['duration']}", "-vf", vf,
               "-preset", "veryfast", str(out)]
    else:
        vf = f"drawtext=fontfile={font.name}:textfile={caption_file.name}:fontsize={size}:fontcolor=white:box=1:boxcolor=black@0.65:boxborderw=16:x=(w-tw)/2:y={y_pos},format=yuv420p"
        cmd = ["ffmpeg", "-loglevel", "error", "-y",
               "-f", "lavfi", "-i", f"color=c={BRAND_BG}:s={WIDTH}x{HEIGHT}:r={FPS}",
               "-t", f"{scene['duration']}", "-vf", vf,
               "-preset", "veryfast", str(out)]
    subprocess.run(cmd, cwd=workdir, check=True, capture_output=True, timeout=300)


def render_day(day: str | None = None, queue_dir: Path | None = None,
               out_dir: Path | None = None) -> dict:
    day = day or date.today().isoformat()
    qdir = Path(queue_dir) if queue_dir else QUEUE_DIR
    odir = Path(out_dir) if out_dir else VIDEO_DIR
    payload_path = qdir / f"{day}.json"
    if not payload_path.exists():
        return {"ok": False, "date": day, "error": f"no queue file {payload_path}"}
    font = resolve_font()
    if font is None:
        return {"ok": False, "date": day, "error": "no bold TTF font found"}
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    hooks = payload.get("hooks") or {}
    hook_text = str((hooks.get("primary") or {}).get("text") or "")
    video = payload.get("video") or {}
    odir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mm6render_") as tmp:
        workdir = Path(tmp)
        shutil.copy(font, workdir / "font.ttf")
        voice = tts(str(video.get("script") or ""), workdir)
        voice_d = wav_seconds(voice) if voice else None
        scenes = build_scenes(payload, hook_text, voice_seconds=voice_d)
        image_paths = [fetch_image(s["image"]) for s in scenes]
        clips = []
        for i, (scene, image) in enumerate(zip(scenes, image_paths)):
            out = workdir / f"scene{i}.mp4"
            _scene_clip(scene, image, workdir / f"cap{i}.txt",
                        workdir / "font.ttf", out, workdir)
            clips.append(out)
        concat = workdir / "concat.txt"
        concat.write_text("".join(f"file '{c.name}'\n" for c in clips), encoding="utf-8")
        silent = workdir / "silent.mp4"
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
             "-i", "concat.txt", "-c", "copy", "silent.mp4"],
            cwd=workdir, check=True, capture_output=True, timeout=300,
        )
        final = odir / f"{day}.mp4"
        if voice is not None:
            subprocess.run(
                ["ffmpeg", "-loglevel", "error", "-y", "-i", "silent.mp4",
                 "-i", "voice.wav", "-map", "0:v", "-map", "1:a",
                 "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
                 "-shortest", "-movflags", "+faststart", str(final)],
                cwd=workdir, check=True, capture_output=True, timeout=300,
            )
        else:
            shutil.copy(silent, final)
    size = final.stat().st_size
    duration = voice_d or float(video.get("seconds") or 0)
    return {
        "ok": True, "date": day, "path": str(final),
        "duration_s": round(duration, 1), "scenes": len(scenes),
        "voiceover": voice is not None, "bytes": size,
        "rights": "Store mockup photos, own-brand promotion",
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Render one day's queue into a Short")
    parser.add_argument("--date", default=date.today().isoformat())
    args = parser.parse_args(argv)
    print(json.dumps(render_day(args.date), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
