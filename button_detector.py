"""
button_detector.py  —  Dynamic button state detection for HMI testing

Detects three states based on color analysis (HSV color space):
  ON    → copper/orange-brown  (hue 10-30°, high saturation, medium-high value)
  OFF   → grey                 (low saturation regardless of hue)
  PRESS → white/light-grey flash OR copper flash (home button)

No calibration needed — copper and grey are detected by HSV ranges
defined in config.py (COPPER_HSV / GREY_HSV). Fine-tune those if needed.

Main functions:
  detect_state(img, region)         → "ON" | "OFF" | "UNKNOWN"
  detect_press_flash(before, after, tap_xy, is_home) → result dict
  detect_state_change(before, after, region)         → result dict
  check_toggle(img, region, expected_state)          → result dict
"""

import numpy as np
from PIL import Image
from config import (
    COPPER_HUE_MIN, COPPER_HUE_MAX,
    COPPER_SAT_MIN, COPPER_VAL_MIN,
    GREY_SAT_MAX,
    BUTTON_PRESS_REGION_PX,
    BUTTON_ANIMATION_WAIT,
    BUTTON_COLOR_PIXEL_RATIO,
)


# ── Color space helpers ───────────────────────────────────────────────────────

def _to_hsv(img: Image.Image) -> np.ndarray:
    """Convert PIL RGB image to HSV array (H: 0-360, S: 0-1, V: 0-1)."""
    arr = np.array(img.convert("RGB")).astype(float) / 255.0
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]

    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin

    # Value
    v = cmax

    # Saturation
    s = np.where(cmax > 0, delta / cmax, 0.0)

    # Hue
    h = np.zeros_like(r)
    mask_r = (delta > 0) & (cmax == r)
    mask_g = (delta > 0) & (cmax == g)
    mask_b = (delta > 0) & (cmax == b)

    h[mask_r] = 60 * (((g[mask_r] - b[mask_r]) / delta[mask_r]) % 6)
    h[mask_g] = 60 * (((b[mask_g] - r[mask_g]) / delta[mask_g]) + 2)
    h[mask_b] = 60 * (((r[mask_b] - g[mask_b]) / delta[mask_b]) + 4)

    return np.stack([h, s, v], axis=-1)   # shape (H, W, 3)


def _crop_region(img: Image.Image, region: tuple) -> Image.Image:
    """Crop to (x, y, w, h) region."""
    x, y, w, h = region
    return img.crop((x, y, x + w, y + h))


def _copper_mask(hsv: np.ndarray) -> np.ndarray:
    """Boolean mask of pixels matching copper/orange-brown."""
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return (
        (h >= COPPER_HUE_MIN) & (h <= COPPER_HUE_MAX) &
        (s >= COPPER_SAT_MIN) &
        (v >= COPPER_VAL_MIN)
    )


def _grey_mask(hsv: np.ndarray) -> np.ndarray:
    """Boolean mask of pixels matching grey (low saturation)."""
    s = hsv[..., 1]
    v = hsv[..., 2]
    return (s <= GREY_SAT_MAX) & (v > 0.15) & (v < 0.92)


def _white_mask(hsv: np.ndarray) -> np.ndarray:
    """Boolean mask of pixels matching white/very light."""
    s = hsv[..., 1]
    v = hsv[..., 2]
    return (s <= 0.15) & (v >= 0.88)


# ── Core state detection ──────────────────────────────────────────────────────

def detect_state(img: Image.Image, region: tuple) -> dict:
    """
    Analyse the color of a screen region and classify button state.

    Args:
        img:    full screenshot (PIL Image)
        region: (x, y, w, h) of the button area

    Returns:
        {
            "state":         "ON" | "OFF" | "UNKNOWN",
            "copper_ratio":  float,   # fraction of pixels that are copper
            "grey_ratio":    float,   # fraction of pixels that are grey
            "white_ratio":   float,   # fraction that are white (press flash)
            "dominant_rgb":  (r,g,b), # average color of the region
            "detail":        str,
        }
    """
    cropped = _crop_region(img, region)
    hsv     = _to_hsv(cropped)

    total         = hsv.shape[0] * hsv.shape[1]
    copper_ratio  = float(np.sum(_copper_mask(hsv))) / total
    grey_ratio    = float(np.sum(_grey_mask(hsv)))   / total
    white_ratio   = float(np.sum(_white_mask(hsv)))  / total

    # Dominant RGB for reporting
    arr     = np.array(cropped.convert("RGB"))
    dom_rgb = tuple(int(x) for x in arr.reshape(-1, 3).mean(axis=0))

    # Classification
    if copper_ratio >= BUTTON_COLOR_PIXEL_RATIO:
        state  = "ON"
        detail = f"Copper detected ({copper_ratio:.1%} of pixels) → ON"
    elif grey_ratio >= BUTTON_COLOR_PIXEL_RATIO:
        state  = "OFF"
        detail = f"Grey detected ({grey_ratio:.1%} of pixels) → OFF"
    else:
        state  = "UNKNOWN"
        detail = (
            f"No dominant color — copper={copper_ratio:.1%} "
            f"grey={grey_ratio:.1%} white={white_ratio:.1%}. "
            f"Avg RGB={dom_rgb}. Adjust HSV thresholds in config.py if needed."
        )

    return {
        "state":        state,
        "copper_ratio": round(copper_ratio, 3),
        "grey_ratio":   round(grey_ratio,   3),
        "white_ratio":  round(white_ratio,  3),
        "dominant_rgb": dom_rgb,
        "detail":       detail,
    }


# ── Toggle state check ────────────────────────────────────────────────────────

def check_toggle(
    img: Image.Image,
    region: tuple,
    expected_state: str,    # "ON" or "OFF"
) -> dict:
    """
    Verify a toggle/switch is in the expected state.

    Returns standard result dict with status PASS/FAIL/UNKNOWN.
    """
    analysis = detect_state(img, region)
    actual   = analysis["state"]
    expected = expected_state.upper()

    if actual == "UNKNOWN":
        status = "LOW_CONFIDENCE"
    elif actual == expected:
        status = "PASS"
    else:
        status = "FAIL"

    return {
        "check_type":   "TOGGLE_STATE",
        "status":       status,
        "expected":     expected,
        "actual":       actual,
        "copper_ratio": analysis["copper_ratio"],
        "grey_ratio":   analysis["grey_ratio"],
        "dominant_rgb": analysis["dominant_rgb"],
        "detail":       f"Expected {expected}, got {actual}. {analysis['detail']}",
        "region":       region,
    }


# ── State change detection (before → after tap) ───────────────────────────────

def detect_state_change(
    before: Image.Image,
    after:  Image.Image,
    region: tuple,
) -> dict:
    """
    Verify that a button changed state after being tapped.
    Compares before/after screenshots in the given region.

    Returns:
        {
            "status":        PASS | FAIL | LOW_CONFIDENCE
            "state_before":  ON | OFF | UNKNOWN
            "state_after":   ON | OFF | UNKNOWN
            "changed":       bool
            "detail":        str
        }
    """
    before_analysis = detect_state(before, region)
    after_analysis  = detect_state(after,  region)

    state_before = before_analysis["state"]
    state_after  = after_analysis["state"]
    changed      = state_before != state_after

    # Pixel-level diff in region
    b_arr = np.array(_crop_region(before, region)).astype(float)
    a_arr = np.array(_crop_region(after,  region)).astype(float)
    diff_ratio = float(np.mean(np.abs(b_arr - a_arr) > 20))

    if state_before == "UNKNOWN" or state_after == "UNKNOWN":
        status = "LOW_CONFIDENCE"
        detail = (
            f"State ambiguous — before={state_before} after={state_after}. "
            f"Pixel diff={diff_ratio:.1%}. Check region coordinates or HSV thresholds."
        )
    elif changed:
        status = "PASS"
        detail = (
            f"State changed {state_before} → {state_after} ✓ "
            f"(pixel diff={diff_ratio:.1%})"
        )
    else:
        status = "FAIL"
        detail = (
            f"State did NOT change — still {state_after} before and after tap. "
            f"Pixel diff={diff_ratio:.1%}. "
            f"Button may not have responded or wrong region."
        )

    return {
        "check_type":    "STATE_CHANGE",
        "status":        status,
        "state_before":  state_before,
        "state_after":   state_after,
        "changed":       changed,
        "diff_ratio":    round(diff_ratio, 3),
        "before_copper": before_analysis["copper_ratio"],
        "after_copper":  after_analysis["copper_ratio"],
        "before_grey":   before_analysis["grey_ratio"],
        "after_grey":    after_analysis["grey_ratio"],
        "detail":        detail,
        "region":        region,
    }


# ── Press flash detection ─────────────────────────────────────────────────────

def detect_press_flash(
    before:   Image.Image,
    during:   Image.Image,    # screenshot taken ~0.1-0.2s after tap
    tap_x:    int,
    tap_y:    int,
    is_home:  bool = False,
) -> dict:
    """
    Detect the visual press feedback at the tap point.

    Normal buttons: flash to white/light-grey on press
    Home button:    flash to copper on press

    Args:
        before:  screenshot taken just before the tap
        during:  screenshot taken immediately after tap (before animation ends)
        tap_x/y: coordinates where the tap occurred
        is_home: True if this is the home button (expects copper flash)

    Returns result dict with status PASS/FAIL.
    """
    half = BUTTON_PRESS_REGION_PX // 2
    W, H = before.size
    region = (
        max(0, tap_x - half),
        max(0, tap_y - half),
        min(BUTTON_PRESS_REGION_PX, W - max(0, tap_x - half)),
        min(BUTTON_PRESS_REGION_PX, H - max(0, tap_y - half)),
    )

    b_crop = _crop_region(before, region)
    d_crop = _crop_region(during, region)

    b_hsv = _to_hsv(b_crop)
    d_hsv = _to_hsv(d_crop)

    # What flash do we expect?
    if is_home:
        flash_detected = (
            float(np.sum(_copper_mask(d_hsv))) /
            (d_hsv.shape[0] * d_hsv.shape[1])
        ) > 0.25
        expected_flash = "copper"
    else:
        flash_detected = (
            float(np.sum(_white_mask(d_hsv))) /
            (d_hsv.shape[0] * d_hsv.shape[1])
        ) > 0.25
        expected_flash = "white/light-grey"

    # Overall pixel change
    b_arr = np.array(b_crop).astype(float)
    d_arr = np.array(d_crop).astype(float)
    diff  = float(np.mean(np.abs(b_arr - d_arr) > 15))

    if flash_detected:
        status = "PASS"
        detail = f"Press flash detected ({expected_flash}) at ({tap_x},{tap_y}) ✓  pixel_diff={diff:.1%}"
    elif diff > 0.10:
        status = "LOW_CONFIDENCE"
        detail = (
            f"Pixel change detected (diff={diff:.1%}) but not the expected "
            f"{expected_flash} flash. May still be a valid press."
        )
    else:
        status = "FAIL"
        detail = (
            f"No press flash at ({tap_x},{tap_y}). "
            f"Expected {expected_flash} flash. pixel_diff={diff:.1%}. "
            f"Button may not be interactive or tap missed target."
        )

    return {
        "check_type":     "PRESS_FLASH",
        "status":         status,
        "flash_detected": flash_detected,
        "expected_flash": expected_flash,
        "tap_xy":         (tap_x, tap_y),
        "diff_ratio":     round(diff, 3),
        "detail":         detail,
        "region":         region,
    }


# ── Convenience: scan whole screen for ON buttons ────────────────────────────

def find_all_on_buttons(img: Image.Image, grid_size: int = 80) -> list:
    """
    Scan the full screen in a grid and return all regions that appear ON (copper).
    Useful for a full-screen button audit.

    Returns list of (x, y, w, h) regions with copper color.
    """
    W, H   = img.size
    arr    = np.array(img.convert("RGB"))
    hsv    = _to_hsv(img)
    copper = _copper_mask(hsv)

    found = []
    step  = grid_size // 2   # 50% overlap for better coverage

    for y in range(0, H - grid_size, step):
        for x in range(0, W - grid_size, step):
            region_mask = copper[y:y+grid_size, x:x+grid_size]
            ratio = float(np.sum(region_mask)) / (grid_size * grid_size)
            if ratio >= BUTTON_COLOR_PIXEL_RATIO:
                found.append((x, y, grid_size, grid_size))

    # Deduplicate overlapping regions
    deduped = []
    for r in found:
        if not any(
            abs(r[0]-e[0]) < grid_size//2 and abs(r[1]-e[1]) < grid_size//2
            for e in deduped
        ):
            deduped.append(r)

    return deduped
