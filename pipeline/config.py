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
    "stability": 0.5,
    "similarity_boost": 0.75,
    "style": 0.0,
    "use_speaker_boost": True,
    "speed": 1.0,        # keep natural; timing handled by atempo micro-fit
}
# ElevenLabs returns headerless PCM for this format: 44.1kHz 16-bit mono.
TTS_OUTPUT_FORMAT = "pcm_44100"

# --- Timing / assembly -----------------------------------------------------
OUTPUT_SR = 48000
TARGET_LUFS = -16.0
TRUE_PEAK = -1.5
LRA = 11.0
MAX_STRETCH = 1.12       # max imperceptible speed-up applied when fitting a long line
MIN_STRETCH = 0.97       # barely slow short lines: keep a natural, crisp pace (pauses = real silence)
HARD_MAX_STRETCH = 1.25  # last-resort speed-up to avoid overrunning the next segment
MIN_KEEP_RATIO = 0.90    # fitted below this fraction of target -> flag "short" (add a filler)
APPLY_TEXT_NORMALIZATION = "on"   # read numbers/percentages/dates as natural speech
REQUEST_STITCHING = True          # pass previous/next text so segments flow without tone shifts

# --- Frames ----------------------------------------------------------------
FRAME_FPS = 1            # 1 frame/sec is enough to read on-screen UI text

# --- Segment cleaning / grouping ------------------------------------------
HALLUC_PROB = 0.40       # mean word probability below this ...
HALLUC_DUR = 0.35        # ... AND segment duration below this  => drop as hallucination
GROUP_GAP = 0.60         # merge adjacent fragments into one phrase unit if the gap is
                         # <= this AND the earlier fragment has no sentence-final punctuation
MAX_GROUP_DUR = 9.0      # never merge a phrase unit longer than this (keeps TTS natural)
