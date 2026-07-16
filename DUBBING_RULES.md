# Definitive dubbing rules — ES → EN (span-fill)

The one hard fact that dictates everything: a faithful English translation of a slow,
near-continuous Spanish narrator is ~30% shorter than the video. Inserting that leftover
time as silence is what makes pauses feel abrupt, breaks the felt sync, and exposes
hanging tones. So the rule is: **fill the original speech spans; put silence only where
the original actually paused.**

## The approach: span-fill, per-sentence anchoring

1. **Segment at the sentence level** from the Scribe transcript; each sentence keeps its
   TRUE start timestamp (`start`) and its ES speech span (`target_duration_seconds` =
   last_word_end − first_word_start).
2. **Anchor every sentence at its true `start`.** No paragraph grouping
   (`GROUP_MAX_SPAN=0`) — grouping plays several sentences from one anchor and drifts the
   later ones off-screen.
3. **Fill the ES span, don't rush and don't drift** (`pipeline/tts_generate.generate`):
   - Pass A at `speed=1.0` → measure natural duration `nat1`.
   - Choose `target`: if `nat1 > window` → compress to `window`; elif `nat1 < span` and
     `span ≤ window` → lengthen to `span`; else keep **natural** (`nat1`). `window` =
     next sentence's start − this start.
   - Bulk stretch via ElevenLabs **native `speed`** (0.82–1.12) — it re-synthesizes a
     slower, natural articulation (with the model's own micro-pauses), unlike the
     tape-drag of atempo. Pass B at that speed.
   - **Residual `atempo`** only, to hit `target`; `a = max(a, nat2/window)` GUARANTEES the
     clip never crosses the next anchor (no overrun, ever). `a < 0.93` → stop lengthening,
     accept a breath gap. `a > 1.12` → flag `TOO_LONG_condense_text` (shorten the line;
     never rush).
4. **Conclusive, non-expectant endings:** pass `previous_text` (≈200 chars of the prior
   line) for onset continuity, **`next_text=None` always** (next_text makes the model
   anticipate more → the rising/hanging tone). `stability=0.5`. Native-slow lands the
   sentence on a low, falling contour.
5. **Smooth silence** only at real breaths (`pipeline/assemble`): anchor + fill gaps with
   digital silence, but bracket every gap ≥0.12 s with an S-curve **`FADE_OUT=0.22` (losi)**
   and **`FADE_IN=0.04` (qsin)**. Loudnorm −16 LUFS. Mux with `-c:v copy` (video untouched).

## Localization rules (the script is written by Claude)
- **Faithful & complete** — translate the verbatim transcript, keep every clause. Do NOT
  condense (condensing = lost content + bigger voids + rush).
- **No vocalized fillers** — drop "um/uh/eh/mmm/¿vale?", stutters, false starts, and
  spoken self-corrections/fumbles.
- **Complete sentences** ending in terminal punctuation (`. ! ?`) — one clip per sentence.
- Keep brand **Enginy** and all UI/product labels in English.

## Config (pipeline/config.py)
`STT_ENGINE=scribe` · `MODEL_ID=eleven_multilingual_v2` · `VOICE_SETTINGS.stability=0.5`,
`style=0` · `NATIVE_SPEED_MIN=0.82`, `NATIVE_SPEED_MAX=1.12` · `ATEMPO_MIN=0.93`,
`HARD_MAX_STRETCH=1.12` · `FADE_IN=0.04/qsin`, `FADE_OUT=0.22/losi`, `FADE_GAP_MIN=0.12` ·
`GROUP_MAX_SPAN=0` (grouping off).

## QA (objective, per run)
- Duration parity: final MP4 == source ±0.15 s; **0 overruns** (hard requirement).
- `fit_report.json`: `inserted-silence` total (lower = better; expect ~20% of a slow
  video), per-clip `native_speed` (watch <0.85), `atempo` (watch >1.12 → trim), `gap_after`.
- Spot-check `TOO_LONG_condense_text` clips → shorten that line, regenerate.

## Residual risk (needs a human ear)
- Very slow sources still leave real breath-point pauses (~20% of runtime) — this is
  faithful to the original's pace; the only way to remove more is dragging (rejected) or
  genuinely richer copy.
- Native `speed` scales non-linearly on very short clips; the `max(a, nat2/window)` clamp
  keeps sync safe, occasionally trimming a short line.
