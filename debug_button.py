"""
debug_button.py  —  Interactive tool to measure button colors on your HMI.

Run this while the screen you want to analyse is visible.
It shows you the exact HSV values of any region so you can tune config.py.

Usage:
  python debug_button.py                    # analyse full screen
  python debug_button.py 800 300 200 80     # analyse specific region (x y w h)
  python debug_button.py --scan             # scan entire screen for copper regions

Output:
  debug_button_full.png    — full screenshot
  debug_button_region.png  — cropped region (if specified)
  Console: HSV stats + whether config thresholds match
"""

import sys
import numpy as np
from PIL import Image, ImageDraw
from device import screenshot
from button_detector import _to_hsv, _copper_mask, _grey_mask, _white_mask, find_all_on_buttons
import config

print("Taking screenshot...")
img = screenshot()
W, H = img.size
print(f"Screen: {W}x{H}")

# ── Parse args ────────────────────────────────────────────────────────────────
scan_mode = "--scan" in sys.argv
args = [a for a in sys.argv[1:] if not a.startswith("--")]

if len(args) == 4:
    region = (int(args[0]), int(args[1]), int(args[2]), int(args[3]))
    x, y, w, h = region
    crop = img.crop((x, y, x+w, y+h))
    print(f"\nAnalysing region: x={x} y={y} w={w} h={h}")
else:
    crop   = img
    region = (0, 0, W, H)
    print("\nAnalysing full screen")

# ── Color analysis ────────────────────────────────────────────────────────────
arr = np.array(crop.convert("RGB"))
hsv = _to_hsv(crop)

h_ch = hsv[..., 0]
s_ch = hsv[..., 1]
v_ch = hsv[..., 2]

copper_mask = _copper_mask(hsv)
grey_mask   = _grey_mask(hsv)
white_mask  = _white_mask(hsv)
total       = hsv.shape[0] * hsv.shape[1]

copper_ratio = float(np.sum(copper_mask)) / total
grey_ratio   = float(np.sum(grey_mask))   / total
white_ratio  = float(np.sum(white_mask))  / total

avg_rgb = tuple(int(x) for x in arr.reshape(-1,3).mean(axis=0))
avg_h   = float(h_ch.mean())
avg_s   = float(s_ch.mean())
avg_v   = float(v_ch.mean())

print(f"\n{'─'*50}")
print(f"  Average RGB  : {avg_rgb}")
print(f"  Average HSV  : H={avg_h:.1f}°  S={avg_s:.2f}  V={avg_v:.2f}")
print(f"{'─'*50}")
print(f"  Copper ratio : {copper_ratio:.1%}  (threshold: ≥{config.BUTTON_COLOR_PIXEL_RATIO:.0%})")
print(f"  Grey   ratio : {grey_ratio:.1%}  (threshold: ≥{config.BUTTON_COLOR_PIXEL_RATIO:.0%})")
print(f"  White  ratio : {white_ratio:.1%}")
print(f"{'─'*50}")

# State verdict
if copper_ratio >= config.BUTTON_COLOR_PIXEL_RATIO:
    print(f"  → Detected state: ON  (copper) ✓")
elif grey_ratio >= config.BUTTON_COLOR_PIXEL_RATIO:
    print(f"  → Detected state: OFF (grey)   ✓")
elif white_ratio >= 0.25:
    print(f"  → Detected state: PRESS FLASH (white)")
else:
    print(f"  → Detected state: UNKNOWN")
    print(f"\n  💡 Tuning hints:")
    print(f"     Your avg H={avg_h:.1f}°  — COPPER_HUE range is "
          f"{config.COPPER_HUE_MIN}–{config.COPPER_HUE_MAX}°")
    print(f"     Your avg S={avg_s:.2f}  — COPPER_SAT_MIN is {config.COPPER_SAT_MIN}")
    print(f"     Your avg V={avg_v:.2f}  — COPPER_VAL_MIN is {config.COPPER_VAL_MIN}")
    print(f"     If this IS a copper button, try:")
    if avg_h < config.COPPER_HUE_MIN:
        print(f"       COPPER_HUE_MIN = {int(avg_h) - 5}")
    if avg_h > config.COPPER_HUE_MAX:
        print(f"       COPPER_HUE_MAX = {int(avg_h) + 5}")
    if avg_s < config.COPPER_SAT_MIN:
        print(f"       COPPER_SAT_MIN = {avg_s - 0.05:.2f}")

# ── Scan mode: find all ON buttons ───────────────────────────────────────────
if scan_mode:
    print(f"\n{'─'*50}")
    print("  Scanning screen for all ON (copper) button regions...")
    regions = find_all_on_buttons(img)
    print(f"  Found {len(regions)} region(s):")
    for r in regions:
        print(f"    REGION  {r[0]} {r[1]} {r[2]} {r[3]}")

    # Draw all found regions on screenshot
    annotated = img.copy()
    draw = ImageDraw.Draw(annotated)
    for r in regions:
        rx, ry, rw, rh = r
        draw.rectangle([rx, ry, rx+rw, ry+rh], outline="lime", width=3)
        draw.text((rx+3, ry+3), "ON", fill="lime")
    annotated.save("debug_button_scan.png")
    print(f"\n  Saved: debug_button_scan.png  (green boxes = detected ON regions)")

# ── Save annotated images ─────────────────────────────────────────────────────
# Annotate full screenshot with the analysed region
annotated_full = img.copy()
draw = ImageDraw.Draw(annotated_full)
rx, ry, rw, rh = region
draw.rectangle([rx, ry, rx+rw, ry+rh], outline="red", width=3)

# Color-coded pixel overlay: copper=orange, grey=blue, white=yellow
overlay = Image.new("RGBA", crop.size, (0,0,0,0))
ov_arr  = np.zeros((*hsv.shape[:2], 4), dtype=np.uint8)
ov_arr[copper_mask] = [255, 140,   0, 120]   # orange = copper
ov_arr[grey_mask]   = [100, 100, 255, 100]   # blue   = grey
ov_arr[white_mask]  = [255, 255,   0, 100]   # yellow = white
overlay = Image.fromarray(ov_arr, "RGBA")

crop_rgba = crop.convert("RGBA")
crop_rgba.paste(overlay, mask=overlay)
crop_rgba.convert("RGB").save("debug_button_region.png")
annotated_full.save("debug_button_full.png")

print(f"\nSaved:")
print(f"  debug_button_full.png    — full screen with analysed region (red box)")
print(f"  debug_button_region.png  — region with color overlay")
print(f"    orange=copper  blue=grey  yellow=white")
print(f"\nTo check a specific button region:")
print(f"  python debug_button.py <x> <y> <w> <h>")
print(f"To scan entire screen for ON buttons:")
print(f"  python debug_button.py --scan")
