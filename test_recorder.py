"""
test_recorder.py — checks record.py's gesture classification with fake touch streams.
No device needed:   python test_recorder.py
"""
import sys, os, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import record

def ev(t, typ, code, val):
    return f"[{t:12.6f}] /dev/input/event2: {typ:<8} {code:<22} {val:08x}"

def stream(points, t0=100.0, slot_extra=None, y_first=False):
    """points = [(dt_seconds, x, y)] ; finger down at first point, up after last."""
    L = [ev(t0 + points[0][0], "EV_ABS", "ABS_MT_TRACKING_ID", 7)]
    for i, (dt, x, y) in enumerate(points):
        t = t0 + dt
        a = [ev(t, "EV_ABS", "ABS_MT_POSITION_X", x), ev(t, "EV_ABS", "ABS_MT_POSITION_Y", y)]
        L += (a[::-1] if y_first and i == 0 else a)
        L.append(ev(t, "EV_SYN", "SYN_REPORT", 0))
    L.append(ev(t0 + points[-1][0] + 0.001, "EV_ABS", "ABS_MT_TRACKING_ID", 0xffffffff))
    L.append(ev(t0 + points[-1][0] + 0.001, "EV_SYN", "SYN_REPORT", 0))
    return L

def run(lines):
    p = record.GestureParser(); out = []
    for l in lines:
        r = p.feed(l)
        if r: out.append(r)
    return out

def line_path(x0, y0, x1, y1, ms, n=12):
    return [(i/(n-1)*ms/1000, x0+(x1-x0)*i/(n-1), y0+(y1-y0)*i/(n-1)) for i in range(n)]
def ints(pts): return [(t, int(x), int(y)) for t, x, y in pts]

fails = []
def expect(name, got, want):
    """want = 'TAP x y'  or  'SWIPE x1 y1 x2 y2 <ms>' (ms matched within +-5 ms)."""
    ok = False
    if got:
        a, w = got[0][0].split(), want.split()
        ok = a[:len(w)] == w if w[0] == "TAP" or len(w) < 6 else (
            a[:5] == w[:5] and abs(int(a[5]) - int(w[5])) <= 5)
    print(f"  {'OK ' if ok else 'BAD'} {name:42s} -> {got[0][0] if got else None}   [{got[0][1][:22] if got else ''}]")
    if not ok: fails.append(name)

print("Recorder classification:")
expect("plain tap (60ms)",                  run(stream([(0,500,300),(0.06,500,300)])), "TAP 500 300")
expect("tap with 6px finger jitter (90ms)", run(stream([(0,500,300),(0.05,504,303),(0.09,506,302)])), "TAP 500 300")
expect("FAST short flick 220px in 80ms",    run(stream(ints(line_path(900,600,900,380,80)))), "SWIPE 900 600 900 380 80")
expect("very fast tiny swipe 45px in 40ms", run(stream(ints(line_path(300,300,345,300,40)))), "SWIPE 300 300 345 300 50")
expect("slow drag 400px in 1600ms",         run(stream(ints(line_path(200,800,200,400,1600,40)))), "SWIPE 200 800 200 400 1600")
expect("normal scroll 300px in 350ms",      run(stream(ints(line_path(700,700,700,400,350)))), "SWIPE 700 700 700 400 350")
expect("long press 900ms, no movement",     run(stream([(0,640,360),(0.45,640,360),(0.9,641,360)])), "SWIPE 640 360 640 360 900")
expect("tap 350ms (slow tap, still a tap)", run(stream([(0,100,100),(0.35,100,100)])), "TAP 100 100")
expect("Y event arrives before X",          run(stream([(0,420,250),(0.05,420,250)], y_first=True)), "TAP 420 250")
expect("out-and-back swipe (ends near start)", run(stream(ints([(0,500,500),(0.1,500,350),(0.2,500,200),(0.3,500,350),(0.4,505,500)]))), "SWIPE 500 500 505 500 400")

# two fingers: second finger (slot 1) must be ignored, gesture = finger 1 tap
two = [ev(100.0,"EV_ABS","ABS_MT_TRACKING_ID",1), ev(100.0,"EV_ABS","ABS_MT_POSITION_X",300), ev(100.0,"EV_ABS","ABS_MT_POSITION_Y",300), ev(100.0,"EV_SYN","SYN_REPORT",0),
       ev(100.01,"EV_ABS","ABS_MT_SLOT",1), ev(100.01,"EV_ABS","ABS_MT_TRACKING_ID",2), ev(100.01,"EV_ABS","ABS_MT_POSITION_X",900), ev(100.01,"EV_ABS","ABS_MT_POSITION_Y",900), ev(100.01,"EV_SYN","SYN_REPORT",0),
       ev(100.05,"EV_ABS","ABS_MT_TRACKING_ID",0xffffffff), ev(100.05,"EV_ABS","ABS_MT_SLOT",0), ev(100.06,"EV_ABS","ABS_MT_TRACKING_ID",0xffffffff)]
got = run(two); print("  info: second finger ignored ->", got[0][0] if got else None)
expect("second finger ignored", got, "TAP 300 300")

# two gestures back to back keep separate state
seq = stream([(0,100,100),(0.05,100,100)], t0=100.0) + stream(ints(line_path(800,500,800,200,120)), t0=101.0)
r = run(seq); print("  back-to-back:", [a for a,_ in r])
if [a.split()[0] for a,_ in r] != ["TAP","SWIPE"]: fails.append("sequence")

# compare with the OLD rule (duration < 0.2s => TAP at END point)
print("\nOLD recorder on the same fast flick: duration 0.08s < 0.2s => 'TAP 900 380' (a scroll recorded as a tap).")
print("\n" + ("ALL RECORDER CHECKS PASSED" if not fails else f"FAILED: {fails}"))
sys.exit(1 if fails else 0)
