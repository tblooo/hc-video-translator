"""Stage 4 — Generate English TTS per segment and fit each to its timing.

Uses ElevenLabs `with-timestamps` with:
  - request stitching (previous_text / next_text) so segments flow without tone
    shifts or boundary pops,
  - text normalization ("on") so numbers/percentages read naturally.

Timing ("flow" pacing): each line targets `target_duration_seconds` (defaults to the
original spoken length so the dub breathes like the original). ffmpeg atempo nudges
the natural read toward that target within [MIN_STRETCH, MAX_STRETCH]; a hard cap
keeps a line from ever overrunning the next segment's start.
"""
import base64
import json
import os
import sys
import urllib.request

from . import config
from .utils import (ffprobe_duration, load_env, load_manifest, paths,
                    read_json, save_manifest, sh, write_json)


def _eleven_tts(text, out_wav, voice_id, model_id, settings, api_key,
                prev_text=None, next_text=None):
    url = (f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps"
           f"?output_format={config.TTS_OUTPUT_FORMAT}")
    body = {"text": text, "model_id": model_id, "voice_settings": settings,
            "apply_text_normalization": config.APPLY_TEXT_NORMALIZATION}
    if config.REQUEST_STITCHING:
        if prev_text:
            body["previous_text"] = prev_text
        if next_text:
            body["next_text"] = next_text
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"xi-api-key": api_key,
                                          "Content-Type": "application/json",
                                          "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode())
    raw = base64.b64decode(data["audio_base64"])
    tmp = out_wav + ".pcm"
    with open(tmp, "wb") as f:
        f.write(raw)
    sh(["ffmpeg", "-y", "-f", "s16le", "-ar", "44100", "-ac", "1", "-i", tmp,
        "-ar", str(config.OUTPUT_SR), out_wav])
    os.remove(tmp)
    return data.get("alignment")


def _atempo(in_wav, out_wav, factor):
    sh(["ffmpeg", "-y", "-i", in_wav, "-filter:a", f"atempo={factor:.4f}", out_wav])


def _terminal(text):
    """True if the line ends a sentence (falling, conclusive intonation)."""
    t = text.rstrip().rstrip('"”\'’').rstrip()
    return t.endswith((".", "!", "?", "…"))


def _fit(raw, fit, target, window):
    """Flow fit. Three cases, so short lines breathe like the original and long lines
    never overrun the next segment:
      - nat > window        -> speed up to fit the window (hard-capped; flag if extreme)
      - nat < target        -> slow toward the original spoken length (down to MIN_STRETCH)
      - target <= nat <= win -> leave natural (already fits, no artificial speed change)
    Returns (factor, fitted, natural, flag).
    """
    nat = ffprobe_duration(raw)
    target = min(target, window)                      # never target beyond the window
    flag = "ok"
    must_fit = window > 0 and nat > window
    if must_fit:                                      # would overrun -> speed up (1% headroom)
        f = (nat / window) * 1.01
        if f > config.HARD_MAX_STRETCH:
            f = config.HARD_MAX_STRETCH
            flag = "TOO_LONG_condense_text"
        else:
            flag = "ok_fit_fast"
    elif target > 0 and nat < target:                 # short -> slow to fill (flow)
        f = max(nat / target, config.MIN_STRETCH)
        flag = "ok_fill_slow" if f < 0.98 else "ok"
        if nat / target < config.MIN_KEEP_RATIO:
            flag = "short_add_filler"                 # still short after max slow-down
    else:                                             # fits naturally
        f = 1.0
    # never skip the speed-up when a line would otherwise overrun the next segment
    if abs(f - 1.0) < 0.02 and not must_fit:
        sh(["cp", raw, fit])
        f = 1.0
    else:
        _atempo(raw, fit, f)
    return round(f, 4), round(ffprobe_duration(fit), 3), round(nat, 3), flag


def generate(slug, voice=None, model=None):
    load_env()
    api_key = os.environ.get("ELEVENLABS_API_KEY")
    if not api_key:
        sys.exit("ERROR: ELEVENLABS_API_KEY not set (add it to .env)")

    p = paths(slug)
    man = load_manifest(slug)
    master = float(man.get("duration") or ffprobe_duration(p["original"]))
    script = read_json(p["script_en"])
    voice = voice or script.get("voice_id") or config.DEFAULT_VOICE_ID
    model = model or script.get("model_id") or config.MODEL_ID
    settings = dict(config.VOICE_SETTINGS)

    segs = [s for s in sorted(script["segments"], key=lambda s: s["start"])
            if s["adapted_en_for_dubbing"].strip()]

    # SPAN-FILL: each sentence is anchored at its true start and STRETCHED to fill the
    # original Spanish speech span (target_duration_seconds), so speech sits where the
    # original had speech and silence appears only at real breath points. Bulk slow-down
    # via ElevenLabs native `speed` (natural), residual via atempo; never cross the next
    # anchor (window). next_text=None + native-slow => falling, non-expectant endings.
    report = []
    for idx, seg in enumerate(segs):
        i = seg["id"]
        text = seg["adapted_en_for_dubbing"].strip()
        start = float(seg["start"])
        nxt = float(segs[idx + 1]["start"]) if idx + 1 < len(segs) else master
        window = max(nxt - start, 0.4)
        span = float(seg.get("target_duration_seconds") or window)
        prev_text = (segs[idx - 1]["adapted_en_for_dubbing"].strip()[-200:]
                     if idx > 0 else None)
        raw = str(p["audio"] / f"seg_{i:02d}.wav")
        fit = str(p["audio"] / f"seg_{i:02d}_fit.wav")

        # Pass A @ natural speed -> measure natural duration.
        _eleven_tts(text, raw, voice, model, {**settings, "speed": 1.0}, api_key, prev_text, None)
        nat1 = ffprobe_duration(raw)

        # Target duration: lengthen to the ES speech span if EN is shorter (fill the span);
        # keep NATURAL if it already fits before the next anchor (never rush); only compress
        # if it would otherwise overrun the next anchor.
        if nat1 > window:
            target = window                 # must compress: EN longer than the whole slot
        elif nat1 < span and span <= window:
            target = span                   # room to lengthen up to the ES speech span
        else:
            target = nat1                   # already fits before the next anchor -> keep natural
        # Native speed to move duration toward `target` (speed<1 slows/lengthens, >1 shortens).
        speed = max(config.NATIVE_SPEED_MIN,
                    min(config.NATIVE_SPEED_MAX, nat1 / target if target else 1.0))
        if abs(speed - 1.0) >= 0.01:                   # Pass B @ native speed
            _eleven_tts(text, raw, voice, model, {**settings, "speed": round(speed, 3)},
                        api_key, prev_text, None)
        nat2 = ffprobe_duration(raw)

        # Residual atempo to hit `target`, hard-bounded so it never crosses `window`.
        a = nat2 / target if target else 1.0
        flag = "ok"
        if a < config.ATEMPO_MIN:                      # would over-lengthen -> accept a breath gap
            a, flag = config.ATEMPO_MIN, "ok_gap"
        a = max(a, nat2 / window)                      # GUARANTEE played <= window (never overrun)
        if a > config.HARD_MAX_STRETCH:                # only reachable if EN too long -> trim text
            flag = "TOO_LONG_condense_text"
        if abs(a - 1.0) < 0.01:
            sh(["cp", raw, fit])
        else:
            _atempo(raw, fit, a)
        played = ffprobe_duration(fit)
        report.append({"id": i, "start": round(start, 3), "span": round(span, 3),
                       "window": round(window, 3), "native_speed": round(speed, 3),
                       "atempo": round(a, 3), "played": round(played, 3),
                       "gap_after": round(max(window - played, 0.0), 3), "flag": flag,
                       "text": text})
        print(f"[generate] seg {i:02d} start={start:.1f} span={span:.1f} win={window:.1f} "
              f"nat={nat1:.1f} spd={speed:.2f} atempo={a:.2f} played={played:.1f} "
              f"gap={max(window-played,0):.1f} -> {flag}", file=sys.stderr)

    write_json(p["fit_report"], report)
    write_json(p["audio"] / "clips.json",
               {"clips": [{"id": r["id"], "start": r["start"]} for r in report]})
    long = [r["id"] for r in report if r["flag"] == "TOO_LONG_condense_text"]
    total_gap = round(sum(r["gap_after"] for r in report), 1)
    save_manifest(slug, stage="generate", voice_id=voice, model_id=model,
                  clips=len(report), too_long=long, total_gap_s=total_gap)
    print(f"[generate] {len(report)} clips. inserted-silence≈{total_gap}s. "
          f"condense: {long or 'none'}", file=sys.stderr)
    return report
