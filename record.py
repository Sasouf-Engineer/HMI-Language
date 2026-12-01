"""
record.py  —  Record gestures for a view or a language-setup sequence

Usage:
  python record.py view   home          →  records/views/home.txt
  python record.py view   settings      →  records/views/settings.txt
  python record.py setup  French        →  records/setup/French.txt
  python record.py setup  Arabic        →  records/setup/Arabic.txt

View recordings:   navigation gestures to reach and display a screen
Setup recordings:  gestures to open the language menu and select a language
                   First line should be:  SELECT_LANGUAGE <name>

How a gesture is classified (v2):
  * The finger MOVED  (>= RECORD_SWIPE_MIN_DISTANCE_PX from where it landed)
        -> SWIPE x1 y1 x2 y2 <duration_ms>   (fast flick or slow drag, timing kept)
  * The finger STAYED and was down >= RECORD_LONG_PRESS_MS
        -> SWIPE x y x y <duration_ms>       (a long press; adb replays it as one)
  * Otherwise
        -> TAP x y                           (position where the finger landed)
  Duration comes from the device's own event timestamps (getevent -t), not from
  the PC clock, so USB/adb latency can no longer turn a swipe into a tap.
  A '# ...' comment above each gesture shows distance, duration and speed.
"""

import math
import re
import subprocess
import time
import sys
import os
import config
from config import DEVICE, VIEWS_DIR, SETUP_DIR

# Tunables (override in config.py)
SWIPE_MIN_DISTANCE_PX = getattr(config, "RECORD_SWIPE_MIN_DISTANCE_PX", 30)
LONG_PRESS_MS         = getattr(config, "RECORD_LONG_PRESS_MS", 500)
MIN_SWIPE_MS          = 50     # the replayer clamps to this anyway


def hex_to_int(h):
    return int(h, 16)


def get_screen_size():
    out = subprocess.check_output(["adb", "shell", "wm", "size"]).decode()
    size = out.split(":")[-1].strip()
    w, h = map(int, size.split("x"))
    return w, h


_TS_RE = re.compile(r"^\[\s*(\d+\.\d+)\]")


class GestureParser:
    """
    Turns a `getevent -lt` line stream into TAP / SWIPE actions.
    Pure logic (no adb), so it can be unit-tested with a fake event stream.
    Only the first finger (slot 0) is tracked; extra fingers are ignored.
    """

    def __init__(self):
        self.slot = 0
        self.cur_x = self.cur_y = None
        self.touching = False
        self.down_t = None
        self.last_t = None
        self.path = []          # [(t, x, y)] sampled on every SYN_REPORT

    def _reset(self):
        self.touching = False
        self.down_t = None
        self.path = []

    def feed(self, line: str):
        """Feed one line. Returns (action, info) when a gesture ends, else None."""
        line = line.strip()
        m = _TS_RE.match(line)
        t = float(m.group(1)) if m else (self.last_t if self.last_t is not None else time.time())
        self.last_t = t
        parts = line.split()
        if not parts:
            return None
        val = parts[-1]

        if "ABS_MT_SLOT" in line:
            self.slot = hex_to_int(val)
            return None
        if self.slot != 0:
            return None                      # ignore 2nd+ finger

        if "ABS_MT_POSITION_X" in line:
            self.cur_x = hex_to_int(val)
        elif "ABS_MT_POSITION_Y" in line:
            self.cur_y = hex_to_int(val)
        elif "ABS_MT_TRACKING_ID" in line:
            if val.lower() == "ffffffff":
                return self._finish(t)
            self._reset()
            self.touching = True
            self.down_t = t
        elif "SYN_REPORT" in line:
            if self.touching and self.cur_x is not None and self.cur_y is not None:
                self.path.append((t, self.cur_x, self.cur_y))
        return None

    def _finish(self, t_up):
        if not self.touching or not self.path:
            self._reset()
            return None
        t0, x0, y0 = self.path[0]
        _, x1, y1 = self.path[-1]
        down = self.down_t if self.down_t is not None else t0
        dur_ms = max(int(round((t_up - down) * 1000)), 0)
        dist = math.hypot(x1 - x0, y1 - y0)
        reach = max(math.hypot(px - x0, py - y0) for _, px, py in self.path)
        speed = dist / (dur_ms / 1000) if dur_ms > 0 else 0.0
        self._reset()

        info = f"dist={dist:.0f}px reach={reach:.0f}px time={dur_ms}ms speed={speed:.0f}px/s"
        if max(dist, reach) >= SWIPE_MIN_DISTANCE_PX:
            kind = "fast flick" if speed >= 1500 else ("slow drag" if speed < 400 else "swipe")
            return (f"SWIPE {x0} {y0} {x1} {y1} {max(dur_ms, MIN_SWIPE_MS)}",
                    f"{kind}: {info}")
        if dur_ms >= LONG_PRESS_MS:
            return f"SWIPE {x0} {y0} {x0} {y0} {dur_ms}", f"long press: {info}"
        return f"TAP {x0} {y0}", f"tap: {info}"


def record(kind: str, name: str):
    if kind == "view":
        folder = VIEWS_DIR
        label  = f"VIEW: {name}"
        hint   = "Navigate to the screen you want to test, then Ctrl+C"
    elif kind == "setup":
        folder = SETUP_DIR
        label  = f"SETUP: {name} language selection"
        hint   = "Perform the full sequence to select this language, then Ctrl+C"
    else:
        print(f"Unknown kind '{kind}'. Use: view | setup")
        sys.exit(1)

    os.makedirs(folder, exist_ok=True)
    output_file = os.path.join(folder, f"{name}.txt")

    screen_w, screen_h = get_screen_size()

    print(f"\n{'═'*55}")
    print(f"  Recording: {label}")
    print(f"  Output  → {output_file}")
    print(f"  Screen  : {screen_w}x{screen_h}")
    print(f"  Hint    : {hint}")
    print(f"  Swipe if moved >= {SWIPE_MIN_DISTANCE_PX}px, long press >= {LONG_PRESS_MS}ms")
    print(f"  Press Ctrl+C to stop")
    print(f"{'═'*55}\n")

    proc = subprocess.Popen(
        ["adb", "shell", "getevent", "-lt", DEVICE],
        stdout=subprocess.PIPE, text=True, bufsize=1
    )

    parser = GestureParser()
    count = 0

    with open(output_file, "w", encoding="utf-8") as f:
        f.write(f"# kind: {kind}\n")
        f.write(f"# name: {name}\n")
        f.write(f"# recorded: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"# screen: {screen_w}x{screen_h}\n")

        if kind == "setup":
            f.write(f"SELECT_LANGUAGE {name}\n")
            print(f"  → Auto-wrote: SELECT_LANGUAGE {name}\n")

        f.write("#\n")

        try:
            for line in proc.stdout:
                res = parser.feed(line)
                if res:
                    action, info = res
                    count += 1
                    print(f"  [{count}] {action}    ({info})")
                    f.write(f"# {info}\n{action}\n")
                    f.flush()
        except KeyboardInterrupt:
            proc.terminate()
            print(f"\n✓ Saved {count} actions → {output_file}\n")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    record(sys.argv[1].lower(), sys.argv[2])


# ── Button check helper printed after recording ───────────────────────────────
BUTTON_HELP = """
─────────────────────────────────────────────────────────
  BUTTON CHECK COMMANDS (add manually to the .txt file)
─────────────────────────────────────────────────────────
  After a TAP that toggles a button ON/OFF:

    CHECK_TOGGLE  <x> <y> <w> <h>  <ON|OFF>
      → Verify the button at region is in expected state
      Example: CHECK_TOGGLE 800 300 200 60 ON

    CHECK_STATE_CHANGED  <x> <y> <w> <h>
      → Verify the button state flipped after the tap
        (don't care if ON→OFF or OFF→ON, just that it changed)
      Example: CHECK_STATE_CHANGED 800 300 200 60

    CHECK_PRESS  <x> <y>  [home]
      → Verify press flash happened at the tap point
        Add 'home' at end if it's the home button (expects copper flash)
      Example: CHECK_PRESS 960 540
      Example: CHECK_PRESS 60 1040 home

    REGION  <id>  <x> <y> <w> <h>
      → Define a named region for reuse in multiple CHECK lines
      Example: REGION  wifi_btn  800 300 200 60
               CHECK_TOGGLE  wifi_btn  ON

  TIP: Run  python debug_button.py --scan  to find copper button regions
       Run  python debug_button.py <x> <y> <w> <h>  to inspect a specific area
─────────────────────────────────────────────────────────
"""
