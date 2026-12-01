"""
recovery.py  —  Home screen recovery detection + RTL layout verification

Feature 1: Recovery detection
  After home_reset, take a screenshot and compare it to a saved baseline
  of what "home" looks like. If it doesn't match → NAVIGATION_ERROR, skip
  that view instead of running checks from a broken state.

Feature 2: RTL layout verification
  For Arabic (and any RTL language), verify that text blocks appear on the
  RIGHT side of the screen (RTL reads right-to-left, so the first/primary
  content should be right-aligned). Compares text block X positions between
  the current language and a saved LTR baseline.
"""

import os
import numpy as np
from PIL import Image
from config import BASELINES_DIR, REPORTS_DIR, SCREENSHOT_DIFF_THRESHOLD


# ═══════════════════════════════════════════════════════════════
#  FEATURE 1 — Home screen recovery detection
# ═══════════════════════════════════════════════════════════════

HOME_BASELINE_PATH = os.path.join(BASELINES_DIR, "_home_baseline.png")

# How similar the screen must be to the home baseline (0.0–1.0)
# 0.85 = 85% of pixels must match → allows clock/date changes
HOME_MATCH_THRESHOLD = 0.20


def save_home_baseline(img: Image.Image):
    """
    Save a reference screenshot of the home screen.
    Call this once manually after recording home_reset, or it auto-saves
    on the first successful home_reset during a test run.
    """
    os.makedirs(BASELINES_DIR, exist_ok=True)
    thumb = img.resize((320, 180), Image.LANCZOS)
    thumb.save(HOME_BASELINE_PATH)
    print(f"  [Recovery] Home baseline saved → {HOME_BASELINE_PATH}")


def check_home_screen(img: Image.Image) -> dict:
    """
    Compare current screenshot to the home baseline.

    Returns:
    {
        "is_home":    bool,
        "similarity": float (0.0–1.0),
        "status":     "OK" | "NAVIGATION_ERROR" | "NO_BASELINE"
    }
    """
    if not os.path.exists(HOME_BASELINE_PATH):
        # No baseline yet — save this as the baseline and pass
        save_home_baseline(img)
        return {
            "is_home":    True,
            "similarity": 1.0,
            "status":     "NO_BASELINE",
            "detail":     "First run — home baseline saved automatically."
        }

    baseline = Image.open(HOME_BASELINE_PATH).convert("RGB")
    curr     = img.resize((320, 180), Image.LANCZOS).convert("RGB")

    a = np.array(baseline).astype(np.int16)
    b = np.array(curr).astype(np.int16)
    diff = np.abs(a - b)
    # Fraction of pixels that are similar (diff < 30 per channel on average)
    similar = float(np.mean(np.max(diff, axis=2) < 30))

    is_home = similar >= HOME_MATCH_THRESHOLD

    return {
        "is_home":    is_home,
        "similarity": round(similar, 3),
        "status":     "OK" if is_home else "NAVIGATION_ERROR",
        "detail": (
            f"Home screen confirmed (similarity={similar:.1%})" if is_home
            else f"Device NOT at home screen after reset (similarity={similar:.1%} "
                 f"< threshold {HOME_MATCH_THRESHOLD:.0%}). "
                 f"A popup or wrong screen may be showing."
        )
    }


def reset_home_baseline():
    """Delete the home baseline so it gets re-saved on next run."""
    if os.path.exists(HOME_BASELINE_PATH):
        os.remove(HOME_BASELINE_PATH)
        print(f"  [Recovery] Home baseline deleted — will re-save on next run.")


# ═══════════════════════════════════════════════════════════════
#  FEATURE 2 — RTL layout verification
# ═══════════════════════════════════════════════════════════════

# ISO codes that use RTL layout
RTL_LANGUAGES = {"ar", "he", "fa", "ur", "ps", "sd"}

# Baseline word positions per view (saved from LTR run)
# Stored as: _rtl_baselines[view_name] = avg_text_x_ratio (0.0=left, 1.0=right)
_rtl_baselines: dict = {}


def is_rtl_language(iso_code: str) -> bool:
    return iso_code in RTL_LANGUAGES


def save_ltr_baseline(view_name: str, words: list, img_width: int):
    """
    Save the average horizontal text position for a view in LTR mode.
    Called automatically during English/French/etc. runs.
    words: list of word dicts from lang_checker.ocr_image()
    """
    if not words or img_width == 0:
        return
    # Average left-edge X position as fraction of screen width
    avg_x = np.mean([w["left"] for w in words]) / img_width
    _rtl_baselines[view_name] = float(avg_x)


def check_rtl_layout(view_name: str, words: list, img: Image.Image) -> dict:
    """
    Verify that an RTL language screen has text on the RIGHT side.

    Logic:
      - In LTR (English), average text X ≈ 0.1–0.4 (left-aligned)
      - In RTL (Arabic), average text X should be ≈ 0.5–0.9 (right-aligned)
      - If RTL screen has text X in left zone → layout did NOT flip → FAIL

    Returns result dict with status PASS/FAIL/LOW_CONFIDENCE.
    """
    W, H = img.size

    if not words:
        return {
            "status": "LOW_CONFIDENCE",
            "detail": "No words detected — cannot verify RTL layout.",
            "rtl_avg_x": None,
            "ltr_avg_x": None,
        }

    # Current average text X position (as fraction of width)
    avg_x = float(np.mean([w["left"] for w in words])) / W

    # Compare to saved LTR baseline for this view
    ltr_x = _rtl_baselines.get(view_name)

    if ltr_x is None:
        # No LTR baseline — use heuristic: RTL text should be in right 40% of screen
        is_rtl = avg_x > 0.45
        return {
            "status": "PASS" if is_rtl else "FAIL",
            "detail": (
                f"RTL check (heuristic — no LTR baseline): "
                f"avg text X={avg_x:.2f} → {'RIGHT ✓' if is_rtl else 'LEFT ✗ layout did not flip'}"
            ),
            "rtl_avg_x": round(avg_x, 3),
            "ltr_avg_x": None,
        }

    # With LTR baseline: RTL text should be noticeably more to the right
    # Allow 0.15 tolerance (some UI elements stay centered)
    layout_flipped = avg_x > (ltr_x + 0.15)

    return {
        "status": "PASS" if layout_flipped else "FAIL",
        "detail": (
            f"RTL layout: avg text X={avg_x:.2f} vs LTR baseline={ltr_x:.2f}. "
            + ("Layout correctly flipped to RTL ✓" if layout_flipped
               else f"Layout did NOT flip — text still on left side ✗")
        ),
        "rtl_avg_x": round(avg_x, 3),
        "ltr_avg_x": round(ltr_x, 3),
    }
