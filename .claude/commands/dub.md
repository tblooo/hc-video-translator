---
description: Dub a Spanish Loom video into professional English with ElevenLabs
argument-hint: <loom_url> [voice_id]
---

You are a senior audiovisual localization engineer. Produce a broadcast-quality
**English dub** of a Spanish Loom video so an English viewer feels it was recorded
natively in English: audio synced to on-screen actions, intentional-feeling pauses,
natural (not literal) help-center English, and a consistent voice.

Inputs from `$ARGUMENTS`: first token = Loom URL (required); second token = ElevenLabs
voice_id (optional; default is `DEFAULT_VOICE_ID` in `pipeline/config.py`, "Barry").

Run everything from the repo root. Execute the stages in order, checking output each
time. Do NOT skip the human localization step — that is where quality comes from.

1. **Ingest**: `python -m pipeline.run ingest "<url>" [--voice <id>] [--category BLOCK]`
   → prints the `<slug>`, which is **`CATEGORY/video-slug`** (the block folder is
   auto-derived from the title prefix, e.g. "Credits - …" → `CREDITS/credits-…`; override
   with `--category`). Creates `runs/<slug>/` with video, audio, frames, manifest. **Use
   that exact printed slug (with the category prefix) for every later stage.** If yt-dlp
   fails (private/blocked), stop and ask the user for a file export.

2. **Transcribe**: `python -m pipeline.run transcribe <slug>`
   → `02_analysis/transcript_es.json` (word timestamps).

3. **Segments**: `python -m pipeline.run segments <slug>`
   → cleaned `02_analysis/segments.json` + `03_script/script_en.template.json`.

4. **Localize (you do this)**:
   - Read several `01_source/frames/frame_*.png` to learn the on-screen UI, and read
     `segments.json`. Identify product/UI terms that MUST stay in English and the
     brand **Enginy** (Whisper may mishear it as "Ngini").
   - Copy the template to `03_script/script_en.json` and fill every
     `adapted_en_for_dubbing`: natural, concise help-center English that fits each
     `target_duration_seconds`. Condense Spanish redundancy; don't pad short lines;
     keep numbers and UI labels accurate.
   - **Minimal fillers (user preference):** REMOVE vocalized pauses / hesitations — do
     NOT reproduce "um", "uh", "hmm", "eh", drawls, or false starts, even when the
     Scribe transcript captures them. Keep clean, fluent English. Only in a rare case
     where a tiny beat is genuinely needed for sync is a single short one acceptable;
     prefer a real silent pause (segment gap) over a vocalized filler.
   - **Conclusive endings (no expectant tone):** write each clip as a COMPLETE sentence
     ending in terminal punctuation (. ! ?), so the pause after it sounds like a natural
     breathe / move-to-the-next-thing, not like the speaker is about to keep talking.
     Leave a clip ending mid-sentence (comma / dash) ONLY when it flows straight into the
     next clip with no real gap — the generator stitches those and leaves the rest
     standalone. Aim for natural, crisp pace; let honest silence sit at topic boundaries.
   - Write `03_script/translation_decisions.md` (term → decision) and **show it to
     the user** before generating audio.

5. **Generate**: `python -m pipeline.run generate <slug> [--voice <id>]`
   → per-segment TTS + timing fit. If any segment is flagged `TOO_LONG_condense_text`
   in `04_audio/fit_report.json`, shorten that English line and re-run generate.

6. **Assemble**: `python -m pipeline.run assemble <slug>`
   → `runs/<slug>/05_final/<slug>_en.mp4` (video copied untouched, English audio).

7. **QA**: `python -m pipeline.run qa <slug>` — must be `PASS` (duration parity, no
   overruns, video+audio streams). Fix flagged lines, re-run 5–6, re-QA. Optionally
   audition `04_audio/dub_track.wav` via the ElevenLabs MCP `play_audio`.

Deliver: the final MP4 path, the timestamped English script, the decisions table,
and a short QA summary (with any lines that needed condensing or manual review).
