"""Stage 5 — Assemble fitted segments onto the timeline and mux into the video.

Anchors each segment at its original start; fills gaps to the next start with
silence, so on-screen events stay in sync and no segment overruns the next.
Then loudnorm and mux (video stream copied untouched).
"""
import json
import os
import sys

from . import config
from .utils import (ffprobe_duration, final_video, load_manifest, paths,
                    read_json, save_manifest, sh)


def _silence(seconds, path):
    sh(["ffmpeg", "-y", "-f", "lavfi", "-i", f"anullsrc=r={config.OUTPUT_SR}:cl=mono",
        "-t", f"{max(seconds, 0.001):.4f}", "-c:a", "pcm_s16le", path])


def _fade(src, dst, dur, fin, fout, cin, cout):
    """Fade a clip's edges so it doesn't click/cut where it borders silence.
    qsin in = equal-power (no click); exp out = linear-in-dB natural decay (a `tri`
    linear-amplitude out chops the final word). Each fade is capped to <=45% of the
    clip so a short line is never eaten."""
    fin = max(0.0, min(fin, dur * 0.45))
    fout = max(0.0, min(fout, dur * 0.45))
    filt = []
    if fin > 0.003:
        filt.append(f"afade=t=in:curve={cin}:st=0:d={fin:.3f}")
    if fout > 0.003:
        filt.append(f"afade=t=out:curve={cout}:st={max(dur - fout, 0.0):.3f}:d={fout:.3f}")
    if not filt:
        sh(["cp", src, dst])
    else:
        sh(["ffmpeg", "-y", "-i", src, "-af", ",".join(filt), "-c:a", "pcm_s16le", dst])


def _loudnorm(raw, out):
    """Two-pass LINEAR loudnorm: measure, then apply ONE constant gain. Constant gain
    cannot pump gaps, boost the noise floor during silence, or re-amplify onsets/fade
    tails — the exact artifacts single-pass (dynamic) loudnorm caused. Falls back to a
    plain gain + true-peak limiter if loudnorm silently reverts to dynamic."""
    I, TP, LRA = config.TARGET_LUFS, config.TRUE_PEAK, config.LRA
    if not config.LOUDNORM_LINEAR:
        sh(["ffmpeg", "-y", "-i", raw, "-af", f"loudnorm=I={I}:TP={TP}:LRA={LRA}",
            "-ar", str(config.OUTPUT_SR), "-ac", "1", out])
        return
    r1 = sh(["ffmpeg", "-hide_banner", "-i", raw, "-af",
             f"loudnorm=I={I}:TP={TP}:LRA={LRA}:print_format=json", "-f", "null", "-"])
    err = r1.stderr
    m = json.loads(err[err.rfind("{"):err.rfind("}") + 1])
    af = (f"loudnorm=I={I}:TP={TP}:LRA={LRA}:measured_I={m['input_i']}"
          f":measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
          f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}"
          f":linear=true:print_format=summary")
    r2 = sh(["ffmpeg", "-y", "-i", raw, "-af", af,
             "-ar", str(config.OUTPUT_SR), "-ac", "1", out])
    if "Normalization Type: dynamic" in (r2.stderr or ""):
        gain = max(-12.0, min(12.0, I - float(m["input_i"])))
        print(f"[assemble] loudnorm reverted to dynamic; constant gain {gain:+.1f}dB + limiter",
              file=sys.stderr)
        sh(["ffmpeg", "-y", "-i", raw, "-af",
            f"volume={gain:.2f}dB,alimiter=level_in=1:level_out=1:limit=0.794:"
            f"attack=5:release=50:asc=1",
            "-ar", str(config.OUTPUT_SR), "-ac", "1", out])


def assemble(slug):
    p = paths(slug)
    man = load_manifest(slug)
    master = float(man.get("duration") or ffprobe_duration(p["original"]))
    segs = sorted(read_json(p["script_en"])["segments"], key=lambda s: s["start"])

    # Only clips that actually rendered (empty/removed-filler segments are skipped).
    spoken = []
    for seg in segs:
        fit = p["audio"] / f"seg_{seg['id']:02d}_fit.wav"
        if fit.exists():
            spoken.append((seg, fit, ffprobe_duration(fit)))

    pieces, tmp = [], []
    cursor = 0.0
    for k, (seg, fit, dur) in enumerate(spoken):
        i = seg["id"]
        start = float(seg["start"])
        gap_before = start - cursor
        if gap_before > 0.02:
            sp = str(p["audio"] / f"_sil_{i:02d}.wav")
            _silence(gap_before, sp); pieces.append(sp); tmp.append(sp)
        elif gap_before < -0.05:
            print(f"[assemble] WARNING seg {i} overlaps previous by {-gap_before:.2f}s",
                  file=sys.stderr)
        # Silence that will follow this clip (before the next clip, or the tail).
        end = start + dur
        nxt = float(spoken[k + 1][0]["start"]) if k + 1 < len(spoken) else master
        gap_after = nxt - end
        # Edges touching real silence get the full gentle fade; truly contiguous
        # (stitched) joins get only a tiny symmetric micro-fade to kill concat clicks.
        big_in = gap_before >= config.FADE_GAP_MIN
        big_out = gap_after >= config.FADE_GAP_MIN
        fin = config.FADE_IN_S if big_in else config.MICRO_FADE_S
        fout = config.FADE_OUT_S if big_out else config.MICRO_FADE_S
        cin = config.FADE_IN_CURVE if big_in else "qsin"
        cout = config.FADE_OUT_CURVE if big_out else "qsin"
        faded = str(p["audio"] / f"_fade_{i:02d}.wav")
        _fade(str(fit), faded, dur, fin, fout, cin, cout)
        pieces.append(faded); tmp.append(faded)
        cursor = end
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

    _loudnorm(raw, str(p["dub_track"]))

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
