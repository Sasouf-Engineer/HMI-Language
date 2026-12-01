"""
debug_zone.py  —  Take a screenshot and show exactly what zone is being cropped.
Run this WHILE the screen you want to check is visible on the device.

Usage:
  python debug_zone.py
  python debug_zone.py 0.00 0.00   (override top/bottom crop ratio on the fly)

Output:
  debug_zone.png  — full screenshot with the detected content zone drawn as a red rectangle
  debug_cropped.png — the cropped content zone only (what OCR actually sees)
  Prints the exact (x, y, w, h) values so you can paste them into config.py
"""

import sys
import subprocess
import io
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import config
from device import auto_content_zone, screenshot

# Allow overriding ratios from command line: python debug_zone.py 0.05 0.08
if len(sys.argv) == 3:
    config.TOP_CROP_RATIO    = float(sys.argv[1])
    config.BOTTOM_CROP_RATIO = float(sys.argv[2])
    print(f"Overriding: TOP={config.TOP_CROP_RATIO}  BOTTOM={config.BOTTOM_CROP_RATIO}")

print("Taking screenshot...")
img = screenshot()
W, H = img.size
print(f"Screen size: {W} x {H}")
print(f"TOP_CROP_RATIO    = {config.TOP_CROP_RATIO}  → {int(H*config.TOP_CROP_RATIO)}px from top")
print(f"BOTTOM_CROP_RATIO = {config.BOTTOM_CROP_RATIO}  → {int(H*config.BOTTOM_CROP_RATIO)}px from bottom")
print(f"SIDE_CROP_RATIO   = {config.SIDE_CROP_RATIO}  → {int(W*config.SIDE_CROP_RATIO)}px from each side")

zone = auto_content_zone(img)
x, y, w, h = zone
print(f"\nDetected content zone:")
print(f"  x={x}  y={y}  w={w}  h={h}")
print(f"  Top    starts at: y={y}  ({y/H*100:.1f}% from top)")
print(f"  Bottom ends   at: y={y+h}  ({(y+h)/H*100:.1f}% from top  /  {(H-y-h)/H*100:.1f}% from bottom)")

# ── Draw zone on full screenshot ──────────────────────────────────────────────
annotated = img.copy()
draw = ImageDraw.Draw(annotated)

# Red rectangle = detected content zone
draw.rectangle([x, y, x+w, y+h], outline="red", width=4)

# Green lines = raw ratio cuts (before variance refinement)
top_raw    = int(H * config.TOP_CROP_RATIO)
bottom_raw = H - int(H * config.BOTTOM_CROP_RATIO)
draw.line([(0, top_raw),    (W, top_raw)],    fill="lime",  width=2)
draw.line([(0, bottom_raw), (W, bottom_raw)], fill="lime",  width=2)

# Labels
draw.text((10, y + 4),         f"CONTENT TOP  y={y}",   fill="red")
draw.text((10, y + h - 20),    f"CONTENT BOT  y={y+h}", fill="red")
draw.text((10, top_raw + 4),   f"RATIO TOP    y={top_raw}",    fill="lime")
draw.text((10, bottom_raw - 16), f"RATIO BOTTOM y={bottom_raw}", fill="lime")

annotated.save("debug_zone.png")
print("\nSaved: debug_zone.png  (red box = content zone, green lines = raw ratio cuts)")

# ── Save cropped zone ─────────────────────────────────────────────────────────
cropped = img.crop((x, y, x+w, y+h))
cropped.save("debug_cropped.png")
print("Saved: debug_cropped.png  (what OCR actually sees)")

# ── Row variance chart (text) ────────────────────────────────────────────────
print("\nRow variance scan (every 50px) — rows with variance < 300 are treated as 'quiet':")
arr = np.array(img.convert("L"))
side = int(W * config.SIDE_CROP_RATIO)
for r in range(0, H, 50):
    var = float(np.var(arr[r, side:W-side]))
    bar = "█" * min(int(var / 50), 40)
    marker = ""
    if r == y:       marker = "  ← CONTENT TOP"
    if r == y + h:   marker = "  ← CONTENT BOTTOM"
    if r == top_raw: marker = "  ← RATIO TOP CUT"
    if abs(r - bottom_raw) < 50: marker = "  ← RATIO BOTTOM CUT"
    print(f"  row {r:4d}  var={var:8.1f}  {bar}{marker}")

print(f"\nTo fix: adjust TOP_CROP_RATIO and BOTTOM_CROP_RATIO in config.py")
print(f"Or run:  python debug_zone.py <top_ratio> <bottom_ratio>")
print(f"Example: python debug_zone.py 0.05 0.15")
