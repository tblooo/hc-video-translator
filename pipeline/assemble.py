"""Stage 5 — Assemble fitted segments onto the timeline and mux into the video.

Anchors each segment at its original start; fills gaps to the next start with
silence, so on-screen events stay in sync and no segment overruns the next.
Then loudnorm and mux (video stream copied untouched).
"""
import os
import sys

from . import config
from .utils import (dub_clips, ffprobe_duration, final_video, load_manifest, paths,
                    read_json, save_manifest, sh)


def _silence(seconds, path):
    sh(["ffmpeg", "-y", "-f", "lavfi", "-i", f"anullsrc=r={config.OUTPUT_SR}:cl=mono",
        "-t", f"{max(seconds, 0.001):.4f}", "-c:a", "pcm_s16le", path])


def _fade(in_wav, out_wav, fade_in, fade_out):
    """Apply short in/out fades (length-preserving) so the clip eases into silence."""
    d = ffprobe_duration(in_wav)
    filt = []
    if fade_in:
        filt.append(f"afade=t=in:curve={config.FADE_CURVE_IN}:st=0:d={config.FADE_IN}")
    if fade_out:
        st = max(d - config.FADE_OUT, 0.0)
        filt.append(f"afade=t=out:curve={config.FADE_CURVE_OUT}:st={st:.4f}:d={config.FADE_OUT}")
    sh(["ffmpeg", "-y", "-i", in_wav, "-af", ",".join(filt), out_wav])


def assemble(slug):
    p = paths(slug)
    man = load_manifest(slug)
    master = float(man.get("duration") or ffprobe_duration(p["original"]))
    segs = sorted(dub_clips(slug), key=lambda s: s["start"])

    pieces, tmp = [], []
    cursor = 0.0
    n = len(segs)
    for idx, seg in enumerate(segs):
        i = seg["id"]
        fit = p["audio"] / f"seg_{i:02d}_fit.wav"
        if not fit.exists():
            continue
        start = float(seg["start"])
        d = ffprobe_duration(fit)
        gap_before = start - cursor
        next_start = float(segs[idx + 1]["start"]) if idx + 1 < n else master
        gap_after = next_start - (start + d)
        if gap_before < -0.05:
            print(f"[assemble] WARNING seg {i} overlaps previous by {-gap_before:.2f}s",
                  file=sys.stderr)
        if gap_before > 0.02:
            sp = str(p["audio"] / f"_sil_{i:02d}.wav")
            _silence(gap_before, sp); pieces.append(sp); tmp.append(sp)
        # smooth only at real silence boundaries; keep contiguous/stitched clips seamless
        fade_in = gap_before > config.FADE_GAP_MIN
        fade_out = gap_after > config.FADE_GAP_MIN
        piece = str(fit)
        if fade_in or fade_out:
            fp = str(p["audio"] / f"_fade_{i:02d}.wav")
            _fade(str(fit), fp, fade_in, fade_out); piece = fp; tmp.append(fp)
        pieces.append(piece)
        cursor = start + d
    tail = master - cursor
    if tail > 0.02:
        sp = str(p["audio"] / "_sil_tail.wav")
        _silence(tail, sp); pieces.append(sp); tmp.append(sp)

    listfile = str(p["audio"] / "_concat.txt")
    with open(listfile, "w") as f:
        for piece in pieces:
            f.write(f"file '{os.path.abspath(piece)}'\n")
    raw = str(p["audio"] / "dub_track_raw.wav")
    sh(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", listfile,
        "-c:a", "pcm_s16le", raw])

    sh(["ffmpeg", "-y", "-i", raw, "-af",
        f"loudnorm=I={config.TARGET_LUFS}:TP={config.TRUE_PEAK}:LRA={config.LRA}",
        "-ar", str(config.OUTPUT_SR), "-ac", "1", str(p["dub_track"])])

    out = final_video(slug)
    sh(["ffmpeg", "-y", "-i", str(p["original"]), "-i", str(p["dub_track"]),
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
        "-b:a", "192k", "-shortest", str(out)])

    dub_dur = ffprobe_duration(p["dub_track"])
    fin_dur = ffprobe_duration(out)
    save_manifest(slug, stage="assemble", dub_track_seconds=round(dub_dur, 3),
                  final_seconds=round(fin_dur, 3), final_path=str(out))
    print(f"[assemble] master={master:.3f} dub={dub_dur:.3f} final={fin_dur:.3f} -> {out}",
          file=sys.stderr)

    for piece in tmp + [listfile, raw]:
        try:
            os.remove(piece)
        except OSError:
            pass
    return out
