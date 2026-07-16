"""Central configuration for the ES->EN dubbing pipeline.

Defaults let future runs need only a URL. Override per run via run.py flags.
"""
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RUNS_DIR = REPO_ROOT / "runs"
ENV_FILE = REPO_ROOT / ".env"

# --- Voice / model ---------------------------------------------------------
DEFAULT_VOICE_ID = "iTdwTswTQ3jxfWoMVywX"       # "Barry - Customer Support" (en-US)
MODEL_ID = "eleven_multilingual_v2"              # quality default; flash_v2_5 = cheaper/faster
SRC_LANG = "es"
TGT_LANG = "en"

# --- Speech-to-text --------------------------------------------------------
STT_ENGINE = "scribe"                              # "scribe" (ElevenLabs) or "whisper"
SCRIBE_MODEL = "scribe_v2"                          # verbatim by default -> keeps fillers
WHISPER_MODEL = "mlx-community/whisper-large-v3-turbo"   # local fallback engine
# Bias STT toward Enginy product terms so they aren't misheard (e.g. "Ngini").
KEYTERMS = ["Enginy", "Enrichment", "Integrations", "Credits", "Campaigns",
            "AI Finder", "Playbook", "Blocklist", "API"]
SEG_SPLIT_GAP = 0.7                                # split scribe words into segments on gaps > this
# Keep fillers/hesitations ("eh", "mmm", false starts) so the dub can mirror them.
NO_VERBATIM = False

# --- ElevenLabs voice settings (natural, stable narration) -----------------
VOICE_SETTINGS = {
    "stability": 0.5,        # keep 0.5 — higher flattens prosody; beats/sentences fix cadence
    "similarity_boost": 0.75,
    "style": 0.0,            # any >0 adds instability/flourish; keep 0 for HC narration
    "use_speaker_boost": True,
    "speed": 0.85,           # calm ~155wpm source-level pace so a sentence FILLS its span
}                            # (was 1.0 + atempo-drag; native speed re-articulates naturally)
# ElevenLabs returns headerless PCM for this format: 44.1kHz 16-bit mono.
TTS_OUTPUT_FORMAT = "pcm_44100"

# --- Timing / assembly -----------------------------------------------------
OUTPUT_SR = 48000
TARGET_LUFS = -16.0
TRUE_PEAK = -1.5
LRA = 11.0

# --- Span-fill timing ------------------------------------------------------
# The dub sounds synced + un-choppy only when each spoken clip FILLS the span
# the presenter was actually talking, leaving silence ONLY where they paused.
# Lever 1 (dominant): write English sized to the span (see WORDS_PER_SEC budget
# in the script template). Lever 2: native voice speed (VOICE_SETTINGS.speed).
# Lever 3 (residual only): tiny atempo to land exactly on target.
FILL_FRAC = 0.95         # fill this fraction of the ES speech span (rest = honest pause)
WORDS_PER_SEC = 2.7      # authoring word budget = round(span * this); tuned to Barry@0.90
MIN_STRETCH = 0.93       # residual slow-down floor (accept a breath gap rather than drag)
MAX_STRETCH = 1.06       # imperceptible speed-up ceiling for a slightly-long line
HARD_MAX_STRETCH = 1.12  # last resort before flagging TOO_LONG (never chipmunk / never truncate)
MIN_KEEP_RATIO = 0.85    # fitted below this fraction of target -> flag UNDERFILL (rewrite longer)

# --- Assembly / pause smoothing -------------------------------------------
# Fades where a clip borders real silence: qsin in (equal-power, no click),
# exp out (linear-in-dB decay = natural tail, not the amplitude-chop of `tri`).
# Contiguous joins get only a tiny symmetric micro-fade to kill concat clicks.
FADE_IN_S = 0.06
FADE_OUT_S = 0.14
FADE_GAP_MIN = 0.05      # only fade an edge if the adjacent silence is >= this (s)
FADE_IN_CURVE = "qsin"
FADE_OUT_CURVE = "exp"
MICRO_FADE_S = 0.015     # symmetric fade on truly contiguous (stitched) joins
LOUDNORM_LINEAR = True   # two-pass measured+linear loudnorm (constant gain, no pumping)
APPLY_TEXT_NORMALIZATION = "on"   # read numbers/percentages/dates as natural speech

# --- Frames ----------------------------------------------------------------
FRAME_FPS = 1            # 1 frame/sec is enough to read on-screen UI text

# --- Segment cleaning / sentence grouping ---------------------------------
HALLUC_PROB = 0.40       # mean word probability below this ...
HALLUC_DUR = 0.35        # ... AND segment duration below this  => drop as hallucination
# Group Whisper/Scribe fragments into COMPLETE SENTENCES (one TTS call per
# sentence -> the model lands a conclusive falling ending, unlike sub-fragments
# which render an expectant/hanging tone). Merge until the ES text is
# sentence-final, or a real topic pause (TOPIC_GAP), or the length cap.
TOPIC_GAP = 1.20         # a pause >= this ends the sentence-unit even mid-clause
SENT_MAX_DUR = 14.0      # hard cap; force-split snaps to a fragment boundary
MIN_UNIT_DUR = 1.2       # merge a tiny leftover non-final lead-in into its neighbor
MIN_WINDOW = 1.6         # merge a unit whose window can't hold a clip into the next
