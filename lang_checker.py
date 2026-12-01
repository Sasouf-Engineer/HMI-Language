"""
lang_checker.py  —  Professional HMI Language Detection
                    PaddleOCR + lingua + langdetect hybrid

OCR:       PaddleOCR  (replaces EasyOCR — 95%+ accuracy, 3x faster)
Detection: lingua-language-detector + langdetect combined
           lingua:      primary (70% weight) — excellent on short labels
           langdetect:  secondary (30% weight) — good statistical model
           Combined score normalised, then threshold checked.

Arabic / non-Latin: dual-pass OCR + native-only text for detection.
Universal terms stripped before detection to avoid confusion.

Install:
    pip install paddlepaddle paddleocr lingua-language-detector langdetect
"""

import os
import re
import time
import unicodedata
import difflib
import numpy as np
from PIL import Image, ImageEnhance

from config import (
    NON_LATIN_ISO_CODES,
    MAX_LATIN_CONTAMINATION_RATIO,
    UNIVERSAL_LATIN_TERMS,
    MIN_OCR_CHARS,
    MIN_LANG_CONFIDENCE,
    WORD_CONFIDENCE_WARN_THRESHOLD,
    OCR_RETRY_COUNT,
    OCR_RETRY_WAIT,
)
from device import crop_zone, screenshot

# ── Confidence settings ───────────────────────────────────────────────────────
def _get_min_conf_latin():
    try:
        import config as _cfg
        return getattr(_cfg, 'MIN_CONFIDENCE_LATIN', 0.65)
    except Exception:
        return 0.65

# Every Latin-script language the HMI may ship with. Drives the (lower) Latin
# confidence threshold and the foreign-word check.
LATIN_LANGS = {"en", "de", "fr", "es", "it", "nl", "pt", "tr", "cs", "sk", "pl",
               "hu", "ro", "sv", "da", "no", "fi", "sl", "hr", "lt", "lv", "et"}
CONFIDENCE_GAP_THRESHOLD = 0.25

# Non-Latin scripts. Unioned with config.NON_LATIN_ISO_CODES so an older
# config.py cannot silently drop a script (Persian/Bulgarian/Hebrew/Greek...).
_NON_LATIN = set(NON_LATIN_ISO_CODES) | {"ar", "fa", "ur", "he", "el", "bg", "uk",
                                         "ru", "zh-cn", "zh-tw", "ja", "ko", "hi"}

# Languages for which PaddleOCR 2.x ships NO recognition model. Reported as an
# explicit ERROR instead of a misleading LOW_CONFIDENCE / empty-OCR result.
OCR_UNSUPPORTED = {"el", "he"}

def _canon(code):
    """Collapse code variants so lingua / langdetect / config agree.
    zh-cn, zh-tw, zh -> zh ;  nb, nn, no -> no"""
    c = (code or "").lower()
    if c.startswith("zh"):
        return "zh"
    if c in ("nb", "nn", "no"):
        return "no"
    return c

# ── lingua setup ──────────────────────────────────────────────────────────────
# Languages the HMI can be set to. Restricting lingua to these (instead of all
# ~75) removes look-alike noise (e.g. Romanian -> Portuguese, Croatian -> Bosnian).
# Override with DETECTION_LANGUAGES in config.py. Expected languages from
# config.LANGUAGES are always added.
_DEFAULT_DETECTION_LANGUAGES = [
    "en", "fr", "de", "es", "it", "pt", "nl", "cs", "sk", "pl", "hu", "ro", "tr",
    "sv", "da", "nb", "fi", "sl", "hr", "sr", "lt", "lv", "et", "ru", "bg", "uk",
    "el", "ar", "he", "fa", "ur", "zh", "ja", "ko", "hi",
]

def _detection_language_codes():
    try:
        import config as _c
        codes = list(getattr(_c, "DETECTION_LANGUAGES", _DEFAULT_DETECTION_LANGUAGES))
        codes += list(getattr(_c, "LANGUAGES", {}).values())
    except Exception:
        codes = list(_DEFAULT_DETECTION_LANGUAGES)
    out = []
    for c in codes:
        c = {"no": "nb"}.get(_canon(c), _canon(c))   # lingua Norwegian = nb
        if c not in out:
            out.append(c)
    return out

try:
    from lingua import Language, LanguageDetectorBuilder, IsoCode639_1
    _langs = []
    for _c in _detection_language_codes():
        try:
            _langs.append(Language.from_iso_code_639_1(getattr(IsoCode639_1, _c.upper())))
        except Exception:
            pass
    if len(_langs) >= 2:
        _builder = LanguageDetectorBuilder.from_languages(*_langs)
    else:
        _builder = LanguageDetectorBuilder.from_all_languages()
    _detector = _builder.with_preloaded_language_models().build()
    LINGUA_AVAILABLE = True
    print("[DETECT] lingua-language-detector loaded")
except ImportError:
    LINGUA_AVAILABLE = False
    _detector = None
    print("[WARN] lingua not installed — run: pip install lingua-language-detector")

# ── langdetect setup ──────────────────────────────────────────────────────────
try:
    from langdetect import detect_langs, LangDetectException
    LANGDETECT_AVAILABLE = True
except ImportError:
    LANGDETECT_AVAILABLE = False
    print("[WARN] langdetect not installed — run: pip install langdetect")

# ── PaddleOCR setup ───────────────────────────────────────────────────────────
try:
    from paddleocr import PaddleOCR as _PaddleOCR
    PADDLEOCR_AVAILABLE = True
except ImportError:
    PADDLEOCR_AVAILABLE = False
    print("[WARN] paddleocr not installed — run: pip install paddlepaddle paddleocr")

# PaddleOCR 2.x language codes. Anything Latin-script without a dedicated model
# uses the multilingual 'latin' recogniser (keeps diacritics: ě š ř ł ő ă ø å ...).
# The plain 'en' model DROPS diacritics, which breaks Czech/Polish/etc. detection.
PADDLE_LANG_MAP = {
    "en":"en","fr":"fr","de":"german","es":"es","it":"it","pt":"pt","nl":"nl",
    "tr":"tr","cs":"cs","sk":"sk","pl":"pl","hu":"hu","ro":"ro","sv":"sv",
    "da":"da","no":"no","nb":"no","fi":"latin","sl":"sl","hr":"hr","lt":"lt",
    "lv":"lv","et":"et","sr":"rs_latin",
    "ar":"ar","fa":"fa","ur":"ur","ru":"ru","bg":"bg","uk":"uk",
    "zh-cn":"ch","zh-tw":"chinese_cht","ja":"japan","ko":"korean","hi":"hi",
}
PADDLE_LATIN_FALLBACK = "en"

def _paddle_lang(iso: str) -> str:
    iso = (iso or "en").lower()
    if iso in PADDLE_LANG_MAP:
        return PADDLE_LANG_MAP[iso]
    if _canon(iso) in PADDLE_LANG_MAP:
        return PADDLE_LANG_MAP[_canon(iso)]
    return "latin" if iso in LATIN_LANGS else "en"

# ── PaddleOCR reader cache ────────────────────────────────────────────────────
_paddle_cache: dict = {}

def _get_paddle_reader(paddle_lang: str):
    if not PADDLEOCR_AVAILABLE:
        raise RuntimeError("paddleocr not installed")
    if paddle_lang not in _paddle_cache:
        print(f"    [OCR] Loading PaddleOCR '{paddle_lang}'...")
        t0 = time.time()
        _paddle_cache[paddle_lang] = _PaddleOCR(
            use_angle_cls=True, lang=paddle_lang,
            use_gpu=False, show_log=False,
        )
        print(f"    [OCR] Loaded in {time.time()-t0:.1f}s")
    return _paddle_cache[paddle_lang]

def preload_readers(iso_codes: list):
    print("\n[OCR] Pre-loading PaddleOCR models...")
    loaded = set()
    for iso in iso_codes:
        if iso in OCR_UNSUPPORTED:
            print(f"    [OCR] WARNING: PaddleOCR 2.x has no '{iso}' model — "
                  f"{iso} screens will be reported as ERROR.")
            continue
        pl = _paddle_lang(iso)
        if pl not in loaded:
            try:
                _get_paddle_reader(pl)
                loaded.add(pl)
            except Exception as e:
                print(f"    [OCR] Failed {pl}: {e}")
        if iso in _NON_LATIN and PADDLE_LATIN_FALLBACK not in loaded:
            _get_paddle_reader(PADDLE_LATIN_FALLBACK)
            loaded.add(PADDLE_LATIN_FALLBACK)
    print("[OCR] All models ready.\n")

# ── Detection history ─────────────────────────────────────────────────────────
_LAST_DETECTIONS: list = []
MAX_HISTORY = 5

def reset_detection_history():
    global _LAST_DETECTIONS
    _LAST_DETECTIONS = []

# ── Image preprocessing ───────────────────────────────────────────────────────
def _preprocess(img: Image.Image) -> Image.Image:
    w, h = img.size
    if w < 640:
        scale = 640 / w
        img = img.resize((int(w*scale), int(h*scale)), Image.LANCZOS)
    return ImageEnhance.Contrast(img).enhance(1.3)

def _clean_ocr_text(text: str) -> str:
    text = re.sub(r"^[*#'\"`\^\~\|\!\@\$\%\&\(\)\[\]\{\}\<\>]+", '', text)
    text = re.sub(r"[*#'\"`\^\~\|]+$", '', text)
    return text.strip()

# ── Script helpers ────────────────────────────────────────────────────────────
_SCRIPT_CACHE: dict = {}

def _letter_script(ch: str) -> str:
    """'latin' | 'other' | '' (not a letter). Diacritics (ě ł ő ø ß) are Latin."""
    r = _SCRIPT_CACHE.get(ch)
    if r is None:
        if not ch.isalpha():
            r = ""
        else:
            r = "latin" if "LATIN" in unicodedata.name(ch, "") else "other"
        _SCRIPT_CACHE[ch] = r
    return r

def _has_letters(text: str) -> bool:
    return any(_letter_script(c) for c in text)

def _is_latin(text: str) -> bool:
    latin = other = 0
    for c in text:
        k = _letter_script(c)
        if k == "latin": latin += 1
        elif k == "other": other += 1
    total = latin + other
    return (latin / total) > 0.5 if total else False

# Brand / connectivity names that stay in Latin on ANY language screen.
_BRAND_PHRASES = ["android auto", "apple carplay", "carplay", "car play",
                  "bluetooth", "wi-fi", "wifi", "wlan", "cupra", "seat", "usb",
                  "apple", "android", "google", "spotify", "whatsapp"]

def _universal_phrases():
    phrases = {t.lower().strip(".:,-()") for t in UNIVERSAL_LATIN_TERMS}
    phrases |= set(_BRAND_PHRASES)
    return sorted((p for p in phrases if p), key=len, reverse=True)

_UNIV_RE = None
def _strip_universal_phrases(text: str) -> str:
    """Remove brand/universal phrases (longest first). What is left is vocabulary
    that SHOULD have been translated."""
    global _UNIV_RE
    if _UNIV_RE is None:
        alts = "|".join(re.escape(p) for p in _universal_phrases())
        _UNIV_RE = re.compile(r"(?<![A-Za-z\u00C0-\u024F])(?:" + alts + r")(?![A-Za-z\u00C0-\u024F])", re.I)
    return _UNIV_RE.sub(" ", text.lower())

_BRAND_WORDS = ["bluetooth", "android", "carplay", "apple", "cupra", "google",
                "spotify", "whatsapp", "wireless"]

def _latin_residual(text: str) -> list:
    """Latin alphabetic tokens (len>=3) left after removing brands/universals,
    unit-like tokens, and brand names mangled by OCR (Androld Auto, B1uetooth)."""
    left = _strip_universal_phrases(text)
    if left.strip():
        # whole Latin part is a slightly misread brand/universal phrase?
        latin_part = re.sub(r"\s+", " ", " ".join(_LATIN_RUN.findall(text.lower()))).strip()
        # brand names only: fuzzy-matching ordinary words would turn translations
        # such as Spanish "Notificaciones" into the "universal" term "notifications"
        if len(latin_part) >= 5 and difflib.get_close_matches(
                latin_part, [p for p in _BRAND_PHRASES if len(p) >= 5], n=1, cutoff=0.85):
            return []
    toks = []
    # Latin-only runs: a native word with a stray misread Latin letter
    # ("i线选项") must not count as an untranslated English word.
    for t in re.findall(r"[A-Za-z\u00C0-\u024F]+", left):
        if len(t) < 3:
            continue
        if t in {"mhz","khz","hz","ghz","fm","am","db","rpm","kmh","mph"}:
            continue
        if len(t) >= 5 and difflib.get_close_matches(t, _BRAND_WORDS, n=1, cutoff=0.8):
            continue
        toks.append(t)
    return toks

def _is_universal_term(text: str) -> bool:
    clean = re.sub(r"\s+", " ", text.lower().strip(".:,-()").strip())
    universal = {t.lower().strip(".:,-()") for t in UNIVERSAL_LATIN_TERMS}
    if clean in universal:
        return True
    tokens = re.findall(r"[a-zA-Z]+", clean)
    if any(t in {"mhz","khz","hz","ghz","fm","am","db","rpm"} for t in tokens):
        return True
    # pure-Latin line made only of brand/universal phrases ("Android Auto")
    if _is_latin(text) and not _has_native(text) and not _latin_residual(text):
        return True
    return False

def _has_native(text: str) -> bool:
    return any(_letter_script(c) == "other" for c in text)

# lingua's Romanian model is trained on cedilla forms (ş ţ); modern Romanian and
# most OCR output use comma-below (ș ț). Without this, Romanian can read as Portuguese.
_DETECT_NORM = str.maketrans({"ș":"ş","ț":"ţ","Ș":"Ş","Ț":"Ţ","’":"'","‘":"'","“":'"',"”":'"',"\u00a0":" "})
def _normalize_for_detection(text: str) -> str:
    return text.translate(_DETECT_NORM)

# ── PaddleOCR single pass ─────────────────────────────────────────────────────
def _run_paddle(img_array: np.ndarray, iso_code: str) -> list:
    pl = _paddle_lang(iso_code)
    reader = _get_paddle_reader(pl)
    try:
        result = reader.ocr(img_array, cls=True)
    except Exception as e:
        print(f"    [OCR] PaddleOCR error: {e}")
        return []
    words = []
    if not result or not result[0]:
        return words
    for line in result[0]:
        if not line or len(line) < 2:
            continue
        bbox, (text, conf) = line[0], line[1]
        text = _clean_ocr_text(text.strip())
        if not text or conf < 0.25:
            continue
        top  = min(pt[1] for pt in bbox)
        left = min(pt[0] for pt in bbox)
        words.append({
            "text":       text,
            "confidence": round(float(conf), 3),
            "bbox":       bbox,
            "top":        top,
            "left":       left,
            "script":     "latin" if _is_latin(text) else "native",
            "universal":  _is_universal_term(text),
            "has_letters": _has_letters(text),
        })
    return words

# ── Dual-pass OCR ─────────────────────────────────────────────────────────────
def ocr_image(img: Image.Image, iso_code: str = "en") -> tuple:
    if not PADDLEOCR_AVAILABLE:
        return "", []
    processed = _preprocess(img)
    arr = np.array(processed)
    if iso_code in _NON_LATIN:
        native_words = _run_paddle(arr, iso_code)
        latin_words  = _run_paddle(arr, "en")
        def _overlaps(w1, w2):
            return abs(w1["left"]-w2["left"])<60 and abs(w1["top"]-w2["top"])<30
        merged = list(native_words)
        for lw in latin_words:
            if not any(_overlaps(lw,nw) for nw in native_words):
                merged.append(lw)
    else:
        merged = _run_paddle(arr, iso_code)
    merged.sort(key=lambda w: (round(w["top"]/30)*30, w["left"]))
    return " ".join(w["text"] for w in merged), merged

# ── Language detection (lingua + langdetect) ──────────────────────────────────
def _strip_universals(text: str, expected_iso: str = "en") -> str:
    """
    Strip universal/brand terms before language detection.

    For English (expected_iso="en"): keep full text.
      Settings, Display, Connections ARE English words
      and should contribute to English confidence.

    For German/French/Spanish/etc.: strip universals.
      Navigation, Radio, Android Auto exist in ALL languages
      and would wrongly pull detection toward English.
    """
    if expected_iso == "en":
        return text  # keep everything — all words help confirm English

    universal = {t.lower().strip(".:,-()") for t in UNIVERSAL_LATIN_TERMS}
    kept = [w for w in text.split()
            if w.lower().strip(".:,-*#'") not in universal and len(w) > 1]
    result = " ".join(kept)
    return result if len(result.strip()) >= 5 else text  # fallback if too short

def detect_language_combined(text: str) -> list:
    text = _normalize_for_detection(text)
    if len(text.strip()) < 3:
        return []
    results: dict = {}
    if LINGUA_AVAILABLE and _detector:
        try:
            for c in _detector.compute_language_confidence_values(text)[:6]:
                lang = _canon(c.language.iso_code_639_1.name.lower())
                results[lang] = results.get(lang, 0) + c.value * 0.7
        except Exception:
            pass
    if LANGDETECT_AVAILABLE and len(text) >= MIN_OCR_CHARS:
        try:
            for r in detect_langs(text):
                lang = _canon(str(r.lang))
                results[lang] = results.get(lang, 0) + r.prob * 0.3
        except Exception:
            pass
    if not results:
        return []
    total = sum(results.values()) or 1
    return sorted([(l, round(p/total,3)) for l,p in results.items()],
                  key=lambda x: x[1], reverse=True)[:6]

def _cjk_script_counts(text: str):
    han = kana = hangul = 0
    for c in text:
        o = ord(c)
        if 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF: han += 1
        elif 0x3040 <= o <= 0x30FF or 0x31F0 <= o <= 0x31FF: kana += 1
        elif 0xAC00 <= o <= 0xD7AF or 0x1100 <= o <= 0x11FF: hangul += 1
    return han, kana, hangul

def _script_filter(text: str, candidates: list) -> list:
    """Statistical detectors confuse zh/ja/ko on short strings (e.g. Han-only
    Chinese -> 'ko'). The script itself settles it: Hangul -> ko, any Kana -> ja,
    Han only -> zh or ja. Drop candidates the script rules out."""
    han, kana, hangul = _cjk_script_counts(text)
    cjk = han + kana + hangul
    letters = sum(1 for c in text if _letter_script(c))
    if not candidates or cjk < 3 or cjk / max(letters, 1) < 0.5:
        return candidates
    if hangul >= max(han, kana):  allowed = {"ko"}
    elif kana > 0:                allowed = {"ja"}
    else:                         allowed = {"zh", "ja"}
    kept = [(l, p) for l, p in candidates if l in allowed]
    if not kept:
        return candidates
    tot = sum(p for _, p in kept) or 1
    return sorted([(l, round(p / tot, 3)) for l, p in kept], key=lambda x: x[1], reverse=True)

def detect_word_language(text: str, top: int = 3) -> list:
    text = _normalize_for_detection(text.strip())
    if len(text) < 3 or not LINGUA_AVAILABLE:
        return []
    try:
        scores = _detector.compute_language_confidence_values(text)
        return [(_canon(c.language.iso_code_639_1.name.lower()), round(c.value,3))
                for c in scores[:top]]
    except Exception:
        return []

# ── Transformer fallback ──────────────────────────────────────────────────────
TRANSFORMER_MODEL = None

def _get_transformer():
    global TRANSFORMER_MODEL
    if TRANSFORMER_MODEL is None:
        try:
            from transformers import pipeline
            print("[TRANSFORMER] loading model...")
            TRANSFORMER_MODEL = pipeline(
                "text-classification",
                model="papluca/xlm-roberta-base-language-detection",
            )
        except Exception as e:
            print(f"[TRANSFORMER] unavailable: {e}")
            TRANSFORMER_MODEL = "DISABLED"
    return None if TRANSFORMER_MODEL == "DISABLED" else TRANSFORMER_MODEL

def detect_transformer(text: str) -> list:
    try:
        model = _get_transformer()
        if model is None:
            return []
        r = model(text[:256])
        return [(r[0]["label"], round(r[0]["score"],3))] if r else []
    except Exception:
        return []

# ── Latin contamination ───────────────────────────────────────────────────────
def check_latin_contamination(words: list, expected_iso: str) -> dict:
    if expected_iso not in _NON_LATIN:
        return {"contaminated":False,"status":"SKIP","latin_ratio":0.0,
                "non_universal_latin":[],"detail":"N/A"}
    # Lines without letters (clock "12:45", "21°C", "98.5") are neutral.
    words = [w for w in words if w.get("has_letters", _has_letters(w["text"]))]
    if not words:
        return {"contaminated":False,"status":"SKIP","latin_ratio":0.0,
                "non_universal_latin":[],"detail":"No words to analyse."}
    latin_words = [w for w in words if _is_latin(w["text"]) or _has_latin_tokens(w["text"])]
    # A line is "untranslated" only if Latin vocabulary remains AFTER brands
    # (Bluetooth, Wi-Fi, Android Auto, Apple CarPlay, CUPRA...) are removed.
    # This also handles mixed lines such as "无线 Apple CarPlay".
    non_universal = [w for w in latin_words
                     if not w["universal"] and _latin_residual(w["text"])]
    latin_ratio    = len(latin_words)/len(words)
    non_univ_ratio = len(non_universal)/len(words)
    non_univ_texts = [w["text"] for w in non_universal]
    contaminated   = non_univ_ratio > MAX_LATIN_CONTAMINATION_RATIO
    if contaminated:
        status = "FAIL"
        detail = (f"Latin contamination: {len(non_universal)} untranslated word(s) "
                  f"({non_univ_ratio:.0%} > {MAX_LATIN_CONTAMINATION_RATIO:.0%}). "
                  f"Untranslated: {non_univ_texts}")
    else:
        status = "PASS"
        detail = (f"Latin contamination OK: {non_univ_ratio:.0%} "
                  f"<= threshold {MAX_LATIN_CONTAMINATION_RATIO:.0%}."
                  + (f" Accepted: {[w['text'] for w in latin_words if w not in non_universal]}"
                     if latin_words else ""))
    return {"contaminated":contaminated,"status":status,
            "latin_ratio":round(latin_ratio,3),
            "non_universal_latin":non_univ_texts,"detail":detail}

_LATIN_RUN = re.compile(r"[A-Za-z\u00C0-\u024F][A-Za-z\u00C0-\u024F\-']*")
def _native_text(words: list) -> str:
    """Native-script content only: Latin runs (brands, stray English) are removed
    from every line, so mixed lines like 'Bluetoothで接続' still contribute their
    native part to language detection."""
    parts = []
    for w in words:
        t = _LATIN_RUN.sub(" ", w["text"])
        if _has_native(t):
            parts.append(re.sub(r"\s+", " ", t).strip())
    return " ".join(parts)

_STREET_RE = re.compile(r"(stra(ß|ss|b|s)e|allee|platz|gasse|str\.|(^|[-\s])ring|(^|[-\s])weg)$", re.I)
def _looks_like_map_screen(words: list) -> bool:
    """>=2 street-name tokens (…straße, …allee, …platz, …ring, …weg) = map screen.
    Place names are not translatable, so a language 'mismatch' there is not a defect."""
    n = 0
    for w in words:
        for tok in w["text"].split():
            if _STREET_RE.search(tok.strip(".,:;")):
                n += 1
    return n >= 2

def _has_latin_tokens(text: str) -> bool:
    return any(_letter_script(c) == "latin" for c in text)

# ── Foreign word detection ────────────────────────────────────────────────────
def detect_foreign_words(words: list, expected_iso: str) -> dict:
    if not words:
        return {"foreign_words":[],"foreign_ratio":0.0,"universal_words":[]}
    expected_iso    = _canon(expected_iso)
    foreign         = []
    universal_words = [w["text"] for w in words if w.get("universal")]
    full_text = " ".join(w["text"] for w in words
                         if len(w["text"])>2 and w["confidence"]>=0.6
                         and not w.get("universal"))
    global_langs   = detect_language_combined(full_text)
    screen_lang    = global_langs[0][0] if global_langs else None
    screen_conf    = global_langs[0][1] if global_langs else 0.0
    screen_matches = (screen_lang == expected_iso and screen_conf >= 0.80)
    # The whole screen is confidently in ANOTHER language (e.g. Spanish UI while
    # English is expected). Single words are weak evidence on their own
    # ("Ajustes" scores only 24% for any language), so here a word is judged by
    # one question: does it look like the EXPECTED language? If not, it is foreign.
    on_map = _looks_like_map_screen(words)
    screen_mismatch = (screen_lang is not None and screen_lang != expected_iso
                       and screen_conf >= 0.60 and not on_map)

    if expected_iso in LATIN_LANGS:
        for w in words:
            text = w["text"]
            if w.get("universal") or len(text)<=2: continue
            if not _has_latin_tokens(text) or _has_native(text): continue
            if re.match(r'^[A-Z0-9_]+$', text) and len(text)>4: continue
            # identifiers / app names (EsoUsbHttp, ESMTestApp, build ids) are not language
            if re.search(r"[a-z][A-Z]", text) or re.search(r"\d", text): continue
            # map screens: district / place names (Altstadt-St. Lorenz) are not translatable
            if on_map and re.search(r"-|\bSt\.", text): continue
            langs = detect_word_language(text)
            if not langs: continue
            top_lang, top_prob = langs[0]
            expected_prob = next((p for l,p in langs if l==expected_iso), 0.0)
            if screen_matches:
                if expected_iso != "en":
                    if top_lang=="en" and top_prob>=0.92 and len(text)>=5:
                        foreign.append(text)
                else:
                    if top_lang!="en" and top_lang in LATIN_LANGS and top_prob>=0.85 and len(text)>=5:
                        foreign.append(text)
            else:
                if screen_mismatch:
                    full = dict(detect_word_language(text, top=60))
                    expected_prob = full.get(expected_iso, 0.0)
                    if expected_prob < 0.10 and len(text) >= 4 and top_lang != expected_iso:
                        foreign.append(text)
                    continue
                if expected_prob >= 0.25: continue
                if top_lang!=expected_iso and top_lang in LATIN_LANGS and top_prob>=0.60:
                    foreign.append(text)
    else:
        for w in words:
            if (not w.get("universal") and _has_latin_tokens(w["text"])
                    and _latin_residual(w["text"])):
                foreign.append(w["text"])

    valid = [w for w in words if not w.get("universal") and w["confidence"]>=0.6
             and _has_latin_tokens(w["text"])]
    return {"foreign_words":sorted(set(foreign)),
            "foreign_ratio":round(len(foreign)/len(valid) if valid else 0, 3),
            "universal_words":sorted(set(universal_words))}
def _compute_language_purity(words, foreign_analysis):
    """
    Share of NON-universal text lines that positively look English.

    A line counts as English only with positive evidence (lingua puts English
    first, or English is a strong second). Native-script lines (Arabic, CJK,
    Cyrillic...) and lines in other Latin languages count AGAINST purity, so a
    Czech / Polish / Arabic screen can never be waved through as "English".
    """
    cand = [w for w in words
            if len(w["text"]) > 2 and w["confidence"] >= 0.60
            and not w.get("universal")
            and w.get("has_letters", _has_letters(w["text"]))]
    if not cand:
        return 0.0
    foreign = {f.lower() for f in foreign_analysis.get("foreign_words", [])}
    english = 0
    for w in cand:
        if w["text"].lower() in foreign or _has_native(w["text"]):
            continue
        langs = detect_word_language(w["text"])
        if not langs:
            continue
        top_lang, top_p = langs[0]
        en_p = next((p for l, p in langs if l == "en"), 0.0)
        if top_lang == "en" or en_p >= 0.30:
            english += 1
    return round(english / len(cand), 3)

# ── Word analysis ─────────────────────────────────────────────────────────────
def _analyse_words(words, expected_iso, candidates):
    low_ocr   = [w for w in words if w["confidence"] < WORD_CONFIDENCE_WARN_THRESHOLD]
    ambiguous = [w for w in words if w.get("universal") and _is_latin(w["text"])]
    reasons   = []
    if len(words) < 5:
        reasons.append(f"Only {len(words)} word(s).")
    if ambiguous:
        reasons.append(f"{len(ambiguous)} universal term(s) excluded: {[w['text'] for w in ambiguous]}.")
    if low_ocr:
        low_texts = [(w["text"], f"{w['confidence']:.0%}") for w in low_ocr]
        reasons.append(f"{len(low_ocr)} low-confidence word(s): {low_texts}.")
    if len(candidates)>1:
        reasons.append(f"Competing: {[f'{l}({p:.0%})' for l,p in candidates[1:4]]}.")
    if not reasons:
        reasons.append("All words scored well.")
    return {"low_ocr_words":low_ocr,"ambiguous_words":ambiguous,
            "competing_languages":candidates,"explanation":" | ".join(reasons)}

def _append_language_notes(result):
    foreign = result.get("foreign_analysis", {})
    notes   = []
    if foreign.get("foreign_words"):
        notes.append(f"Foreign -> words={', '.join(foreign['foreign_words'])}")
    if foreign.get("universal_words"):
        notes.append(f"Universal terms accepted: {', '.join(foreign['universal_words'])}")
    if notes:
        base = result.get("detail") or "Language OK"
        result["detail"] = base + " | " + " | ".join(notes)

# ── Core evaluation ───────────────────────────────────────────────────────────
def _evaluate(img, expected_lang_code, expected_lang_name, context=""):
    result = {
        "context":expected_lang_code,"expected":expected_lang_code,
        "expected_name":expected_lang_name,"detected":None,"confidence":0.0,
        "ocr_text":"","words":[],"word_analysis":{},"latin_contamination":{},
        "foreign_analysis":{},"status":"ERROR","detail":"",
        "screenshot":img,"zone":None,"candidates":[],
    }
    result["context"] = context

    if expected_lang_code in OCR_UNSUPPORTED:
        result["status"] = "ERROR"
        result["detail"] = (f"OCR not supported: PaddleOCR 2.x has no '{expected_lang_code}' "
                            f"recognition model. Verify this language manually or "
                            f"use an OCR engine that supports it.")
        return result

    cropped, zone = crop_zone(img)
    result["zone"] = zone

    full_text, words = "", []
    for attempt in range(OCR_RETRY_COUNT+1):
        full_text, words = ocr_image(cropped, expected_lang_code)
        if len(full_text) >= MIN_OCR_CHARS: break
        if attempt < OCR_RETRY_COUNT:
            time.sleep(OCR_RETRY_WAIT)
            fresh         = screenshot()
            cropped, zone = crop_zone(fresh)
            result["screenshot"] = fresh
            result["zone"]       = zone

    result["ocr_text"] = full_text
    result["words"]    = words

    foreign = detect_foreign_words(words, expected_lang_code)
    contamination = check_latin_contamination(words, expected_lang_code)

    purity = _compute_language_purity(words, foreign)

    result["purity"] = purity
    result["foreign_analysis"]    = foreign
    result["latin_contamination"] = contamination

    if contamination["status"] == "FAIL":
        result["status"] = "FAIL"
        result["detail"] = f"LATIN CONTAMINATION: {contamination['detail']}"
        result["word_analysis"] = _analyse_words(words, expected_lang_code, [])
        _append_language_notes(result)
        return result

    if len(full_text) < MIN_OCR_CHARS:
        map_n = sum(1 for w in words if any(x in w["text"].lower()
                    for x in ["strabe","strase","str.","ring","allee","platz","weg","nord","sud","hpc"]))
        msg = ("Map/navigation screen — street names untranslatable. "
               f"Skipped ({len(full_text)} chars)." if map_n>=2
               else f"OCR: only {len(full_text)} chars (min={MIN_OCR_CHARS}). Icon/graphics screen.")
        result["status"] = "LOW_CONFIDENCE"
        result["detail"] = msg
        result["word_analysis"] = _analyse_words(words, expected_lang_code, [])
        _append_language_notes(result)
        return result

    if expected_lang_code in _NON_LATIN:
        native_text = _native_text(words)
        detect_text = native_text if len(native_text)>=MIN_OCR_CHARS else full_text
    else:
        detect_text = _strip_universals(full_text, expected_lang_code)
        if len(detect_text.strip()) < 5:
            detect_text = full_text

    candidates = detect_language_combined(detect_text)
    if expected_lang_code in _NON_LATIN:
        candidates = _script_filter(detect_text, candidates)
    result["candidates"] = candidates

    if not candidates:
        result["status"] = "ERROR"
        result["detail"] = f"No language detected from: '{detect_text[:80]}'"
        return result

    top_lang, top_conf = candidates[0]
    top_conf    = min(top_conf, 1.0)
    second_conf = candidates[1][1] if len(candidates)>1 else 0.0

    result["detected"]      = top_lang
    result["confidence"]    = top_conf
    result["word_analysis"] = _analyse_words(words, expected_lang_code, candidates)

    expected_c = _canon(expected_lang_code)
    min_conf = _get_min_conf_latin() if expected_c in LATIN_LANGS else MIN_LANG_CONFIDENCE
    # -----------------------------------------------------
    # HMI English override
    # -----------------------------------------------------

    if expected_lang_code == "en":
        # Purity needs positive evidence per line (see _compute_language_purity)
        # AND lingua must not contradict it: English has to be a real candidate.
        en_conf = next((p for l, p in candidates if l == "en"), 0.0)
        n_valid = len([w for w in words
                       if len(w["text"]) > 2 and w["confidence"] >= 0.60
                       and not w.get("universal") and _has_latin_tokens(w["text"])])
        if en_conf >= 0.30 and ((n_valid >= 4 and purity >= 0.95) or purity >= 0.90):
            result["status"]     = "PASS"
            result["detected"]   = "en"
            result["confidence"] = max(purity, en_conf)
            result["detail"]     = (f"English purity {purity:.0%} "
                                    f"({n_valid} valid words, lingua en={en_conf:.0%})")
            _append_language_notes(result)
            return result

    if top_conf < min_conf:
        result["status"] = "LOW_CONFIDENCE"
        result["detail"] = f"Low confidence ({top_conf:.2f} < {min_conf:.2f})"
        _append_language_notes(result)
        return result

    if len(candidates)>1 and (top_conf-second_conf) < CONFIDENCE_GAP_THRESHOLD:
        tf = detect_transformer(detect_text)
        if tf and tf[0][0]==expected_lang_code and tf[0][1]>0.85:
            result["status"] = "PASS"
            result["detail"] = f"Resolved by transformer ({tf[0][0]} {tf[0][1]:.0%})"
            _append_language_notes(result)
            return result
        result["status"] = "LOW_CONFIDENCE"
        result["detail"] = f"Ambiguous: {candidates[:2]}"
        _append_language_notes(result)
        return result

    lang_match = (_canon(top_lang) == expected_c)
    if not lang_match and _looks_like_map_screen(words):
        result["status"] = "LOW_CONFIDENCE"
        result["detail"] = (f"Map/navigation screen — street names are place names, "
                            f"language mismatch ignored (detected '{top_lang}' {top_conf:.0%}). "
                            f"Verify manually.")
        _append_language_notes(result)
        return result

    if not lang_match:
        fa = result.get("foreign_analysis", {}) or {}
        n_foreign = len(fa.get("foreign_words", []))
        mostly_foreign = (n_foreign >= 3 and fa.get("foreign_ratio", 0) >= 0.5)
        if top_conf > 0.80:
            result["status"] = "FAIL"
            result["detail"] = (f"Strong mismatch: detected '{top_lang}' ({top_conf:.0%}) "
                                f"expected '{expected_lang_code}'")
        elif mostly_foreign:
            # The detector is unsure which wrong language it is (e.g. Spanish vs
            # Portuguese once accents are lost) but most words are clearly not
            # the expected one -> that is a wrong-language screen, not "low confidence".
            result["status"] = "FAIL"
            result["detail"] = (f"Wrong language: {fa.get('foreign_ratio', 0):.0%} of the words are "
                                f"not '{expected_lang_code}' ({n_foreign} marked foreign; detector "
                                f"best guess '{top_lang}' {top_conf:.0%})")
        else:
            result["status"] = "LOW_CONFIDENCE"
            result["detail"] = (f"Weak mismatch: detected '{top_lang}' ({top_conf:.0%}) "
                                f"expected '{expected_lang_code}'")
        _append_language_notes(result)
        return result

    _LAST_DETECTIONS.append(top_lang)
    if len(_LAST_DETECTIONS)>MAX_HISTORY: _LAST_DETECTIONS.pop(0)
    counts = {}
    for l in _LAST_DETECTIONS: counts[l]=counts.get(l,0)+1
    result["detected"] = max(counts, key=counts.get)
    result["status"]   = "PASS"
    result["detail"]   = result["detail"] or "Language OK"
    _append_language_notes(result)
    return result

# ── Public API ────────────────────────────────────────────────────────────────
def check_step_screenshot(img, step_action, expected_lang_code,
                          expected_lang_name, tess_lang=None):
    return _evaluate(img, expected_lang_code, expected_lang_name, context=step_action)

def check_view_language(view_name, expected_lang_code, expected_lang_name,
                        tess_lang=None, extra_settle=0.0):
    if extra_settle > 0: time.sleep(extra_settle)
    return _evaluate(screenshot(), expected_lang_code, expected_lang_name,
                     context=f"[END] {view_name}")
