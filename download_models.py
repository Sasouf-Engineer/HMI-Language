"""
download_models.py  —  Download all AI models needed for HMI Language Test
Run this ONCE at home (off ZScaler network), then copy models to work PC.

Usage:
    python download_models.py

What gets downloaded:
  1. PaddleOCR models  — one per language, ~50MB each
  2. lingua models     — bundled in the package, no download needed
  3. fasttext (optional, legacy)
  4. transformer (optional, ~1GB)
"""

import os, sys, urllib.request

print("=" * 58)
print("  HMI Language Test — Model Downloader")
print("  Run at HOME (not on ZScaler work network)")
print("=" * 58)

LANGUAGES = [
    ("en",     "English",  "en"),
    ("fr",     "French",   "fr"),
    ("de",     "German",   "german"),
    ("ar",     "Arabic",   "ar"),
    ("es",     "Spanish",  "es"),
    ("it",     "Italian",  "it"),
]

# ── 1. PaddleOCR models ───────────────────────────────────────────────────────
print("\n[1/3] Downloading PaddleOCR models...")
try:
    from paddleocr import PaddleOCR

    paddle_dir = os.path.join(os.path.expanduser("~"), ".paddleocr")
    print(f"     Models will be saved to: {paddle_dir}")
    print()

    loaded = set()
    for iso, name, paddle_lang in LANGUAGES:
        if paddle_lang in loaded:
            print(f"  ✓ {name} ({paddle_lang}) — shared model already loaded")
            continue
        print(f"  → Downloading {name} ({paddle_lang})...", end=" ", flush=True)
        try:
            PaddleOCR(use_angle_cls=True, lang=paddle_lang,
                      use_gpu=False, show_log=False)
            loaded.add(paddle_lang)
            print("✓ done")
        except Exception as e:
            print(f"✗ failed: {e}")

    # Latin fallback for Arabic
    if "en" not in loaded:
        print(f"  → Downloading English (Latin fallback)...", end=" ", flush=True)
        PaddleOCR(use_angle_cls=True, lang="en", use_gpu=False, show_log=False)
        print("✓ done")

    print(f"\n  ✅ PaddleOCR done — models saved to: {paddle_dir}")
    print(f"     Copy this folder to your work PC at the SAME path.")

except ImportError:
    print("  ✗ paddleocr not installed")
    print("    Run: pip install paddlepaddle paddleocr")

# ── 2. lingua (no download needed) ───────────────────────────────────────────
print("\n[2/3] Checking lingua-language-detector...")
try:
    from lingua import LanguageDetectorBuilder
    d = LanguageDetectorBuilder.from_all_languages().build()
    print("  ✅ lingua is ready — models are bundled in the package")
    print("     No extra download needed.")
except ImportError:
    print("  ✗ lingua not installed")
    print("    Run: pip install lingua-language-detector")

# ── 3. Transformer (optional) ─────────────────────────────────────────────────
print("\n[3/3] Transformer model (optional — ~1GB)...")
try:
    from transformers import pipeline as hf_pipeline
    hf_cache = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")
    already  = any("xlm-roberta" in d.lower() or "papluca" in d.lower()
                   for d in (os.listdir(hf_cache) if os.path.exists(hf_cache) else []))
    if already:
        print(f"  ✅ Already cached — skipping")
    else:
        answer = input("  Download xlm-roberta-base (~1GB)? [y/N]: ").strip().lower()
        if answer == "y":
            print("  → Downloading...")
            hf_pipeline("text-classification",
                        model="papluca/xlm-roberta-base-language-detection")
            print(f"  ✅ Saved to {hf_cache}")
        else:
            print("  ⏭  Skipped — framework works fine without it")
except ImportError:
    print("  ⏭  transformers not installed — skipping (truly optional)")

# ── Summary ───────────────────────────────────────────────────────────────────
paddle_dir = os.path.join(os.path.expanduser("~"), ".paddleocr")
print()
print("=" * 58)
print("  Download complete!")
print()
print("  Copy these folders to your WORK PC (same paths):")
print(f"    {paddle_dir}")
print()
print("  Then at work:")
print("    python gui.py")
print("    → No internet needed, all models load from local cache")
print("=" * 58)
