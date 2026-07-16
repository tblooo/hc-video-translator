---
description: Dub a Spanish Loom video into professional English with ElevenLabs
argument-hint: <loom_url> [directory] [voice_id]
---

You are a senior audiovisual localization engineer. Produce a broadcast-quality
**English dub** of a Spanish Loom video so an English viewer feels it was recorded
natively in English: audio synced to on-screen actions, intentional-feeling pauses,
natural (not literal) help-center English, and a consistent voice.

**Read `DUBBING_RULES.md` first — it is the definitive design (span-fill, sentence-
anchored, next_text=None, linear loudnorm). This command is the operational checklist;
the rules doc explains WHY each step is the way it is.**

Inputs from `$ARGUMENTS` — order is URL, then optionally a destination directory, then
optionally a voice:
- **Loom URL** (required) — the first token.
- **Destination directory** (optional) — the Help-Center block/section the run is saved
  under, e.g. `CREDITS` or a nested `START_HERE/GUIDE1`. Pass it verbatim to ingest as
  `--category "<dir>"`; the run then lands in `runs/<dir>/<video-slug>/`. A token is the
  directory when it looks like a section label (contains `/`, or is a block name) rather
  than a voice id. If omitted, the block is auto-derived from the video's title prefix.
- **ElevenLabs voice_id** (optional) — a ~20-char alphanumeric id (e.g.
  `iTdwTswTQ3jxfWoMVywX`); pass as `--voice <id>`. Default is `DEFAULT_VOICE_ID` ("Barry").

Run everything from the repo root. Execute the stages in order, checking output each
time. Do NOT skip the human localization step — that is where quality comes from.

1. **Ingest**: `python -m pipeline.run ingest "<url>" [--category "<DIR>"] [--voice <id>]`
   → prints the `<slug>` = **`<DIR>/video-slug`** (e.g. `CREDITS/…`, or nested
   `START_HERE/GUIDE1/…`). `--category` accepts a nested path and is normalized to
   UPPERCASE_UNDERSCORE segments (`credits` → `CREDITS`, `start_here/guide1` →
   `START_HERE/GUIDE1`, path-traversal stripped). Without it, the block is auto-derived
   from the title prefix. Creates `runs/<slug>/` with video, audio, frames, manifest.
   **Use that exact printed slug (with the directory prefix) for every later stage.** If
   yt-dlp fails (private/blocked), stop and ask the user for a file export.

2. **Transcribe**: `python -m pipeline.run transcribe <slug>`
   → `02_analysis/transcript_es.json` (word timestamps).

3. **Segments**: `python -m pipeline.run segments <slug>`
   → cleaned `02_analysis/segments.json` + `03_script/script_en.template.json`.

4. **Localize (you do this)**:
   - Read several `01_source/frames/frame_*.png` to learn the on-screen UI, and read
     `segments.json`. Identify product/UI terms that MUST stay in English and the
     brand **Enginy** (Whisper may mishear it as "Ngini").
   - Copy the template to `03_script/script_en.json` and fill every
     `adapted_en_for_dubbing`. **Span-fill, do NOT condense:** write a FAITHFUL, complete
     translation of each unit sized to its `word_budget` (≈ the ES speech span). Condensing
     is what leaves the voids and the rushed feel — write enough words to FILL the span at a
     calm pace. Keep numbers and UI labels accurate; write number ranges as words
     ("1,000 to 2,000").
   - **One COMPLETE sentence per unit, ending in terminal punctuation (. ! ?).** Never end a
     unit on a comma / colon / dash — a standalone clip that doesn't close a sentence is what
     produces the expectant tone. (Generation uses `next_text=None` always, so each unit must
     stand on its own and land conclusively.)
   - **No vocalized fillers:** REMOVE "um / uh / eh / mmm / pues / bueno / digamos / ¿vale? /
     ¿no?", stutters, false starts, and self-corrections — but keep the sentence natural and
     complete, not clipped.
   - Silence lives only where the presenter actually paused (between sentence units); you fill
     the speech, the pipeline keeps the gaps. Target ≈ 75–80% speech.
   - Write `03_script/translation_decisions.md` (term → decision) and **show it to
     the user** before generating audio.

5. **Generate**: `python -m pipeline.run generate <slug> [--voice <id>]`
   → per-sentence TTS (native speed span-fill) + timing fit. If a segment is flagged
   `TOO_LONG_condense_text` in `04_audio/fit_report.json`, shorten that line;
   `UNDERFILL_rewrite_longer` means add real words (never pad). Re-run generate.

6. **Assemble**: `python -m pipeline.run assemble <slug>`
   → `runs/<slug>/05_final/<slug>_en.mp4` (video copied untouched; qsin/exp fades +
   two-pass LINEAR loudnorm). If assemble prints "loudnorm reverted to dynamic", the
   line is hot — investigate before shipping.

7. **QA**: `python -m pipeline.run qa <slug>` — must be `PASS` (duration parity, no
   overruns, video+audio streams). Spot-check: speech ≈ 75–80% of runtime, final track
   ≈ −16 LUFS / −1.5 dBTP. Fix flagged lines, re-run 5–6, re-QA. **Audition
   `04_audio/dub_track.wav` via the ElevenLabs MCP `play_audio` — the human ear is the
   only true judge of pauses / tone / sync.**

Deliver: the final MP4 path, the timestamped English script, the decisions table,
and a short QA summary (with any lines that needed condensing or manual review).
