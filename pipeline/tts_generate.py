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
    # previous_text conditions tone/pronunciation continuity; next_text is intentionally
    # never set here (it makes the model hold an expectant, rising pre-pause contour).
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
            f = config.HARD_MAX_STRETCH               # cap; NEVER truncate (would clip a word)
            flag = "TOO_LONG_condense_text"
        elif f > config.MAX_STRETCH:
            flag = "ok_fit_fast_aggressive"
        else:
            flag = "ok_fit_fast"
    elif target > 0 and nat < target:                 # short -> slow to fill the span
        f = max(nat / target, config.MIN_STRETCH)
        flag = "ok_fill_slow" if f < 0.98 else "ok"
        if nat / target < config.MIN_KEEP_RATIO:
            flag = "UNDERFILL_rewrite_longer"         # too little copy for the span -> add words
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

    segs = sorted(script["segments"], key=lambda s: s["start"])
    report = []
    for idx, seg in enumerate(segs):
        i = seg["id"]
        text = seg["adapted_en_for_dubbing"].strip()
        if not text:
            print(f"[generate] seg {i:02d}: empty -> skipped", file=sys.stderr)
            continue
        nxt_start = float(segs[idx + 1]["start"]) if idx + 1 < len(segs) else master
        window = max(nxt_start - float(seg["start"]), 0.3)
        span = float(seg.get("target_duration_seconds", window))
        target = min(config.FILL_FRAC * span, window)   # fill the ES speech span
        # Conclusive endings (fix for expectant tones): pass previous_text for tone /
        # pronunciation continuity, but NEVER next_text — next_text makes the model
        # anticipate more and hold a rising/expectant contour into the pause. Each
        # line is a COMPLETE sentence, so on its own it lands on a falling, final tone.
        prev_text = None
        for j in range(idx - 1, -1, -1):
            pt = segs[j]["adapted_en_for_dubbing"].strip()
            if pt:
                prev_text = pt[-250:]                    # tail of the previous spoken line
                break
        next_text = None

        raw = str(p["audio"] / f"seg_{i:02d}.wav")
        fit = str(p["audio"] / f"seg_{i:02d}_fit.wav")
        _eleven_tts(text, raw, voice, model, settings, api_key, prev_text, next_text)
        factor, fitted, nat, flag = _fit(raw, fit, target, window)
        report.append({"id": i, "target": round(target, 3), "window": round(window, 3),
                       "natural": nat, "atempo": factor, "fitted": fitted,
                       "flag": flag, "text": text})
        print(f"[generate] seg {i:02d} target={target:.2f} win={window:.2f} nat={nat:.2f} "
              f"atempo={factor:.3f} fit={fitted:.2f} -> {flag}", file=sys.stderr)

    write_json(p["fit_report"], report)
    long = [e["id"] for e in report if e["flag"] == "TOO_LONG_condense_text"]
    short = [e["id"] for e in report if e["flag"] == "UNDERFILL_rewrite_longer"]
    save_manifest(slug, stage="generate", voice_id=voice, model_id=model,
                  segments_generated=len(report), too_long=long, too_short=short)
    print(f"[generate] {len(report)} segments. condense: {long or 'none'} | "
          f"underfill (rewrite longer): {short or 'none'}", file=sys.stderr)
    return report
