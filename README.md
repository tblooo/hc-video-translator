# HC Video Translator — Spanish → English AI dubbing (ElevenLabs)

Turn a Spanish Help-Center Loom recording into a **professional English dub** where the
video stays in sync with the on-screen actions, product/UI terms stay in English, and the
narration sounds like it was recorded natively in English. Built to run **many** videos
over time from inside [Claude Code](https://claude.com/claude-code) via a `/dub` command.

> Designed around Enginy's Help Center, but works for any Spanish screen-recording.

---

## The flow

A **segment pipeline** (chosen over ElevenLabs' automatic Dubbing API so we can force a
*specific* voice and keep editorial control of product terms):

```
ingest → transcribe → segments → [localize] → generate → assemble → qa
```

| Stage | What it does |
|-------|--------------|
| **ingest** | `yt-dlp` downloads the Loom video; `ffmpeg` extracts audio + 1-fps frames; writes a `manifest.json`. Auto-files the run under its block folder (`CREDITS/`, `INBOX/`, …) from the title prefix. |
| **transcribe** | ElevenLabs **Scribe v2** (verbatim, keyterm-biased) → word-level timestamps. Falls back to local `mlx-whisper`. |
| **segments** | Removes transcription hallucinations, groups fragments into phrase units, computes each unit's time window. |
| **localize** | **Done by Claude (human-in-the-loop)** — the English script is written for quality, keeping brand **Enginy** and UI labels in English. This is where the quality comes from. |
| **generate** | Per-segment ElevenLabs TTS (`with-timestamps`) + `ffmpeg atempo` micro-fit so each line fits its window. |
| **assemble** | Anchors each clip to the original timeline, loudness-normalizes, and muxes the English audio into the video (video stream copied untouched). |
| **qa** | Checks duration parity, per-segment overruns, and output streams. |

**Delivery style (tuned to preference):**
- Natural, crisp pace — clips play near their natural speed; pauses are real silence.
- **Almost no vocalized fillers** ("um/uh") — removed even when the source has them.
- **Conclusive endings** — each clip is a full sentence, so pauses sound like a breath /
  moving to the next thing, not like the speaker is about to continue.

---

## Prerequisites

- **macOS with Apple Silicon** recommended (the Whisper fallback uses `mlx-whisper`).
- **Python 3.10+**
- **Claude Code** (for the `/dub` command; the CLI stages also run standalone).
- System tools: **ffmpeg**, **ffprobe**, **yt-dlp**
  ```bash
  brew install ffmpeg yt-dlp
  ```
- An **ElevenLabs API key** (Creator/Pro tier — the `pcm_44100` output format needs Pro).

## Install

```bash
git clone https://github.com/tblooo/hc-video-translator.git
cd hc-video-translator
python3 -m pip install -r requirements.txt        # elevenlabs SDK (+ mlx-whisper fallback)
printf 'ELEVENLABS_API_KEY=sk_your_key_here\n' > .env
```

`.env` is git-ignored — your key never leaves your machine.

Optional (reference material only; the pipeline uses the ElevenLabs SDK directly):
```bash
npx skills add elevenlabs/skills
```

---

## Usage

### In Claude Code (recommended)

The repo ships a project command at `.claude/commands/dub.md`. Just run:

```
/dub https://www.loom.com/share/<id>
/dub https://www.loom.com/share/<id> <voice_id>     # override the voice
```

Claude runs ingest → transcribe → segments, **writes the English script itself**
(reading the frames so UI terms match), then generate → assemble → qa, and hands you the
final MP4 + a QA summary. Because the localization step is done by Claude, you get
help-center-quality English rather than a raw machine translation.

### From the CLI (standalone / any editor)

Run the stages yourself from the repo root. Note the printed slug is
`CATEGORY/video-slug` — use it verbatim in later stages:

```bash
python -m pipeline.run ingest "https://www.loom.com/share/<id>"   # -> e.g. CREDITS/credits-xyz
python -m pipeline.run transcribe CREDITS/credits-xyz
python -m pipeline.run segments   CREDITS/credits-xyz
# copy 03_script/script_en.template.json -> script_en.json and fill adapted_en_for_dubbing
python -m pipeline.run generate   CREDITS/credits-xyz
python -m pipeline.run assemble   CREDITS/credits-xyz
python -m pipeline.run qa         CREDITS/credits-xyz
```

Output: `runs/CREDITS/credits-xyz/05_final/credits-xyz_en.mp4`.

---

## Starting a fresh session

Everything needed to resume is in the repo — a new Claude Code session can just:
1. `cd` into the repo and make sure `.env` has `ELEVENLABS_API_KEY`.
2. Run `/dub <loom_url>` (or the CLI stages above).

The `/dub` command file and `pipeline/config.py` carry all the conventions (default voice,
Scribe STT, minimal fillers, conclusive endings, category auto-filing), so behavior is
consistent across sessions and machines.

---

## Configuration

Defaults live in [`pipeline/config.py`](pipeline/config.py):

| Setting | Default | Notes |
|---|---|---|
| `DEFAULT_VOICE_ID` | `iTdwTswTQ3jxfWoMVywX` ("Barry") | override per run with `--voice` |
| `MODEL_ID` | `eleven_multilingual_v2` | `eleven_flash_v2_5` = cheaper/faster |
| `STT_ENGINE` | `scribe` | `whisper` = offline fallback |
| `KEYTERMS` | Enginy product terms | bias STT so names aren't misheard |
| `MIN_STRETCH` / `MAX_STRETCH` | 0.97 / 1.12 | timing-fit bounds |
| `SRC_LANG` / `TGT_LANG` | `es` / `en` | |

---

## Repo layout

```
pipeline/            reusable stage modules + run.py (stage CLI)
  config.py utils.py ingest.py transcribe.py segments.py
  tts_generate.py assemble.py qa_check.py
.claude/commands/dub.md   the /dub slash command
runs/<CATEGORY>/<slug>/    one folder per video (git-ignored content)
  01_source/  original.mp4, audio, frames/
  02_analysis/ transcript_es.json, segments.json
  03_script/  script_en.json, translation_decisions.md
  04_audio/   per-segment audio + dub_track.wav
  05_final/   <slug>_en.mp4, qa_report.md
```

`runs/` content (videos, audio, transcripts) is git-ignored; only the empty block-folder
skeleton is tracked.

---

## Notes & limits

- **Human-in-the-loop by design.** The English is written by Claude each run — that's the
  quality lever. There is no fully-unattended batch mode.
- **Loom access** relies on `yt-dlp`'s Loom extractor; private/blocked URLs need a manual
  file export.
- **Cost:** ElevenLabs bills per character (a few thousand chars per video) + Scribe STT.
- **Verify brand pronunciation** ("Enginy") by ear on the first run of a new voice.
