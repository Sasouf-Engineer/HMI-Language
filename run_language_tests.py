"""
run_language_tests.py  —  Full language × view test matrix

New features:
  1. Retry on FAIL     — auto re-run any failing view before writing result
  2. RTL layout check  — verify Arabic/RTL screens actually flipped layout
  3. Recovery detect   — confirm device is at home screen before each view
  4. Result history    — save every run to SQLite for trend tracking

Usage:
  python run_language_tests.py                        # all languages × all views
  python run_language_tests.py --lang French Arabic
  python run_language_tests.py --view home settings
  python run_language_tests.py --lang French --view home settings
  python run_language_tests.py --no-history           # skip DB save
"""

import os
import sys
import glob
import time
import argparse
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

# Force UTF-8 output on Windows (prevents UnicodeEncodeError with emoji in logs)
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr.encoding and sys.stderr.encoding.lower() != "utf-8":
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from config import (
    LANGUAGES, SETUP_DIR, VIEWS_DIR, REPORTS_DIR, HOME_RESET_FILE,
    FAIL_RETRY_COUNT, FAIL_RETRY_SETTLE,
)
from replayer import parse_and_replay, home_reset
from lang_checker import (
    check_step_screenshot, check_view_language,
    preload_readers, ocr_image,
)
from hmi_recovery import (
    check_home_screen, save_ltr_baseline,
    check_rtl_layout, is_rtl_language,
)
from history import save_run, get_trend, get_regression_summary
from reporter import generate_report
from device import screenshot, crop_zone
from button_detector import check_toggle, detect_state_change, detect_press_flash


STATUS_ICON = {"PASS": "✅", "FAIL": "❌", "LOW_CONFIDENCE": "⚠️", "ERROR": "💥"}


# ── Helpers ───────────────────────────────────────────────────────────────────

def available_languages():
    return [n for n in LANGUAGES if os.path.exists(os.path.join(SETUP_DIR, f"{n}.txt"))]


def available_views():
    files = sorted(glob.glob(os.path.join(VIEWS_DIR, "*.txt")))
    return [os.path.splitext(os.path.basename(f))[0] for f in files]


def _banner(text, char="═", width=62):
    print(f"\n{char*width}\n  {text}\n{char*width}")


def _print_check(r, prefix=""):
    icon = STATUS_ICON.get(r.get("status"), "?")
    conf = f"{r['confidence']:.0%}" if r.get("confidence") else "—"
    det  = r.get("detected", "—")
    lbl  = r.get("action", r.get("context", ""))[:45]
    print(f"      {prefix}{icon} {r.get('status','?'):16s}  "
          f"detected={det}  conf={conf}  [{lbl}]")
    if r.get("status") in ("FAIL", "ERROR"):
        print(f"         ↳ {r.get('detail','')[:100]}")


def _resolve_region(parts: list, regions: dict, offset: int = 1) -> tuple:
    """
    Parse a region from check command parts.
    Accepts either a named region id or x y w h integers.
    """
    if len(parts) > offset and parts[offset] in regions:
        return regions[parts[offset]]
    if len(parts) >= offset + 4:
        return (int(parts[offset]),   int(parts[offset+1]),
                int(parts[offset+2]), int(parts[offset+3]))
    return None


def _run_button_checks(step: dict) -> list:
    """
    Execute all button CHECK_* directives attached to a step.
    Returns list of button result dicts.
    """
    results      = []
    before_shot  = step.get("before_shot")
    after_shot   = step.get("screenshot")
    during_shot  = step.get("during_shot")
    tap_x        = step.get("tap_x")
    tap_y        = step.get("tap_y")
    regions      = step.get("regions", {})

    for chk in step.get("button_checks", []):
        parts = chk["parts"]
        cmd   = parts[0].upper()

        # CHECK_TOGGLE <region_or_xywh> <ON|OFF>
        if cmd == "CHECK_TOGGLE":
            region = _resolve_region(parts, regions, offset=1)
            # Expected state is last token
            expected = parts[-1].upper() if parts[-1].upper() in ("ON", "OFF") else "ON"
            if region and after_shot:
                r = check_toggle(after_shot, region, expected)
                r["action"] = f"CHECK_TOGGLE {expected} @ {region}"
                results.append(r)
            else:
                results.append({
                    "check_type": "TOGGLE_STATE", "status": "ERROR",
                    "action": chk["raw"],
                    "detail": "Missing region or screenshot."
                })

        # CHECK_STATE_CHANGED <region_or_xywh>
        elif cmd == "CHECK_STATE_CHANGED":
            region = _resolve_region(parts, regions, offset=1)
            if region and before_shot and after_shot:
                r = detect_state_change(before_shot, after_shot, region)
                r["action"] = f"CHECK_STATE_CHANGED @ {region}"
                results.append(r)
            else:
                results.append({
                    "check_type": "STATE_CHANGE", "status": "ERROR",
                    "action": chk["raw"],
                    "detail": "Missing before/after screenshots or region."
                })

        # CHECK_PRESS <x> <y> [home]
        elif cmd == "CHECK_PRESS":
            px = int(parts[1]) if len(parts) > 1 else tap_x
            py = int(parts[2]) if len(parts) > 2 else tap_y
            is_home = len(parts) > 3 and parts[-1].lower() == "home"
            if during_shot and before_shot:
                r = detect_press_flash(before_shot, during_shot, px, py, is_home)
                r["action"] = f"CHECK_PRESS ({'home' if is_home else 'normal'}) @ ({px},{py})"
                results.append(r)
            else:
                results.append({
                    "check_type": "PRESS_FLASH", "status": "ERROR",
                    "action": chk["raw"],
                    "detail": "No during_shot captured. Ensure CHECK_PRESS follows a TAP."
                })

    return results


# ── Single view execution ────────────────────────────────────────────────────

def _execute_view(view_name, iso_code, lang_name, view_num, total_views) -> dict:
    """
    Run one view: home reset → navigate → per-step checks → final check.
    Does NOT handle retries — caller does that.
    """
    view_file = os.path.join(VIEWS_DIR, f"{view_name}.txt")

    # ── Home reset ────────────────────────────────────────────────────────
    home_reset(silent=False)

    # ── Recovery check: is device actually at home? ───────────────────────
    home_img  = screenshot()
    home_chk  = check_home_screen(home_img)
    if home_chk["status"] == "NAVIGATION_ERROR":
        print(f"    💥 NAVIGATION_ERROR — {home_chk['detail']}")
        return {
            "view": view_name, "lang": lang_name, "iso": iso_code,
            "steps": [], "final": None,
            "summary_status": "ERROR",
            "navigation_error": home_chk["detail"],
            "home_similarity": home_chk["similarity"],
        }
    else:
        print(f"    🏠 Home confirmed (similarity={home_chk['similarity']:.1%})")

    # ── Replay view ───────────────────────────────────────────────────────
    try:
        _, replay_steps = parse_and_replay(
            view_file, silent=False, capture_steps=True
        )
    except FileNotFoundError:
        return {
            "view": view_name, "lang": lang_name, "iso": iso_code,
            "steps": [], "final": None,
            "summary_status": "ERROR",
            "error": f"View file not found: {view_file}",
        }

    # ── Per-step language checks ──────────────────────────────────────────
    step_results = []
    is_rtl = is_rtl_language(iso_code)

    for step in replay_steps:
        if step["screenshot"] is None:
            continue

        r = check_step_screenshot(
            img                = step["screenshot"],
            step_action        = step["action"],
            expected_lang_code = iso_code,
            expected_lang_name = lang_name,
        )
        r["step_index"]   = step["index"]
        r["action"]       = step["action"]
        r["stable_after"] = step["stable_after_s"]

        # ── RTL layout check (Arabic etc.) ────────────────────────────────
        if is_rtl and r.get("words"):
            img_w = step["screenshot"].width
            # Save LTR baseline from English run (first non-RTL language)
            if not is_rtl_language(iso_code):
                save_ltr_baseline(view_name, r["words"], img_w)
            else:
                rtl_result = check_rtl_layout(
                    view_name, r["words"], step["screenshot"]
                )
                r["rtl_check"] = rtl_result
                # If RTL check fails, downgrade step to FAIL
                if rtl_result["status"] == "FAIL" and r["status"] == "PASS":
                    r["status"] = "FAIL"
                    r["detail"] += f" | RTL: {rtl_result['detail']}"

        step_results.append(r)
        _print_check(r)

        # ── Button checks for this step ───────────────────────────────────
        btn_results = _run_button_checks(step)
        for br in btn_results:
            br["step_index"]   = step["index"]
            br["stable_after"] = step["stable_after_s"]
            icon = STATUS_ICON.get(br.get("status"), "?")
            print(f"      {icon} BTN   {br.get('status','?'):16s}  "
                  f"[{br.get('action','')[:50]}]")
            if br.get("status") in ("FAIL", "ERROR"):
                print(f"         ↳ {br.get('detail','')[:100]}")
        step_results.extend(btn_results)

    # ── Final end-of-view check ───────────────────────────────────────────
    final = check_view_language(
        view_name          = view_name,
        expected_lang_code = iso_code,
        expected_lang_name = lang_name,
    )
    final["action"] = "[END OF VIEW]"

    # RTL check on final screenshot too
    if is_rtl and final.get("words"):
        rtl_result = check_rtl_layout(view_name, final["words"], screenshot())
        final["rtl_check"] = rtl_result
        if rtl_result["status"] == "FAIL" and final["status"] == "PASS":
            final["status"] = "FAIL"
            final["detail"] += f" | RTL: {rtl_result['detail']}"

    _print_check(final, prefix="END ")

    # ── Summary: worst status wins ────────────────────────────────────────
    all_statuses = [r["status"] for r in step_results] + [final["status"]]
    priority     = ["ERROR", "FAIL", "LOW_CONFIDENCE", "PASS"]
    summary      = next((s for s in priority if s in all_statuses), "ERROR")

    return {
        "view":             view_name,
        "lang":             lang_name,
        "iso":              iso_code,
        "steps":            step_results,
        "final":            final,
        "summary_status":   summary,
        "home_similarity":  home_chk["similarity"],
    }


# ── View runner with retry ────────────────────────────────────────────────────

def run_view(view_name, iso_code, lang_name, view_num, total_views) -> dict:
    """
    Run a view, retrying up to FAIL_RETRY_COUNT times if result is FAIL.
    Returns the best result (PASS > LOW_CONFIDENCE > FAIL > ERROR).
    """
    print(f"\n  [{view_num}/{total_views}] View: {view_name}")

    best_result = None
    attempts    = FAIL_RETRY_COUNT + 1

    for attempt in range(attempts):
        if attempt > 0:
            print(f"\n    ↻ RETRY {attempt}/{FAIL_RETRY_COUNT} "
                  f"(settling {FAIL_RETRY_SETTLE}s before retry)...")
            time.sleep(FAIL_RETRY_SETTLE)

        result = _execute_view(view_name, iso_code, lang_name, view_num, total_views)
        result["attempt"] = attempt + 1

        # Track best result across retries
        priority = {"PASS": 0, "LOW_CONFIDENCE": 1, "FAIL": 2, "ERROR": 3}
        if (best_result is None or
                priority.get(result["summary_status"], 9) <
                priority.get(best_result["summary_status"], 9)):
            best_result = result

        # Stop retrying if we got PASS or LOW_CONFIDENCE
        if result["summary_status"] in ("PASS", "LOW_CONFIDENCE"):
            if attempt > 0:
                print(f"    ✅ Retry succeeded on attempt {attempt + 1}")
            break

    if best_result["attempt"] > 1 and best_result["summary_status"] != "PASS":
        print(f"    ❌ Still {best_result['summary_status']} after "
              f"{best_result['attempt']} attempt(s)")

    best_result["retried"] = best_result["attempt"] > 1
    return best_result


# ── Main test loop ────────────────────────────────────────────────────────────

def run_all(target_langs=None, target_views=None):
    langs = target_langs or available_languages()
    views = target_views or available_views()

    if not langs:
        print("❌ No language setup recordings found.")
        print("   Record one: python record.py setup French")
        sys.exit(1)
    if not views:
        print("❌ No view recordings found.")
        print("   Record one: python record.py view home")
        sys.exit(1)

    if not os.path.exists(HOME_RESET_FILE):
        print(f"⚠️  No home_reset recording ({HOME_RESET_FILE})")
        print(f"   Record it: python record.py setup home_reset\n")

    _banner(f"HMI Language Test Run  —  {len(langs)} lang × {len(views)} views")

    # Pre-load EasyOCR models before test starts
    iso_codes = [LANGUAGES.get(l, l.lower()[:2]) for l in langs]
    preload_readers(iso_codes)

    results = {}

    for lang_name in langs:
        iso_code = LANGUAGES.get(lang_name, lang_name.lower()[:2])
        results[lang_name] = {}

        _banner(f"LANGUAGE: {lang_name}  ({iso_code})")

        # Clear detection history so previous language doesn't bleed into this one
        # FIX BUG 3: _LAST_DETECTIONS persists across languages causing false FAILs
        try:
            from lang_checker import reset_detection_history
            reset_detection_history()
        except Exception:
            pass

        # Apply language on device
        setup_file = os.path.join(SETUP_DIR, f"{lang_name}.txt")
        print(f"\n  → Applying language setup...")
        try:
            parse_and_replay(setup_file, silent=False, capture_steps=False)
            print(f"  ✓ Language set to {lang_name}")
        except FileNotFoundError:
            print(f"  💥 Setup file missing: {setup_file}")
            for v in views:
                results[lang_name][v] = {
                    "view": v, "lang": lang_name, "iso": iso_code,
                    "steps": [], "final": None, "summary_status": "ERROR",
                    "error": f"Setup recording missing: {setup_file}",
                }
            continue

        # Run each view (with retry)
        for i, view_name in enumerate(views, 1):
            vr = run_view(
                view_name   = view_name,
                iso_code    = iso_code,
                lang_name   = lang_name,
                view_num    = i,
                total_views = len(views),
            )
            results[lang_name][view_name] = vr

            # Save LTR baselines from non-RTL languages for later RTL comparison
            if not is_rtl_language(iso_code):
                for step in vr.get("steps", []):
                    if step.get("words") and step.get("screenshot"):
                        save_ltr_baseline(
                            view_name, step["words"],
                            step["screenshot"].width
                        )

    return results, langs, views


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lang",       nargs="+")
    parser.add_argument("--view",       nargs="+")
    parser.add_argument("--no-history", action="store_true",
                        help="Skip saving results to history database")
    args = parser.parse_args()

    target_langs = None
    if args.lang:
        # Build a case-insensitive lookup map: "english" → "English"
        lang_map = {k.lower(): k for k in LANGUAGES}
        target_langs = []
        unknown = []
        for l in args.lang:
            matched = lang_map.get(l.lower())
            if matched:
                target_langs.append(matched)   # use correctly-cased name
            else:
                unknown.append(l)
        if unknown:
            print(f"[WARN] Unknown languages (not in config): {unknown}")
            print(f"       Available: {list(LANGUAGES.keys())}")

    t0 = time.time()
    results, langs, views = run_all(target_langs, args.view)
    elapsed = time.time() - t0

    run_name  = time.strftime("lang_test_%Y%m%d_%H%M%S")

    # ── Save to history DB ────────────────────────────────────────────────
    run_id = None
    if not args.no_history:
        run_id = save_run(run_name, results, langs, views, elapsed)
        regressions = get_regression_summary(run_id)
        if regressions:
            print(f"\n  ⚠️  REGRESSIONS vs previous run:")
            for r in regressions:
                print(f"     {r['language']:10s} / {r['view']:15s} "
                      f"{r['prev_statuses']} → {r['curr_statuses']}")
        else:
            print(f"\n  ✅ No regressions vs previous run.")

    # ── Generate HTML report ──────────────────────────────────────────────
    trend   = get_trend(10) if not args.no_history else []
    html_path = generate_report(
        results, langs, views, REPORTS_DIR, run_name, trend=trend
    )

    # ── Console summary ───────────────────────────────────────────────────
    _banner("TEST RUN COMPLETE", "─")
    for lang in langs:
        lang_views = results.get(lang, {})
        passed  = sum(1 for v in lang_views.values() if v.get("summary_status") == "PASS")
        retried = sum(1 for v in lang_views.values() if v.get("retried"))
        total   = len(lang_views)
        icon    = "✅" if passed == total else ("⚠️" if passed > 0 else "❌")
        retry_s = f"  ({retried} retried)" if retried else ""
        print(f"  {icon} {lang:12s}  {passed}/{total} PASS{retry_s}")
    print(f"\n  Duration : {elapsed:.1f}s")
    print(f"  Report  → {html_path}\n")


if __name__ == "__main__":
    main()
