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
| **ingest** | `yt-dlp` downloads the Loom video; `ffmpeg` extracts audio + 1-fps frames; writes a `manifest.json`. Files the run under a **destination directory** you choose (`--category CREDITS`, or nested `START_HERE/GUIDE1`), else auto-derives the block from the title prefix. |
| **transcribe** | ElevenLabs **Scribe v2** (verbatim, keyterm-biased) → word-level timestamps. Falls back to local `mlx-whisper`. |
| **segments** | Removes transcription hallucinations and groups fragments into **complete-sentence units** (one TTS call per sentence = conclusive endings), each anchored at its true start with a hard time window. |
| **localize** | **Done by Claude (human-in-the-loop)** — a **faithful, complete** English script sized to each unit's word budget (span-fill, *not* condensed), keeping brand **Enginy** and UI labels in English. This is where the quality comes from. |
| **generate** | One ElevenLabs TTS call (`with-timestamps`) **per sentence** at calm native `speed` so the line **fills its span**; `previous_text` for continuity, `next_text=None` for a conclusive ending; tiny residual `atempo` only, capped so a clip never overruns the next anchor. |
| **assemble** | Anchors each clip to the original timeline, fades edges (qsin in / exp out), applies **two-pass LINEAR loudnorm** (constant gain — no pumping), and muxes the English audio into the video (video stream copied untouched). |
| **qa** | Checks duration parity, per-segment overruns (>50 ms), and output streams. |

**Delivery style — see [`DUBBING_RULES.md`](DUBBING_RULES.md) for the full rationale:**
- **Span-fill, synced** — English is written to *fill* the span the presenter was talking
  (≈75–80% speech), so the voice tracks the on-screen actions and silence sits only where
  the presenter actually paused — not scattered after every fragment.
- **No abrupt pauses** — linear loudnorm + curved fades; no gain pumping, no hard cuts.
- **No vocalized fillers** ("um/uh/eh") — removed even when the source has them.
- **Conclusive endings** — each clip is a complete sentence generated with `next_text=None`,
  so it lands on a falling tone; pauses read as a breath, not an expectant hang.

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
/dub <loom_url>                          # auto-files under a block from the title
/dub <loom_url> CREDITS                  # save the run under runs/CREDITS/
/dub <loom_url> START_HERE/GUIDE1        # nested directory: runs/START_HERE/GUIDE1/
/dub <loom_url> CREDITS <voice_id>       # also override the ElevenLabs voice
```

**Choosing where the run is saved:** the second argument is the destination directory —
the Help-Center block/section this video belongs to. It can be a single folder (`CREDITS`)
or a nested path (`START_HERE/GUIDE1`); it's normalized to `UPPERCASE_UNDERSCORE` segments,
so `credits` and `start_here/guide1` work too. The run lands in
`runs/<directory>/<video-slug>/`. Omit it to auto-derive the block from the title prefix.

Claude runs ingest → transcribe → segments, **writes the English script itself**
(reading the frames so UI terms match), then generate → assemble → qa, and hands you the
final MP4 + a QA summary. Because the localization step is done by Claude, you get
help-center-quality English rather than a raw machine translation.

### From the CLI (standalone / any editor)

Run the stages yourself from the repo root. Choose the destination directory with
`--category` (accepts a nested path). The printed slug is `<DIRECTORY>/video-slug` — use it
verbatim in later stages:

```bash
python -m pipeline.run ingest "https://www.loom.com/share/<id>" --category START_HERE/GUIDE1
#   -> prints e.g. START_HERE/GUIDE1/guide-1-intro
python -m pipeline.run transcribe START_HERE/GUIDE1/guide-1-intro
python -m pipeline.run segments   START_HERE/GUIDE1/guide-1-intro
# copy 03_script/script_en.template.json -> script_en.json and fill adapted_en_for_dubbing
#   (faithful & complete, one sentence per unit, sized to each unit's word_budget)
python -m pipeline.run generate   START_HERE/GUIDE1/guide-1-intro
python -m pipeline.run assemble   START_HERE/GUIDE1/guide-1-intro
python -m pipeline.run qa         START_HERE/GUIDE1/guide-1-intro
```

Output: `runs/START_HERE/GUIDE1/guide-1-intro/05_final/guide-1-intro_en.mp4`.

---

## Starting a fresh session

Everything needed to resume is in the repo — a new Claude Code session can just:
1. `cd` into the repo and make sure `.env` has `ELEVENLABS_API_KEY`.
2. Run `/dub <loom_url> [directory]` (or the CLI stages above).

[`DUBBING_RULES.md`](DUBBING_RULES.md) (the definitive design + verified values), the
`/dub` command file, and `pipeline/config.py` carry all the conventions — default voice,
Scribe STT, span-fill / sentence anchoring, `next_text=None`, linear loudnorm, and how the
destination directory is chosen — so behavior is consistent across sessions and machines.

---

## Configuration

Defaults live in [`pipeline/config.py`](pipeline/config.py) (rationale in
[`DUBBING_RULES.md`](DUBBING_RULES.md)):

| Setting | Default | Notes |
|---|---|---|
| `DEFAULT_VOICE_ID` | `iTdwTswTQ3jxfWoMVywX` ("Barry") | override per run with `--voice` |
| `MODEL_ID` | `eleven_multilingual_v2` | needs deterministic `with-timestamps` + `speed` (not v3) |
| `VOICE_SETTINGS.speed` | `0.85` | calm native pace so a sentence fills its span |
| `STT_ENGINE` | `scribe` | `whisper` = offline fallback |
| `KEYTERMS` | Enginy product terms | bias STT so names aren't misheard |
| `WORDS_PER_SEC` / `FILL_FRAC` | `2.7` / `0.95` | authoring word budget = `round(span × 2.7)` |
| `MIN_STRETCH` / `MAX_STRETCH` / `HARD_MAX_STRETCH` | 0.93 / 1.06 / 1.12 | residual timing-fit bounds |
| `TOPIC_GAP` / `SENT_MAX_DUR` / `MIN_WINDOW` | 1.2 / 14 / 1.6 s | sentence-unit grouping |
| `LOUDNORM_LINEAR` | `True` | two-pass constant-gain (no pumping) |
| `FADE_IN` / `FADE_OUT` | 0.06 qsin / 0.14 exp | smooth pause edges |
| `SRC_LANG` / `TGT_LANG` | `es` / `en` | |

---

## Repo layout

```
DUBBING_RULES.md          the definitive design + verified config values
pipeline/            reusable stage modules + run.py (stage CLI)
  config.py utils.py ingest.py transcribe.py segments.py
  tts_generate.py assemble.py qa_check.py
.claude/commands/dub.md   the /dub slash command
runs/<DIRECTORY>/<slug>/   one folder per video (git-ignored content)
  01_source/  original.mp4, audio, frames/
  02_analysis/ transcript_es.json, segments.json
  03_script/  script_en.json, script_en.timestamped.md, translation_decisions.md
  04_audio/   per-segment audio + dub_track.wav + fit_report.json
  05_final/   <slug>_en.mp4, qa_metrics.json
```

`<DIRECTORY>` may be nested (`START_HERE/GUIDE1/…`). `runs/` content (videos, audio,
transcripts) is git-ignored; only the empty block-folder skeleton is tracked.

---

## Notes & limits

- **Human-in-the-loop by design.** The English is written by Claude each run — that's the
  quality lever. There is no fully-unattended batch mode.
- **Loom access** relies on `yt-dlp`'s Loom extractor; private/blocked URLs need a manual
  file export.
- **Cost:** ElevenLabs bills per character (a few thousand chars per video) + Scribe STT.
- **Verify brand pronunciation** ("Enginy") by ear on the first run of a new voice.
