"""
device.py  —  ADB screenshot + smart content zone + dynamic screen-stable wait
"""

import subprocess
import time
import io
import numpy as np
from PIL import Image
from config import (
    TOP_CROP_RATIO, BOTTOM_CROP_RATIO, SIDE_CROP_RATIO,
    DYNAMIC_POLL_INTERVAL, DYNAMIC_STABLE_THRESHOLD,
    DYNAMIC_MAX_WAIT, POST_STABLE_DELAY,
)


# ── Raw screenshot ────────────────────────────────────────────────────────────

import config as _config
DISPLAY_ID = getattr(_config, "DISPLAY_ID", None)   # kept for backward compatibility

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_display_id_cache = {"id": None, "tried": False}


def _adb_text(args, timeout=10) -> str:
    try:
        r = subprocess.run(["adb"] + args, capture_output=True, timeout=timeout)
        return (r.stdout + r.stderr).decode("utf-8", "replace").strip()
    except Exception as e:
        return f"<{type(e).__name__}: {e}>"


def _screencap(display_id=None):
    cmd = ["adb", "exec-out", "screencap", "-p"]
    if display_id:
        cmd += ["-d", str(display_id)]
    r = subprocess.run(cmd, capture_output=True, timeout=30)
    data = r.stdout
    if data[:8] != _PNG_MAGIC and data[:9] == b"\x89PNG\r\r\n\x1a":   # CRLF-mangled stream
        data = data.replace(b"\r\n", b"\n")
    return data, r.stderr


def _list_display_ids() -> list:
    out = _adb_text(["shell", "dumpsys", "SurfaceFlinger", "--display-id"])
    ids = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].lower() == "display" and parts[1].isdigit():
            ids.append(parts[1])
    return ids


def screenshot() -> Image.Image:
    """
    Capture the screen via ADB and return a PIL image.

    Robust against the "cannot identify image file" crash:
      * output is verified to be a real PNG (not an error text / empty stream)
      * retries a few times (adb hiccups right after a tap)
      * honours DISPLAY_ID from config.py for multi-display head units
      * if the default display fails, probes the other display ids once
      * on total failure raises ONE clear error that says what adb returned
    """
    import config
    wanted = getattr(config, "DISPLAY_ID", None) or _display_id_cache["id"]
    last_err = b""
    last_head = b""

    for attempt in range(3):
        data, err = _screencap(wanted)
        if data[:8] == _PNG_MAGIC:
            return Image.open(io.BytesIO(data)).convert("RGB")
        last_err, last_head = err, data[:120]
        time.sleep(0.6)

    # default display failed -> try every display id the device reports (once)
    if not _display_id_cache["tried"]:
        _display_id_cache["tried"] = True
        for did in _list_display_ids():
            data, err = _screencap(did)
            if data[:8] == _PNG_MAGIC:
                _display_id_cache["id"] = did
                print(f"  [ADB] screencap works on display id {did} "
                      f"(set DISPLAY_ID = \"{did}\" in config.py to make this permanent)")
                return Image.open(io.BytesIO(data)).convert("RGB")

    raise RuntimeError(
        "ADB screencap did not return an image.\n"
        f"  adb devices : {_adb_text(['devices'])!r}\n"
        f"  stdout head : {last_head!r}\n"
        f"  stderr      : {last_err.decode('utf-8', 'replace').strip()!r}\n"
        "  Check: device still connected/authorised? screen on? "
        "multi-display unit -> set DISPLAY_ID in config.py "
        "(run: python debug_adb.py)"
    )


def get_screen_size() -> tuple:
    out = subprocess.check_output(["adb", "shell", "wm", "size"]).decode()
    size = out.split(":")[-1].strip()
    w, h = map(int, size.split("x"))
    return w, h


# ── Dynamic wait (screen-stable detection) ───────────────────────────────────

def _pixel_diff_ratio(img_a: Image.Image, img_b: Image.Image) -> float:
    """
    Fraction of pixels that differ by more than 15 levels.
    Images are downscaled to 160x90 for speed — we care about
    large changes (transitions, popups) not pixel-level noise.
    """
    a = np.array(img_a.resize((160, 90), Image.LANCZOS)).astype(np.int16)
    b = np.array(img_b.resize((160, 90), Image.LANCZOS)).astype(np.int16)
    diff = np.abs(a - b)
    return float(np.mean(np.max(diff, axis=2) > 15))


def wait_for_stable(initial_img: Image.Image = None, label: str = "") -> Image.Image:
    """
    Poll the screen until it stops changing or DYNAMIC_MAX_WAIT is reached.

    Fix: first poll is compared to initial_img only if it differs enough
    to suggest a transition actually started. If the screen never changed
    from the start (diff=0 immediately), we still do ONE extra poll to
    confirm it really is stable, then return fast.
    """
    prev     = initial_img if initial_img is not None else screenshot()
    deadline = time.time() + DYNAMIC_MAX_WAIT
    polls    = 0
    stable_streak = 0          # how many consecutive stable polls we've seen
    STREAK_NEEDED = 2          # require 2 stable polls in a row before committing

    while time.time() < deadline:
        time.sleep(DYNAMIC_POLL_INTERVAL)
        curr  = screenshot()
        polls += 1
        ratio = _pixel_diff_ratio(prev, curr)

        if ratio < DYNAMIC_STABLE_THRESHOLD:
            stable_streak += 1
            if stable_streak >= STREAK_NEEDED:
                if POST_STABLE_DELAY > 0:
                    time.sleep(POST_STABLE_DELAY)
                if label:
                    print(f"      [stable after {polls} poll(s), diff={ratio:.3%}]")
                return curr
        else:
            stable_streak = 0  # reset on any movement

        prev = curr

    if label:
        print(f"      [timeout after {DYNAMIC_MAX_WAIT}s — proceeding anyway]")
    return prev


# ── Auto content zone ─────────────────────────────────────────────────────────

def auto_content_zone(img: Image.Image) -> tuple:
    """
    Detect the safe content zone — excludes status bar (top) and nav buttons (bottom).

    Fixes:
      - Clamps all row indices strictly within [0, H-1] so IndexError
        never occurs regardless of crop ratio values (including 0.00).
      - Scan range is clamped to valid pixel rows.
    Returns (x, y, w, h).
    """
    W, H = img.size
    arr  = np.array(img.convert("L"))   # grayscale

    # ── Safe boundary calculation ─────────────────────────────────────────
    top_cut    = int(H * TOP_CROP_RATIO)
    bottom_cut = int(H * BOTTOM_CROP_RATIO)
    side_cut   = int(W * SIDE_CROP_RATIO)

    # Clamp so we always stay inside valid pixel range [0, H-1]
    top_cut    = max(0, min(top_cut,    H - 2))
    bottom_cut = max(0, min(bottom_cut, H - 2 - top_cut))

    def row_var(r):
        # Guard: clamp r into valid range just in case
        r = max(0, min(r, H - 1))
        col_start = max(0, side_cut)
        col_end   = max(col_start + 1, W - side_cut)
        return float(np.var(arr[r, col_start:col_end]))

    # ── Refine top boundary ───────────────────────────────────────────────
    scan_top_end = min(top_cut + int(H * 0.10), H - 1)
    refined_top  = top_cut
    for r in range(top_cut, scan_top_end):
        if row_var(r) < 300:
            refined_top = r
            break

    # ── Refine bottom boundary ────────────────────────────────────────────
    bottom_start     = H - 1 - bottom_cut          # start scanning upward from here
    bottom_scan_stop = max(refined_top + 1,
                           bottom_start - int(H * 0.10))
    refined_bottom   = bottom_start

    for r in range(bottom_start, bottom_scan_stop, -1):
        if row_var(r) < 300:
            refined_bottom = r
            break

    # ── Build zone ────────────────────────────────────────────────────────
    x = max(0, side_cut)
    y = max(0, refined_top)
    w = max(1, W - 2 * side_cut)
    h = max(1, refined_bottom - refined_top)

    return (x, y, w, h)


def crop_zone(img: Image.Image, zone: tuple = None) -> tuple:
    """Crop to zone (auto-detect if None). Returns (cropped_img, zone)."""
    if zone is None:
        zone = auto_content_zone(img)
    x, y, w, h = zone
    return img.crop((x, y, x + w, y + h)), zone
