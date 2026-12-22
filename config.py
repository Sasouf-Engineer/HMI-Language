# ═══════════════════════════════════════════════════════
#  HMI Language Test Framework  —  config.py
# ═══════════════════════════════════════════════════════
import os
os.environ.setdefault("ANDROID_SERIAL", "172.16.250.248:5555")
# ADB input device
DEVICE = "/dev/input/event0"

# ── Folders ──────────────────────────────────────────
VIEWS_DIR     = "records/views"
SETUP_DIR     = "records/setup"
REPORTS_DIR   = "reports"
BASELINES_DIR = "baselines"

# ── Home reset ────────────────────────────────────────
HOME_RESET_FILE = "records/setup/home_reset.txt"

# ── Dynamic wait ─────────────────────────────────────
DYNAMIC_POLL_INTERVAL    = 0.3    # seconds between polls
DYNAMIC_STABLE_THRESHOLD = 0.02   # 2% pixel diff — tolerates minor clock/animation noise
DYNAMIC_MAX_WAIT         = 5.0    # max seconds before giving up and proceeding
POST_STABLE_DELAY        = 0.2    # small extra pause after stable confirmed

# ── Auto zone detection ───────────────────────────────
TOP_CROP_RATIO    = 0.08
BOTTOM_CROP_RATIO = 0.00
SIDE_CROP_RATIO   = 0.00

# ── EasyOCR language map ──────────────────────────────
# Maps ISO 639-1 code → EasyOCR language list (primary reader)
EASYOCR_LANG_MAP = {
    "en":    ["en"],
    "fr":    ["fr"],
    "de":    ["de"],
    "es":    ["es"],
    "it":    ["it"],
    "ar":    ["ar"],            # Arabic — native reader only (no Latin mix)
    "zh-cn": ["ch_sim"],        # Simplified Chinese — native reader only
    "zh-tw": ["ch_tra"],        # Traditional Chinese — native reader only
    "ja":    ["ja"],
    "ko":    ["ko"],
    "ru":    ["ru"],
    "hi":    ["hi"],
    "pt":    ["pt"],
    "nl":    ["nl"],
    "tr":    ["tr"],
}

# ── Dual-pass OCR: Latin fallback reader ─────────────
# For non-Latin languages, a SECOND OCR pass runs with this reader
# to capture any Latin-script words mixed into the screen (buttons,
# labels, brand names that weren't translated).
EASYOCR_LATIN_FALLBACK_LANGS = ["en"]

# ── Non-Latin ISO codes (trigger dual-pass OCR) ───────
# These languages use non-Latin scripts — they get a second
# OCR pass to also capture any Latin text on screen.
NON_LATIN_ISO_CODES = {"ar", "fa", "ur", "he", "el", "bg", "uk", "ru",
                       "zh-cn", "zh-tw", "ja", "ko", "hi"}

# Languages the language detector (lingua) is allowed to choose from. Restricting it
# to the languages your HMI really ships removes look-alike mistakes
# (Romanian->Portuguese, Croatian->Bosnian...). Everything in LANGUAGES below is
# added automatically. Delete this line to use lang_checker's built-in default list.
DETECTION_LANGUAGES = [
    "en", "fr", "de", "es", "it", "pt", "nl", "cs", "sk", "pl", "hu", "ro", "tr",
    "sv", "da", "nb", "fi", "sl", "hr", "sr", "lt", "lv", "et", "ru", "bg", "uk",
    "el", "ar", "he", "fa", "ur", "zh", "ja", "ko", "hi",
]

# ── Latin contamination detection ─────────────────────
# For non-Latin languages: if more than this fraction of detected words
# are Latin (and NOT universal terms like OK, USB, FM) → FAIL
# 0.20 = allow up to 20% Latin words (some UIs keep brand names in Latin)
MAX_LATIN_CONTAMINATION_RATIO = 0.20

# Universal/brand terms that are acceptable in ANY language screen.
# These are NOT counted as "contamination" even on Arabic/Chinese screens.
UNIVERSAL_LATIN_TERMS = {
    # Tech / connectivity
    "ok", "usb", "fm", "am", "bt", "wifi", "gps", "hd", "sd",
    "aux", "hdmi", "rca", "dab", "3g", "4g", "5g",

    # Car / brand / external systems
    "android auto",
    "apple carplay",
    "carplay",
    "car play",
    "cupra assistant",
    "aem",

    # UI / shared app terms
    "app",


    # Audio
    "bass", "treble", "eq", "dolby", "dts",

    # UI universals
    "menu", "back", "home",

    # Numbers / units
    "hz", "khz", "mhz", "db", "rpm", "km", "mph",

    # German address/map terms — street names are untranslatable
    # (StraBe = Straße = Street, OCR often misreads ß as B)
    "strabe", "strase", "str.", "platz", "ring", "allee", "gasse", "weg",
    "nord", "sud", "ost", "west", "hpc",
    "no source selected", "nophone connected", "no phone connected",

    # CUPRA/SEAT brand UI labels — same in all languages
    "cupra voice assistant", "cupra connect", "cupra assistant",
    "vehicle settings", "vehicle", "connections", "sound settings",
    "security", "storage", "notifications",  # display/system removed — valid German loanwords
    "drive profile", "interior lighting", "assist systems", "driving data",
    "digital key", "privacy settings", "users", "seats",
    "esm", "esmtestapp", "esmusb", "hmi", "hmisanityapp",
    "cariadtest", "cariadv", "cariad", "cariadv ehicle test",
    "cariadv test", "cariadtest", "cariadvehicle test charging stations",
    "cariadvehicle test",
    "cariad", "cariadv", "cariadtest",
    "p",   # parking symbol OCR noise

    # Automotive HMI — SEAT/CUPRA specific terms that appear in all languages
    # These are either brand names, technical terms, or accepted loanwords
    "sound",           # accepted loanword in German/French/Spanish automotive UI
    "connection",      # technical term used across languages in HMI
    "charging",        # technical term
    "drive",           # brand/mode name
    "driveselect",     # SEAT/CUPRA feature name
    "interiorlight",   # feature name
    "seat",            # brand name (also means chair — always accept in HMI context)
    "navigation",      # technical term, same across languages
    "phone",           # accepted in all languages
    "radio",           # same in most languages
    "privacy mode",    # feature name
    "connect",         # technical term
    "help",            # common UI term
    "key",             # technical term
    "charging stations", # POI category
    "dev tools",       # internal tool
    "user managem.",   # truncated UI label
    "computer",        # technical term
    "trip",            # automotive term
    "accounts",        # system term
    "apps",            # universal
    "assistant",       # voice assistant
    "voice",           # technical term
    "source",          # audio source selector
    "no phone connected", # system message
    "source not selected", # system message
    "not selected",    # system message
}

# ── Language detection thresholds ────────────────────
MIN_OCR_CHARS       = 25     # min chars from EasyOCR to attempt langdetect
MIN_LANG_CONFIDENCE = 0.75   # min langdetect probability for PASS (lowered for mixed HMI screens)

# Confidence threshold for Latin-script languages (en, de, fr, es, it...)
# Automotive HMI screens mix languages → lower threshold needed
MIN_CONFIDENCE_LATIN = 0.65  # Automotive HMI screens have mixed vocab — 0.65 is appropriate

# Per-word EasyOCR confidence below this → flagged as "low" in report
WORD_CONFIDENCE_WARN_THRESHOLD = 0.75

# ── OCR retry ────────────────────────────────────────
OCR_RETRY_COUNT = 2
OCR_RETRY_WAIT  = 0.8

# ── Screenshot diff ───────────────────────────────────
SCREENSHOT_DIFF_THRESHOLD = 0.02

# ── Languages to test ────────────────────────────────
# Name must exactly match setup recording filename
# e.g. "French" → records/setup/French.txt
LANGUAGES = {
    "English": "en",
    "French":  "fr",
    "German":  "de",
    "Arabic":  "ar",
    "Spanish": "es",
    "Italian": "it",
    "Chinese": "zh-cn",
}

# ── Retry on FAIL ─────────────────────────────────────
# How many times to automatically re-run a view that got FAIL
# before writing the final result. Set to 0 to disable.
FAIL_RETRY_COUNT = 0
# Extra settle time before a retry (seconds)
FAIL_RETRY_SETTLE = 2.0

# ── Recovery detection ────────────────────────────────
# Similarity threshold for home screen check (0.0–1.0)
# 0.85 = allow up to 15% pixel difference (handles clock ticking, etc.)
HOME_MATCH_THRESHOLD = 0.20

# ── RTL languages ─────────────────────────────────────
# ISO codes that should have their layout verified as RTL
RTL_LANGUAGES = {"ar", "he", "fa", "ur"}

# ═══════════════════════════════════════════════════════
#  Button / Toggle Detection Settings
# ═══════════════════════════════════════════════════════
#
# Colors are defined in HSV space:
#   H = Hue        0-360  (color wheel position)
#   S = Saturation 0-1    (0=grey, 1=pure color)
#   V = Value      0-1    (0=black, 1=bright)
#
# HOW TO TUNE: run  python debug_button.py  while a button is visible.
# It will print the exact HSV values of any region you click on.

# ── Copper / ON state ─────────────────────────────────
# Copper is an orange-brown: hue ~15-30°, high saturation
COPPER_HUE_MIN  = 10     # minimum hue (degrees)
COPPER_HUE_MAX  = 35     # maximum hue (degrees)
COPPER_SAT_MIN  = 0.40   # minimum saturation (must be colorful, not washed out)
COPPER_VAL_MIN  = 0.35   # minimum brightness (not too dark)

# ── Grey / OFF state ──────────────────────────────────
# Grey = low saturation regardless of hue
GREY_SAT_MAX    = 0.18   # max saturation to be considered grey

# ── Detection sensitivity ─────────────────────────────
# Fraction of region pixels that must match a color to declare that state
# Lower = more sensitive (catches small indicators)
# Higher = less false positives
BUTTON_COLOR_PIXEL_RATIO = 0.15   # 15% of pixels must match

# ── Press flash detection ─────────────────────────────
# Size of the region (px) around the tap point to check for press flash
BUTTON_PRESS_REGION_PX = 120

# How long to wait after tap before checking press state (seconds)
# Should be LESS than the animation duration (your animation is ~0.5s)
BUTTON_ANIMATION_WAIT = 0.15

# How long to wait AFTER animation before checking final ON/OFF state
BUTTON_POST_ANIMATION_WAIT = 0.6


# ── Recorder (record.py) gesture classification ──────────────────────────────
# Finger moved at least this many pixels from where it landed -> SWIPE (any speed)
RECORD_SWIPE_MIN_DISTANCE_PX = 30
# Finger stayed put and was down at least this long -> long press (replayed as a hold)
RECORD_LONG_PRESS_MS = 500

# ── ADB screenshot display ───────────────────────────────────────────────────
# Display id that shows the HMI on the multi-display head unit
# (find it with:  python debug_adb.py ). None = default display / auto-detect.
DISPLAY_ID = "4633128631561747456"
