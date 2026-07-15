"""Stage 2 — Transcribe source audio with word-level timestamps.

Two engines:
  - "scribe"  (default): ElevenLabs Scribe v2 — verbatim (keeps fillers/hesitations),
    keyterm-biased (product names), word timestamps. Best for mirroring the original's
    natural flow.
  - "whisper" (fallback): local mlx-whisper large-v3-turbo.

Both write 02_analysis/transcript_es.json in one schema so downstream stages match.
"""
import os
import sys

from . import config
from .utils import load_env, load_manifest, paths, save_manifest, write_json


def _segments_from_words(words, split_gap):
    """Group a flat word list into sentence-ish segments on punctuation or gaps."""
    segments, cur = [], None
    for w in words:
        if cur is None:
            cur = {"start": w["start"], "end": w["end"], "words": [w]}
        else:
            gap = w["start"] - cur["end"]
            prev_final = cur["words"][-1]["word"].rstrip().endswith((".", "!", "?"))
            if gap > split_gap or prev_final:
                segments.append(cur)
                cur = {"start": w["start"], "end": w["end"], "words": [w]}
            else:
                cur["end"] = w["end"]
                cur["words"].append(w)
    if cur:
        segments.append(cur)
    out = []
    for i, s in enumerate(segments):
        out.append({
            "id": i,
            "start": round(s["start"], 3),
            "end": round(s["end"], 3),
            "text": "".join(w["word"] for w in s["words"]).strip(),
            "words": s["words"],
        })
    return out


def _scribe(slug, lang):
    from elevenlabs import ElevenLabs
    load_env()
    api_key = os.environ.get("ELEVENLABS_API_KEY")
    if not api_key:
        sys.exit("ERROR: ELEVENLABS_API_KEY not set (add it to .env)")
    p = paths(slug)
    client = ElevenLabs(api_key=api_key)
    # ISO 639-3 for Scribe (es -> spa); default to spa when unset.
    code = {"es": "spa", "en": "eng"}.get(lang or config.SRC_LANG, lang)
    print(f"[transcribe:scribe] {p['source_audio']} (lang={code}, verbatim={not config.NO_VERBATIM})",
          file=sys.stderr)
    with open(p["source_audio"], "rb") as f:
        res = client.speech_to_text.convert(
            file=f, model_id=config.SCRIBE_MODEL, language_code=code,
            timestamps_granularity="word", tag_audio_events=True,
            no_verbatim=config.NO_VERBATIM, keyterms=config.KEYTERMS)

    words = []
    for w in (res.words or []):
        wtype = getattr(w, "type", "word")
        if wtype != "word":            # skip spacing / audio_event tokens
            continue
        txt = w.text
        words.append({"word": (" " + txt.strip()) if not txt.startswith(" ") else txt,
                      "start": round(float(w.start), 3), "end": round(float(w.end), 3),
                      "prob": 1.0})
    segments = _segments_from_words(words, config.SEG_SPLIT_GAP)
    out = {"language": getattr(res, "language_code", code),
           "engine": "scribe_v2",
           "duration": round(segments[-1]["end"], 3) if segments else 0,
           "full_text": (res.text or "").strip(), "segments": segments}
    write_json(p["transcript"], out)
    save_manifest(slug, stage="transcribe", stt_engine="scribe_v2",
                  raw_segments=len(segments))
    print(f"[transcribe:scribe] {len(words)} words -> {len(segments)} segments", file=sys.stderr)
    return out


def _whisper(slug, model, lang):
    import mlx_whisper
    p = paths(slug)
    man = load_manifest(slug)
    model = model or config.WHISPER_MODEL
    lang = lang or man.get("src_lang") or config.SRC_LANG
    print(f"[transcribe:whisper] {p['source_audio']} :: {model} (lang={lang})", file=sys.stderr)
    result = mlx_whisper.transcribe(
        str(p["source_audio"]), path_or_hf_repo=model, language=lang,
        word_timestamps=True, condition_on_previous_text=True, temperature=0.0)
    segments = []
    for seg in result.get("segments", []):
        segments.append({
            "id": seg.get("id"), "start": round(seg["start"], 3), "end": round(seg["end"], 3),
            "text": seg["text"].strip(),
            "words": [{"word": w["word"], "start": round(w["start"], 3),
                       "end": round(w["end"], 3), "prob": round(w.get("probability", 0), 3)}
                      for w in seg.get("words", [])]})
    out = {"language": result.get("language"), "engine": "whisper",
           "duration": round(segments[-1]["end"], 3) if segments else 0,
           "full_text": result.get("text", "").strip(), "segments": segments}
    write_json(p["transcript"], out)
    save_manifest(slug, stage="transcribe", stt_engine="whisper", raw_segments=len(segments))
    print(f"[transcribe:whisper] {len(segments)} segments", file=sys.stderr)
    return out


def transcribe(slug, engine=None, model=None, lang=None):
    engine = engine or config.STT_ENGINE
    man = load_manifest(slug)
    lang = lang or man.get("src_lang") or config.SRC_LANG
    if engine == "scribe":
        return _scribe(slug, lang)
    return _whisper(slug, model, lang)
