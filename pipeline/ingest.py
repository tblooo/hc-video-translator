"""Stage 1 — Ingest: download the Loom video, extract audio + frames, write manifest."""
import json
import re
import sys

from . import config
from .utils import (ensure_dirs, ffprobe_duration, paths, save_manifest, sh, slugify)


def _probe_title(url):
    out = sh(["yt-dlp", "-J", "--no-warnings", url])
    meta = json.loads(out.stdout)
    return meta.get("title") or meta.get("id") or "video"


def _category_from_title(title):
    """Derive the Help-Center block folder from the title prefix.
    "Credits - Enriquecimientos" -> "CREDITS"; "AI Finder - ..." -> "AI_FINDER"."""
    head = title.split(" - ")[0].strip() if " - " in title else ""
    if not head:
        return None
    return re.sub(r"[^A-Z0-9]+", "_", head.upper()).strip("_") or None


def _normalize_category(cat):
    """Normalize a user-supplied destination directory into UPPERCASE_UNDERSCORE
    segments, preserving '/' for nested block folders (and stripping any path
    traversal). Examples: "credits" -> "CREDITS"; "START_HERE/GUIDE1" ->
    "START_HERE/GUIDE1"; "start here/guide 1" -> "START_HERE/GUIDE_1"."""
    if not cat:
        return None
    parts = []
    for seg in cat.replace("\\", "/").split("/"):
        seg = re.sub(r"[^A-Za-z0-9]+", "_", seg).strip("_").upper()
        if seg:                                        # drops "", ".", ".." -> no traversal
            parts.append(seg)
    return "/".join(parts) or None


def ingest(url, slug=None, voice=None, src=None, tgt=None, category=None):
    title = _probe_title(url)
    base = slug or slugify(title)
    # user-chosen destination directory wins; else auto-derive the block from the title
    cat = _normalize_category(category) or _category_from_title(title)
    slug = f"{cat}/{base}" if cat else base
    voice = voice or config.DEFAULT_VOICE_ID
    src = src or config.SRC_LANG
    tgt = tgt or config.TGT_LANG
    p = ensure_dirs(slug)
    print(f"[ingest] slug={slug!r} title={title!r} category={cat!r}", file=sys.stderr)

    original = p["source"] / "original.mp4"
    sh(["yt-dlp", "-f", "bv*+ba/b", "--merge-output-format", "mp4",
        "-o", str(original), "--force-overwrites", url])

    # untouched backup
    sh(["cp", str(original), str(p["source"] / "original_UNTOUCHED.mp4")])

    # audio: 16k mono (STT) + 48k stereo (reference)
    sh(["ffmpeg", "-y", "-i", str(original), "-vn", "-ac", "1", "-ar", "16000",
        "-c:a", "pcm_s16le", str(p["source"] / "source_audio.wav")])
    sh(["ffmpeg", "-y", "-i", str(original), "-vn", "-ac", "2", "-ar", "48000",
        "-c:a", "pcm_s16le", str(p["source"] / "source_audio_hq.wav")])

    # frames for reading on-screen UI text
    sh(["ffmpeg", "-y", "-i", str(original), "-vf", f"fps={config.FRAME_FPS}",
        str(p["frames"] / "frame_%03d.png")])

    duration = ffprobe_duration(original)
    n_frames = len(list(p["frames"].glob("*.png")))
    save_manifest(slug, url=url, title=title, category=cat, voice_id=voice,
                  src_lang=src, tgt_lang=tgt, duration=round(duration, 3),
                  frames=n_frames, stage="ingest")
    print(f"[ingest] duration={duration:.3f}s frames={n_frames} -> runs/{slug}/", file=sys.stderr)
    return slug
