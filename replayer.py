"""
replayer.py  —  Gesture replay with per-step screenshots + button check support

New: before each TAP, captures a "before" screenshot so button state
     change checks (CHECK_STATE_CHANGED, CHECK_PRESS) can compare before/after.
"""

import subprocess
import os
import time
from config import (
    HOME_RESET_FILE,
    BUTTON_ANIMATION_WAIT,
    BUTTON_POST_ANIMATION_WAIT,
)
from device import screenshot, wait_for_stable


def _adb(cmd: str):
    subprocess.run(cmd, shell=True)


def home_reset(silent: bool = False):
    if not os.path.exists(HOME_RESET_FILE):
        if not silent:
            print(f"  [WARN] No home_reset recording at {HOME_RESET_FILE}")
        return
    if not silent:
        print(f"  → Home reset...")
    parse_and_replay(HOME_RESET_FILE, silent=True, capture_steps=False)


def parse_and_replay(
    filepath:      str,
    silent:        bool = False,
    capture_steps: bool = True,
) -> tuple:
    """
    Replay gestures from a .txt recording.

    Returns:
        (selected_language, steps)

    Each step dict:
    {
        "index":         int,
        "action":        str,
        "screenshot":    PIL Image (stable, after gesture),
        "before_shot":   PIL Image (just before the tap — for button diff),
        "during_shot":   PIL Image (immediately after tap — for press flash),
        "stable_after_s":float,
        "tap_x":         int | None,
        "tap_y":         int | None,
        "button_checks": list of pending check dicts parsed from file,
    }
    """
    selected_language = None
    steps  = []
    regions = {}   # named regions defined with REGION command
    pending_button_checks = []   # CHECK_* lines that follow the next gesture

    if not os.path.exists(filepath):
        raise FileNotFoundError(f"Recording not found: {filepath}")

    with open(filepath, "r", encoding="utf-8") as f:
        lines = [l.strip() for l in f if l.strip() and not l.strip().startswith("#")]

    gesture_index = 0

    def _flush_checks():
        """Return and clear accumulated button check directives."""
        nonlocal pending_button_checks
        c = list(pending_button_checks)
        pending_button_checks = []
        return c

    for line in lines:
        parts = line.split()
        cmd   = parts[0].upper()

        # ── Meta ──────────────────────────────────────────────────────────
        if cmd == "SELECT_LANGUAGE":
            selected_language = parts[1] if len(parts) > 1 else None
            continue

        # ── Named region definition ────────────────────────────────────────
        if cmd == "REGION":
            # REGION <id> <x> <y> <w> <h>
            if len(parts) >= 6:
                rid = parts[1]
                regions[rid] = (int(parts[2]), int(parts[3]),
                                int(parts[4]), int(parts[5]))
            continue

        # ── Button check directives (accumulate until next gesture) ────────
        if cmd in ("CHECK_TOGGLE", "CHECK_STATE_CHANGED", "CHECK_PRESS"):
            pending_button_checks.append({"raw": line, "parts": parts, "regions": dict(regions)})
            continue

        # Skip other CHECK_* (language checks handled elsewhere)
        if cmd.startswith("CHECK_"):
            continue

        # ── WAIT ──────────────────────────────────────────────────────────
        if cmd == "WAIT":
            ms = int(parts[1])
            if not silent:
                print(f"    WAIT {ms}ms")
            time.sleep(ms / 1000)
            continue

        # ── TAP ───────────────────────────────────────────────────────────
        if cmd == "TAP":
            x, y = int(parts[1]), int(parts[2])
            action_str = f"TAP ({x}, {y})"
            checks     = _flush_checks()

            if not silent:
                print(f"    [{gesture_index+1}] {action_str}", end=" ", flush=True)

            # Capture BEFORE screenshot (for button state diff)
            before_shot = screenshot() if capture_steps else None

            _adb(f"adb shell input tap {x} {y}")

            # Capture DURING screenshot (for press flash — within animation window)
            if capture_steps and checks:
                time.sleep(BUTTON_ANIMATION_WAIT)
                during_shot = screenshot()
                time.sleep(BUTTON_POST_ANIMATION_WAIT)
            else:
                during_shot = None

            # Wait for screen to stabilise
            t0 = time.time()
            init = screenshot()
            stable_img = wait_for_stable(init, label=action_str if not silent else "")
            waited = round(time.time() - t0, 2)

            if not silent:
                print(f"→ stable ({waited}s)")

        # ── SWIPE ─────────────────────────────────────────────────────────
        elif cmd == "SWIPE":
            x1, y1, x2, y2, dur = (int(parts[1]), int(parts[2]),
                                    int(parts[3]), int(parts[4]),
                                    max(int(parts[5]), 50))
            action_str = f"SWIPE ({x1},{y1})→({x2},{y2}) {dur}ms"
            checks     = _flush_checks()
            x, y       = x1, y1   # tap_x/y = swipe start

            if not silent:
                print(f"    [{gesture_index+1}] {action_str}", end=" ", flush=True)

            before_shot = screenshot() if capture_steps else None
            _adb(f"adb shell input swipe {x1} {y1} {x2} {y2} {dur}")
            during_shot = None   # swipe press flash not checked

            t0 = time.time()
            init = screenshot()
            stable_img = wait_for_stable(init, label=action_str if not silent else "")
            waited = round(time.time() - t0, 2)

            if not silent:
                print(f"→ stable ({waited}s)")

        else:
            if not silent:
                print(f"    [SKIP] Unknown: {line}")
            continue

        # ── Store step ────────────────────────────────────────────────────
        gesture_index += 1
        steps.append({
            "index":         gesture_index,
            "action":        action_str,
            "screenshot":    stable_img if capture_steps else None,
            "before_shot":   before_shot,
            "during_shot":   during_shot,
            "stable_after_s": waited if capture_steps else 0,
            "tap_x":         x,
            "tap_y":         y,
            "button_checks": checks,
            "regions":       dict(regions),
        })

    return selected_language, steps
