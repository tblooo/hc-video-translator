"""Shared helpers: env loading, ffprobe, slugify, run-dir layout, manifest I/O."""
import json
import os
import re
import subprocess
import unicodedata
from pathlib import Path

from .config import ENV_FILE, RUNS_DIR


def load_env():
    """Load KEY=VALUE lines from .env into os.environ (without overriding existing)."""
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def sh(cmd, **kw):
    """Run a command, raising on failure; returns CompletedProcess with captured output."""
    return subprocess.run(cmd, capture_output=True, text=True, check=True, **kw)


def ffprobe_duration(path):
    out = sh(["ffprobe", "-v", "error", "-show_entries", "format=duration",
              "-of", "default=nw=1:nk=1", str(path)])
    return float(out.stdout.strip())


def slugify(text, maxlen=48):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^\w\s-]", "", text).strip().lower()
    text = re.sub(r"[\s_-]+", "-", text)
    return (text[:maxlen].rstrip("-")) or "video"


def paths(slug):
    d = RUNS_DIR / slug
    return {
        "root": d,
        "source": d / "01_source",
        "frames": d / "01_source" / "frames",
        "analysis": d / "02_analysis",
        "script": d / "03_script",
        "audio": d / "04_audio",
        "final": d / "05_final",
        "manifest": d / "manifest.json",
        "original": d / "01_source" / "original.mp4",
        "source_audio": d / "01_source" / "source_audio.wav",
        "transcript": d / "02_analysis" / "transcript_es.json",
        "segments": d / "02_analysis" / "segments.json",
        "script_template": d / "03_script" / "script_en.template.json",
        "script_en": d / "03_script" / "script_en.json",
        "decisions": d / "03_script" / "translation_decisions.md",
        "dub_track": d / "04_audio" / "dub_track.wav",
        "fit_report": d / "04_audio" / "fit_report.json",
    }


def ensure_dirs(slug):
    p = paths(slug)
    for key in ("source", "frames", "analysis", "script", "audio", "final"):
        p[key].mkdir(parents=True, exist_ok=True)
    return p


def dub_clips(slug):
    """The audio clips to assemble: TTS groups (04_audio/clips.json) if present,
    else fall back to the raw script segments. Each item is {id, start}."""
    p = paths(slug)
    cj = p["audio"] / "clips.json"
    if cj.exists():
        return read_json(cj)["clips"]
    segs = sorted(read_json(p["script_en"])["segments"], key=lambda s: s["start"])
    return [{"id": s["id"], "start": s["start"]} for s in segs]


def final_video(slug):
    base = slug.rsplit("/", 1)[-1]          # slug may be "CATEGORY/video-slug"
    return paths(slug)["final"] / f"{base}_en.mp4"


def load_manifest(slug):
    mp = paths(slug)["manifest"]
    return json.loads(mp.read_text()) if mp.exists() else {}


def save_manifest(slug, **updates):
    mp = paths(slug)["manifest"]
    data = load_manifest(slug)
    data["slug"] = slug
    data.update(updates)
    mp.parent.mkdir(parents=True, exist_ok=True)
    mp.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    return data


def read_json(path):
    return json.loads(Path(path).read_text())


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2))
