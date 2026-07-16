"""Stage 3 — Build clean, grouped segments + an English script template.

- Removes Whisper hallucinations (trailing-silence loops, degenerate timings).
- Groups whisper's sub-sentence fragments into natural phrase units, but keeps
  action-pauses (large gaps between fragments) intact.
- Computes each unit's target window = gap to the next unit's start, so generated
  English anchored at each start can never overrun the next unit.
"""
import sys

from . import config
from .utils import load_manifest, paths, save_manifest, read_json, write_json


def _mean_prob(words):
    return sum(w["prob"] for w in words) / len(words) if words else 0.0


def _is_hallucination(seg, prev_text):
    text = seg["text"].strip()
    if not text:
        return True
    dur = seg["end"] - seg["start"]
    words = seg["words"]
    n = len(words)
    if dur < 0.15:                                   # too short to be real speech
        return True
    if n >= 4 and dur > 0 and n / dur > 7.0:         # impossible speaking rate
        return True
    if text == prev_text:                            # repeated loop line
        return True
    if _mean_prob(words) < config.HALLUC_PROB and dur < config.HALLUC_DUR:
        return True
    return False


def _clean(raw_segments):
    kept, prev = [], None
    for s in raw_segments:
        if _is_hallucination(s, prev):
            continue
        kept.append(s)
        prev = s["text"].strip()
    return kept


def _new_group(s):
    return {"start": s["start"], "end": s["end"], "text_es": s["text"].strip(),
            "src_ids": [s["id"]], "words": list(s["words"])}


def _sentence_final(text):
    """True if the ES text already closes a sentence (terminal, not a colon)."""
    return text.rstrip().rstrip('"”\'’)').rstrip().endswith((".", "!", "?"))


def _group(clean_segs):
    """Merge Whisper/Scribe fragments into COMPLETE-SENTENCE units. One TTS call
    per whole sentence makes ElevenLabs land a conclusive falling ending; isolated
    sub-fragments render an expectant/hanging tone. A unit closes when the ES text
    is sentence-final, OR a real topic pause (TOPIC_GAP) intervenes, OR the length
    cap is hit (force-split at the current fragment boundary)."""
    groups, cur = [], None
    for s in clean_segs:
        if cur is None:
            cur = _new_group(s)
            continue
        gap = s["start"] - cur["end"]
        combined = s["end"] - cur["start"]
        close = (_sentence_final(cur["text_es"])
                 or gap >= config.TOPIC_GAP
                 or combined > config.SENT_MAX_DUR)
        if close:
            groups.append(cur)
            cur = _new_group(s)
        else:
            cur["end"] = s["end"]
            cur["text_es"] = (cur["text_es"] + " " + s["text"].strip()).strip()
            cur["src_ids"].append(s["id"])
            cur["words"].extend(s["words"])
    if cur:
        groups.append(cur)
    # fold a dangling short non-final lead-in ("Entonces,") into the next unit
    merged = []
    for g in groups:
        if (merged and (g["start"] - merged[-1]["end"]) < config.TOPIC_GAP
                and (merged[-1]["end"] - merged[-1]["start"]) < config.MIN_UNIT_DUR
                and not _sentence_final(merged[-1]["text_es"])):
            prev = merged.pop()
            g = {"start": prev["start"], "end": g["end"],
                 "text_es": (prev["text_es"] + " " + g["text_es"]).strip(),
                 "src_ids": prev["src_ids"] + g["src_ids"],
                 "words": prev["words"] + g["words"]}
        merged.append(g)
    # Fold a unit whose WINDOW (start -> next unit's start) is too tight to ever hold
    # even a short clip (e.g. a fast tab-label "Personal Information." before the next
    # sentence) forward into that next unit, so the merged clip gets a real window.
    out = []
    for g in merged:
        if out and (g["start"] - out[-1]["start"]) < config.MIN_WINDOW:
            prev = out.pop()
            g = {"start": prev["start"], "end": g["end"],
                 "text_es": (prev["text_es"] + " " + g["text_es"]).strip(),
                 "src_ids": prev["src_ids"] + g["src_ids"],
                 "words": prev["words"] + g["words"]}
        out.append(g)
    return out


def _tone(text, idx, total):
    if idx == 0:
        return "intro"
    if idx == total - 1:
        return "closing"
    if "%" in text or any(ch.isdigit() for ch in text):
        return "data"
    return "explanatory"


def build_segments(slug):
    p = paths(slug)
    man = load_manifest(slug)
    master = float(man.get("duration") or read_json(p["transcript"])["duration"])
    raw = read_json(p["transcript"])["segments"]

    clean = _clean(raw)
    groups = _group(clean)

    units = []
    for i, g in enumerate(groups):
        start = round(g["start"], 3)
        nxt = round(groups[i + 1]["start"], 3) if i + 1 < len(groups) else round(master, 3)
        units.append({
            "id": i,
            "start": start,
            "end": round(g["end"], 3),
            "spoken_es_seconds": round(g["end"] - g["start"], 3),
            "target_duration_seconds": round(max(nxt - start, 0.3), 3),
            "gap_after_seconds": round(max(nxt - g["end"], 0.0), 3),
            "tone": _tone(g["text_es"], i, len(groups)),
            "src_ids": g["src_ids"],
            "text_es": g["text_es"],
        })

    write_json(p["segments"], {"slug": slug, "master_duration": round(master, 3),
                               "units": units})

    template = {
        "slug": slug,
        "voice_id": man.get("voice_id") or config.DEFAULT_VOICE_ID,
        "model_id": config.MODEL_ID,
        "segments": [
            # span-fill pacing: write English sized to word_budget so it FILLS the
            # ES speech span at a comfortable pace (leaving silence only where the
            # presenter actually paused). `window` (gap to next start) is the hard
            # cap enforced in TTS so a clip can never overrun the next anchor.
            {"id": u["id"], "start": u["start"],
             "target_duration_seconds": u["spoken_es_seconds"],
             "window_seconds": u["target_duration_seconds"],
             "word_budget": max(2, round(u["spoken_es_seconds"] * config.WORDS_PER_SEC)),
             "tone": u["tone"], "original_es": u["text_es"],
             "adapted_en_for_dubbing": ""}
            for u in units
        ],
    }
    write_json(p["script_template"], template)
    save_manifest(slug, stage="segments", clean_units=len(units),
                  dropped=len(raw) - len(clean))
    print(f"[segments] raw={len(raw)} clean={len(clean)} units={len(units)} "
          f"(dropped {len(raw) - len(clean)} hallucinated) -> {p['segments']}",
          file=sys.stderr)
    print(f"[segments] English template -> {p['script_template']}", file=sys.stderr)
    return units
