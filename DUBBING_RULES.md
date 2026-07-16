# Definitive dubbing rules — ES → EN (span-fill, sentence-anchored)

The one hard fact that dictates everything: a faithful English translation of a slow,
near-continuous Spanish narrator is naturally shorter than the video. If you drop that
leftover time in as **silence after every fragment**, you get exactly the three defects
a reviewer hears:

| Complaint | Root cause | Fix |
|---|---|---|
| **Pauses feel abrupt** | (a) single-pass **dynamic** loudnorm pumps gain across gaps and re-amplifies onsets/fade-tails; (b) ~100 independently-generated fragments = ~100 seams | two-pass **linear** loudnorm (constant gain) + qsin/exp fades + far fewer, sentence-level clips |
| **Voice not synced to video** | English condensed to ~58% of each window → voice races ahead, then dead-airs while the presenter keeps acting (42% silence) | **span-fill**: write faithful English sized to the ES span + calm native speed, so a clip FILLS the span (≈78% speech, silence only at real pauses) |
| **Expectant tone before pauses** | sub-sentence fragments + `next_text` make the model hold a rising, anticipatory contour | one **complete sentence** per TTS call + `next_text=None` always → the model lands a falling, conclusive ending |

## The approach

### 1. Segment at the SENTENCE level (`pipeline/segments.py`)
Merge Scribe fragments into complete-sentence units: keep merging until the ES text is
sentence-final (`. ! ?`), a real topic pause (`TOPIC_GAP=1.2s`) intervenes, or the length
cap (`SENT_MAX_DUR=14s`) is hit. A short non-final lead-in ("Entonces,") folds into the next
unit; a unit whose window can't hold a clip (`MIN_WINDOW=1.6s`, e.g. a fast tab label
"Personal Information." before the next sentence) folds forward into the next unit. Each unit
keeps its TRUE `start`, its ES speech span (`target_duration_seconds`), the window to the next
unit's start (`window_seconds`, a hard cap), and a `word_budget = round(span * WORDS_PER_SEC)`.

### 2. Anchor every sentence at its true `start`
No multi-sentence paragraph grouping — a beat played from one anchor drifts its later
sentences off-screen. Per-sentence anchoring keeps each UI-label mention on the moment the
presenter clicks it, with no cumulative drift.

### 3. Span-fill generation (`pipeline/tts_generate.py`)
- ONE ElevenLabs `with-timestamps` call **per sentence**.
- **Native `speed=0.85`** (VOICE_SETTINGS) — a calm ~155 wpm read that FILLS the span with the
  model's own micro-pauses; far more natural than atempo tape-drag. It is the primary fill lever
  alongside the word budget.
- `target = FILL_FRAC(0.95) * span`, capped by `window`. Residual **atempo** only, within
  `[MIN_STRETCH 0.93, MAX_STRETCH 1.06]`; overrun cap `HARD_MAX_STRETCH 1.12`
  (`a = max(a, nat/window)` GUARANTEES a clip never crosses the next anchor — never truncates).
- **Conclusive, non-expectant endings:** pass `previous_text` (tail of the prior line — tone /
  pronunciation continuity only), **`next_text=None` always**. `stability=0.5`, `style=0`.
- Flags: `TOO_LONG_condense_text` → shorten that line. `UNDERFILL_rewrite_longer` → add real
  words (never pad, never inject fillers; a genuinely slow source may stay a little silent).

### 4. Audio chain (`pipeline/assemble.py`)
- **Fades** on every clip edge that borders silence: `FADE_IN 0.06 (qsin, equal-power, no click)`,
  `FADE_OUT 0.14 (exp, linear-in-dB natural decay — not the amplitude-chop of tri)`. Truly
  contiguous joins get only a 15 ms symmetric micro-fade. Never `acrossfade` (it shortens total
  duration and breaks parity).
- **Two-pass LINEAR loudnorm** (`LOUDNORM_LINEAR=True`): pass 1 measures, pass 2 applies ONE
  constant gain (`I=-16, TP=-1.5, LRA=11`). Constant gain cannot pump gaps, boost the noise floor,
  or re-amplify onsets/fade-tails. Guard: if loudnorm silently reverts to `dynamic`, fall back to
  `volume=<gain>dB, alimiter(limit≈-2dBFS)`.
- Room-tone bed over the digital-silence gaps is available but **off by default** — evaluate by ear
  first; a hiss bed on a clean screencast is often a worse defect than clean silence.
- Mux with `-c:v copy` (video untouched).

## Localization rules (the script is written by Claude)
- **Faithful & complete** — translate every clause; size each line to its `word_budget`. Do NOT
  condense (condensing = lost content + bigger voids + a rushed feel).
- **One complete sentence per unit, ending in terminal punctuation (`. ! ?`).** Never end a unit on
  a comma/colon/dash — that is what produces the expectant tone.
- **No vocalized fillers** — drop "eh/mmm/pues/bueno/digamos/¿vale?/¿no?", stutters, false starts,
  self-corrections. Keep the sentence natural and complete.
- Keep brand **Enginy** and all UI/product labels in English exactly as on screen. Write number
  ranges as words ("1,000 to 2,000", not "1,000–2,000" — the en-dash mis-normalizes).
- Read several `01_source/frames/*.png` first; write `03_script/translation_decisions.md` and show
  it before generating.

## Config (pipeline/config.py) — verified values
`VOICE_SETTINGS`: `speed=0.85, stability=0.5, style=0.0, similarity_boost=0.75` ·
`MODEL_ID=eleven_multilingual_v2` (NOT v3 — no deterministic timestamps / speed) ·
`WORDS_PER_SEC=2.7, FILL_FRAC=0.95` · `MIN_STRETCH=0.93, MAX_STRETCH=1.06, HARD_MAX_STRETCH=1.12` ·
`TOPIC_GAP=1.2, SENT_MAX_DUR=14, MIN_UNIT_DUR=1.2, MIN_WINDOW=1.6` ·
`FADE_IN=0.06/qsin, FADE_OUT=0.14/exp, MICRO_FADE=0.015, FADE_GAP_MIN=0.05` ·
`LOUDNORM_LINEAR=True, TARGET_LUFS=-16, TRUE_PEAK=-1.5, LRA=11`.

## QA (objective, per run)
- Duration parity: final MP4 == source ±0.15 s; **0 overruns >50 ms** (hard requirement).
- `fit_report.json`: `TOO_LONG_condense_text` → shorten the line; watch `UNDERFILL_rewrite_longer`.
- Spot-measure: **speech ≈ 75–80%** of runtime (was 58%); loudnorm summary must NOT say
  `Normalization Type: dynamic`; final track ≈ −16 LUFS / −1.5 dBTP.
- The only true judge is a human ear — audition `04_audio/dub_track.wav` via the ElevenLabs MCP
  `play_audio` before publishing.

## Calibration
Barry's natural rate ≈ **3.20 wps @ speed 1.0** (measured from a real run's `fit_report.json`:
`words / natural`). At `speed=0.85` that is ≈ 2.72 wps, so `word_budget = round(span * 2.7)` lands
`nat ≈ span` with atempo ≈ 1.0 (no stacking). Re-measure per voice before trusting the budget.
