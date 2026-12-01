"""
reporter.py  —  HTML report: language × view matrix + per-step drill-down
"""

import os, base64, time
from io import BytesIO
from PIL import Image
import re

STATUS_ICON  = {"PASS": "✅", "FAIL": "❌", "LOW_CONFIDENCE": "⚠️", "ERROR": "💥"}
STATUS_COLOR = {
    "PASS":           ("#16a34a", "#dcfce7"),
    "FAIL":           ("#dc2626", "#fee2e2"),
    "LOW_CONFIDENCE": ("#d97706", "#fef9c3"),
    "ERROR":          ("#7c3aed", "#ede9fe"),
}


def _b64(img, max_w=480):
    if img is None: return ""
    w, h = img.size
    if w > max_w:
        img = img.resize((max_w, int(h * max_w / w)), Image.LANCZOS)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def generate_report(results, languages, views, output_dir, run_name=None, trend=None):
    os.makedirs(output_dir, exist_ok=True)
    run_name  = run_name or time.strftime("run_%Y%m%d_%H%M%S")
    html_path = os.path.join(output_dir, f"{run_name}.html")

    # Aggregate
    all_view_results = [results[l][v] for l in languages for v in views
                        if l in results and v in results[l]]
    total  = len(all_view_results)
    by_s   = {s: sum(1 for r in all_view_results if r.get("summary_status") == s)
              for s in ("PASS", "FAIL", "LOW_CONFIDENCE", "ERROR")}
    # Step-level totals (the number the trend chart also uses)
    def _step_checks(vr):
        return list(vr.get("steps", [])) + ([vr["final"]] if vr.get("final") else [])
    def _count(checks):
        c = {"PASS": 0, "FAIL": 0, "LOW_CONFIDENCE": 0, "ERROR": 0, "OTHER": 0}
        for r in checks:
            if not r: continue
            st = r.get("status")
            c[st if st in c else "OTHER"] += 1
        c["TOTAL"] = sum(c.values())
        return c
    step_tot = _count([r for vr in all_view_results for r in _step_checks(vr)])
    prate  = (f"{step_tot['PASS']/step_tot['TOTAL']*100:.1f}%" if step_tot["TOTAL"]
              else "N/A")
    views_ok = by_s["PASS"]

    lang_summary = {}
    for lang in languages:
        vrs = [results[lang][v] for v in views if lang in results and v in results[lang]]
        lc = _count([r for vr in vrs for r in _step_checks(vr)])
        lang_summary[lang] = {
            "pass":  sum(1 for r in vrs if r.get("summary_status") == "PASS"),
            "total": len(vrs),
            "steps": lc,
        }

    # ── HTML ─────────────────────────────────────────────────────────────
    h = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<title>HMI Language Report — {run_name}</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:'Segoe UI',Arial,sans-serif;background:#f0f2f5;color:#1a1a2e}}
header{{background:linear-gradient(135deg,#1a1a2e,#16213e);color:#fff;padding:26px 34px}}
header h1{{font-size:1.45rem;font-weight:700}}
header p{{font-size:.8rem;opacity:.6;margin-top:4px}}
.summary{{display:flex;gap:12px;padding:18px 34px;flex-wrap:wrap}}
.stat{{background:#fff;border-radius:10px;padding:12px 20px;flex:1;min-width:110px;
       box-shadow:0 1px 4px rgba(0,0,0,.07);text-align:center}}
.stat .num{{font-size:1.8rem;font-weight:700}}
.stat .lbl{{font-size:.7rem;color:#888;margin-top:2px;text-transform:uppercase;letter-spacing:.4px}}
.cp{{color:#16a34a}}.cf{{color:#dc2626}}.cl{{color:#d97706}}.ce{{color:#7c3aed}}.ct{{color:#2563eb}}
.cards{{display:flex;gap:12px;padding:0 34px 18px;flex-wrap:wrap}}
.card{{background:#fff;border-radius:10px;padding:12px 18px;flex:1;min-width:150px;
       box-shadow:0 1px 4px rgba(0,0,0,.07)}}
.card h3{{font-size:.88rem;font-weight:600;margin-bottom:6px}}
.bar{{height:7px;border-radius:99px;background:#e5e7eb;overflow:hidden;margin-bottom:4px}}
.bar-fill{{height:100%;background:#16a34a;border-radius:99px}}
.card p{{font-size:.7rem;color:#888}}
.sec{{margin:0 34px 26px}}
.sec h2{{font-size:.95rem;font-weight:700;margin-bottom:10px}}
.mwrap{{overflow-x:auto}}
table.m{{border-collapse:collapse;width:100%;background:#fff;border-radius:12px;
         overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.07)}}
table.m th{{background:#1a1a2e;color:#fff;padding:9px 13px;font-size:.75rem;
            font-weight:600;text-align:left;white-space:nowrap}}
table.m td{{padding:7px 11px;border-bottom:1px solid #f1f5f9;font-size:.78rem;vertical-align:top}}
table.m td.vn{{font-weight:500;white-space:nowrap;padding-left:14px;color:#374151}}
table.m tr:last-child td{{border-bottom:none}}
/* Cell badge */
.badge{{display:inline-flex;align-items:center;gap:4px;padding:3px 9px;
        border-radius:99px;font-size:.72rem;font-weight:700;cursor:pointer;
        white-space:nowrap;transition:opacity .15s}}
.badge:hover{{opacity:.75}}
.bsub{{font-weight:500;font-size:.68rem;opacity:.9;border-left:1px solid currentColor;
       padding-left:6px;margin-left:2px}}
/* Step list inside expanded cell */
.steps-panel{{display:none;margin-top:8px;border-top:1px solid #e5e7eb;padding-top:8px}}
.steps-panel.open{{display:block}}
.step-row{{display:flex;align-items:flex-start;gap:6px;padding:4px 0;
           border-bottom:1px solid #f8fafc;font-size:.72rem}}
.step-row:last-child{{border-bottom:none}}
.step-icon{{flex-shrink:0;width:18px;text-align:center}}
.step-info{{flex:1;min-width:0}}
.step-action{{font-weight:600;color:#374151;white-space:nowrap;overflow:hidden;
              text-overflow:ellipsis;max-width:260px}}
.step-detail{{
    color:#6b7280;
    margin-top:1px;
    overflow-wrap:anywhere;
    word-break:break-word;
    max-height:72px;
    overflow-y:auto;
    line-height:1.45;
}}
.step-conf{{color:#9ca3af;font-size:.68rem}}
.step-img-toggle{{color:#2563eb;cursor:pointer;font-size:.68rem;text-decoration:underline;
                  display:inline-block;margin-top:2px}}
.step-img{{display:none;margin-top:4px}}
.step-img img{{max-width:100%;border-radius:5px;border:1px solid #e5e7eb}}
.step-img.open{{display:block}}
.step-toggle{{color:#2563eb;cursor:pointer;font-size:.68rem;text-decoration:underline;
              display:inline-block;margin-top:3px;margin-right:10px}}
.step-toggle:hover{{opacity:.7}}
.step-ocr{{display:none;margin-top:5px;background:#1e1e2e;color:#a6e3a1;
           font-family:monospace;font-size:.72rem;padding:8px 10px;
           border-radius:6px;white-space:pre-wrap;word-break:break-word;
           max-height:160px;overflow-y:auto;line-height:1.5}}
.step-ocr.open{{display:block}}
/* Word breakdown panel */
.word-panel{{display:none;margin-top:6px;padding:8px 10px;background:#f8fafc;
             border:1px solid #e5e7eb;border-radius:6px}}
.word-panel.open{{display:block}}
.word-panel .wp-title{{font-size:.7rem;font-weight:700;color:#374151;
                        text-transform:uppercase;letter-spacing:.4px;margin-bottom:6px}}
.word-panel .wp-explanation{{font-size:.72rem;color:#6b7280;margin-bottom:8px;
                              line-height:1.5;font-style:italic}}
.word-grid{{display:flex;flex-wrap:wrap;gap:4px;margin-bottom:6px}}
.word-chip{{display:inline-flex;flex-direction:column;align-items:center;
            padding:3px 7px;border-radius:5px;font-size:.7rem;font-weight:600;
            border:1px solid transparent}}
.word-chip.good{{background:#dcfce7;color:#166534;border-color:#bbf7d0}}
.word-chip.warn{{background:#fef9c3;color:#854d0e;border-color:#fde68a}}
.word-chip.foreign{{background:#fee2e2;color:#dc2626;border-color:#fecaca}}
.word-chip.ambig{{background:#dbeafe;color:#1e40af;border-color:#bfdbfe}}
.word-chip .wc-conf{{font-size:.62rem;font-weight:400;opacity:.75;margin-top:1px}}
.candidates-bar{{display:flex;gap:4px;flex-wrap:wrap;align-items:center}}
.cand-item{{display:inline-flex;align-items:center;gap:4px;
            padding:2px 8px;border-radius:99px;font-size:.68rem;font-weight:600}}
.cand-item.top{{background:#1a1a2e;color:#fff}}
.cand-item.rest{{background:#e5e7eb;color:#374151}}
/* Button check results */
.btn-check{{margin-top:5px;padding:6px 10px;border-radius:6px;font-size:.72rem;
            border-left:3px solid #e5e7eb}}
.btn-check.pass{{border-color:#16a34a;background:#f0fdf4}}
.btn-check.fail{{border-color:#dc2626;background:#fef2f2}}
.btn-check.low{{border-color:#d97706;background:#fef9c3}}
.btn-check.err{{border-color:#7c3aed;background:#ede9fe}}
.btn-check .bct{{font-weight:700;margin-bottom:2px}}
.btn-check .bcd{{color:#6b7280}}
.color-swatch{{display:inline-block;width:14px;height:14px;border-radius:3px;
               vertical-align:middle;margin:0 3px;border:1px solid rgba(0,0,0,.15)}}
footer{{text-align:center;padding:22px;color:#aaa;font-size:.72rem}}
</style></head><body>
<header>
  <h1>🖥 HMI Language Test Report</h1>
  <p>Run: {run_name} &nbsp;|&nbsp; {time.strftime('%Y-%m-%d %H:%M:%S')} &nbsp;|&nbsp;
     {len(languages)} language(s) × {len(views)} view(s) — per-step checks</p>
</header>

<div class="summary">
  <div class="stat"><div class="num ct">{step_tot['TOTAL']}</div><div class="lbl">Steps Checked</div></div>
  <div class="stat"><div class="num cp">{step_tot['PASS']}</div><div class="lbl">Steps Passed</div></div>
  <div class="stat"><div class="num cf">{step_tot['FAIL']}</div><div class="lbl">Steps Failed</div></div>
  <div class="stat"><div class="num cl">{step_tot['LOW_CONFIDENCE']}</div><div class="lbl">Need Review</div></div>
  <div class="stat"><div class="num ce">{step_tot['ERROR'] + step_tot['OTHER']}</div><div class="lbl">Errors</div></div>
  <div class="stat"><div class="num">{prate}</div><div class="lbl">Step Pass Rate</div></div>
</div>
<div style="padding:0 34px 6px;font-size:.78rem;color:#6b7280">
  Views fully passed: <b>{views_ok} of {total}</b>
  &nbsp;·&nbsp; a view is fully passed only when <u>every</u> step in it passed
  &nbsp;·&nbsp; "Need Review" = language matched but confidence was too low to be sure
</div>

<div class="cards">
"""
    for lang in languages:
        s   = lang_summary[lang]
        sc  = s["steps"]
        pct = int(sc["PASS"] / sc["TOTAL"] * 100) if sc["TOTAL"] else 0
        issues = [f"{sc[k]} {lbl}" for k, lbl in (("FAIL", "failed"),
                  ("LOW_CONFIDENCE", "need review"), ("ERROR", "error")) if sc[k]]
        issue_txt = (" (" + ", ".join(issues) + ")") if issues else ""
        h  += f"""  <div class="card"><h3>{lang}</h3>
  <div class="bar"><div class="bar-fill" style="width:{pct}%"></div></div>
  <p><b>{sc['PASS']} of {sc['TOTAL']} steps passed</b> &nbsp;·&nbsp; {pct}%{issue_txt}</p>
  <p style="font-size:.7rem;color:#6b7280;margin-top:3px">Views fully passed: {s['pass']} of {s['total']}</p></div>\n"""
    h += "</div>\n"

    # ── Trend chart ───────────────────────────────────────────────────────
    if trend and len(trend) > 1:
        # Build SVG sparkline of pass rate over last N runs
        max_pr  = 100
        chart_w = 520
        chart_h = 80
        pad     = 30
        n       = len(trend)
        x_step  = (chart_w - 2*pad) / max(n - 1, 1)

        def cx(i):    return pad + i * x_step
        def cy(pr):   return chart_h - pad - (pr / 100) * (chart_h - 2*pad)

        points = " ".join(f"{cx(i):.1f},{cy(r['pass_rate']):.1f}"
                          for i, r in enumerate(trend))

        # Horizontal grid lines
        grids = "".join(
            f'<line x1="{pad}" y1="{cy(p):.1f}" x2="{chart_w-pad}" y2="{cy(p):.1f}" '
            f'stroke="#e5e7eb" stroke-width="1"/>'
            f'<text x="{pad-4}" y="{cy(p)+4:.1f}" text-anchor="end" '
            f'font-size="9" fill="#9ca3af">{p}%</text>'
            for p in [0, 25, 50, 75, 100]
        )

        # Data points + labels
        dots = ""
        for i, r in enumerate(trend):
            pr  = r["pass_rate"]
            col = "#16a34a" if pr >= 90 else ("#d97706" if pr >= 60 else "#dc2626")
            lbl = r["run_name"].replace("lang_test_", "")[:11]
            dots += (
                f'<circle cx="{cx(i):.1f}" cy="{cy(pr):.1f}" r="4" '
                f'fill="{col}" stroke="white" stroke-width="1.5">'
                f'<title>{lbl}: {pr:.1f}%</title></circle>'
                f'<text x="{cx(i):.1f}" y="{chart_h-2}" text-anchor="middle" '
                f'font-size="8" fill="#9ca3af">{lbl[-8:]}</text>'
            )

        svg = (
            f'<svg viewBox="0 0 {chart_w} {chart_h}" xmlns="http://www.w3.org/2000/svg" '
            f'style="width:100%;max-width:{chart_w}px;height:{chart_h}px">'
            f'{grids}'
            f'<polyline points="{points}" fill="none" stroke="#2563eb" '
            f'stroke-width="2" stroke-linejoin="round"/>'
            f'{dots}'
            f'</svg>'
        )

        h += (
            f'<div class="sec">'
            f'<h2>📈 Pass Rate Trend — last {n} runs</h2>'
            f'<div style="background:white;border-radius:10px;padding:14px 18px;'
            f'box-shadow:0 1px 4px rgba(0,0,0,.07)">'
            f'{svg}'
            f'<div style="font-size:.7rem;color:#9ca3af;margin-top:4px">'
            f'Hover dots for run details. Green ≥ 90% · Orange ≥ 60% · Red &lt; 60%'
            f'</div></div></div>\n'
        )

    # ── Matrix ────────────────────────────────────────────────────────────
    h += '<div class="sec"><h2>📊 Language × View Matrix &nbsp;<small style="font-weight:400;color:#888">— click any cell to expand per-step results</small></h2>'
    h += '<div class="mwrap"><table class="m"><thead><tr>\n'
    h += '  <th style="min-width:130px">View</th>\n'
    for lang in languages:
        h += f'  <th>{lang}</th>\n'
    h += '</tr></thead><tbody>\n'

    uid = 0

    for view in views:
        h += f'<tr>\n  <td class="vn">📱 {view}</td>\n'
        for lang in languages:
            vr = results.get(lang, {}).get(view)
            if vr is None:
                h += '  <td>—</td>\n'; continue

            status = vr.get("summary_status", "ERROR")
            icon   = STATUS_ICON.get(status, "?")
            color, bg = STATUS_COLOR.get(status, ("#888", "#eee"))
            cell_id   = f"c{uid}"; uid += 1

            # Count step statuses for mini-summary
            steps      = vr.get("steps", [])
            final      = vr.get("final")
            all_checks = steps + ([final] if final else [])
            vc         = _count(all_checks)
            n_pass     = vc["PASS"]
            n_total    = vc["TOTAL"]
            _bad = [f"{vc[k]} {lbl}" for k, lbl in (("FAIL", "failed"),
                    ("LOW_CONFIDENCE", "low confidence"), ("ERROR", "error"),
                    ("OTHER", "other")) if vc[k]]
            sub = (f"all {n_total} steps OK" if not _bad
                   else f"{', '.join(_bad)} &middot; {n_pass} of {n_total} steps OK")
            status_label = status.replace("_", " ")

            retried  = vr.get("retried", False)
            nav_err  = "navigation_error" in vr
            retry_badge = ' 🔁' if retried else ''
            nav_badge   = ' 🏠✗' if nav_err else ''

            h += f'  <td>\n'
            h += (f'    <span class="badge" style="background:{bg};color:{color}" '
                  f'onclick="toggle(\'{cell_id}\')">'
                  f'{icon} {status_label}{retry_badge}{nav_badge}'
                  f'<span class="bsub">{sub}</span></span>\n')

            # Expandable step list
            h += f'    <div class="steps-panel" id="{cell_id}">\n'

            # FIX BUG 1: Separate language checks from button checks
            # btn results are in all_checks too — render them separately
            lang_checks = [r for r in all_checks if r and
                           r.get("check_type") not in ("TOGGLE_STATE","STATE_CHANGE","PRESS_FLASH")]
            btn_only    = [r for r in all_checks if r and
                           r.get("check_type") in ("TOGGLE_STATE","STATE_CHANGE","PRESS_FLASH")]

            for r in lang_checks:
                if not r: continue
                s_status = r.get("status", "ERROR")
                s_icon   = STATUS_ICON.get(s_status, "?")
                action   = r.get("action", r.get("context", ""))
                detail   = r.get("detail") or ""   # FIX BUG 8: prevent None rendering

                # --- OCR ---
                ocr_text = (r.get("ocr_text") or "").strip()
                ocr_chars = len(ocr_text)
                ocr_preview = ocr_text[:600] if ocr_text else "(no text extracted)"

                ocr_colored = ocr_preview

                # --- foreign detection ---
                # --- foreign / universal detection ---
                foreign = r.get("foreign_analysis", {})
                foreign_words = foreign.get("foreign_words", []) or []
                universal_words = foreign.get("universal_words", []) or []
                # Universal terms should not also be painted as foreign
                foreign_words = [
                    w for w in foreign_words
                    if w not in universal_words
                ]


                if foreign_words:
                    safe_words = sorted(
                        [w for w in foreign_words if w.strip()],
                        key=len,
                        reverse=True
                    )
                    if safe_words:
                        pattern = r'\b(' + '|'.join(map(re.escape, safe_words)) + r')\b'

                        ocr_colored = re.sub(
                            pattern,
                            lambda m: (
                                f'<span style="color:#dc2626;font-weight:700;'
                                f'background:#fee2e2;padding:2px 6px;border-radius:4px">'
                                f'{m.group(0)}</span>'
                            ),
                            ocr_preview,
                            flags=re.IGNORECASE
                        )
                # ✅ Highlight accepted universal terms in BLUE
                if universal_words:
                    safe_universal = sorted(
                        [w for w in universal_words if w.strip()],
                        key=len,
                        reverse=True
                    )
                    if safe_universal:
                        pattern = r'\b(' + '|'.join(map(re.escape, safe_universal)) + r')\b'

                        ocr_colored = re.sub(
                            pattern,
                            lambda m: (
                                f'<span style="color:#1e40af;font-weight:700;'
                                f'background:#dbeafe;padding:2px 6px;border-radius:4px">'
                                f'{m.group(0)}</span>'
                            ),
                            ocr_colored,
                            flags=re.IGNORECASE
                        )

                # --- detail highlight ---
                # --- detail highlight ---
                detail_colored = detail

                if foreign_words and detail:
                    safe_words = sorted(
                        [w for w in foreign_words if w.strip()],
                        key=len,
                        reverse=True
                    )

                    if safe_words:
                        pattern = r'\b(' + '|'.join(map(re.escape, safe_words)) + r')\b'

                        detail_colored = re.sub(
                            pattern,
                            lambda m: (
                                f'<span style="color:#dc2626;font-weight:700;'
                                f'background:#fee2e2;padding:2px 6px;border-radius:4px">'
                                f'{m.group(0)}</span>'
                            ),
                            detail,
                            flags=re.IGNORECASE
                        )
                # ✅ Highlight accepted universal terms in detail BLUE
                if universal_words and detail_colored:
                    safe_universal = sorted(
                        [w for w in universal_words if w.strip()],
                        key=len,
                        reverse=True
                    )
                    if safe_universal:
                        pattern = r'\b(' + '|'.join(map(re.escape, safe_universal)) + r')\b'

                        detail_colored = re.sub(
                            pattern,
                            lambda m: (
                                f'<span style="color:#1e40af;font-weight:700;'
                                f'background:#dbeafe;padding:2px 6px;border-radius:4px">'
                                f'{m.group(0)}</span>'
                            ),
                            detail_colored,
                            flags=re.IGNORECASE
                        )

                conf     = f"{r['confidence']:.0%}" if r.get("confidence") else "—"
                detected = r.get("detected", "—")
                img_b64   = _b64(r.get("screenshot"))
                img_id    = f"i{uid}";   uid += 1
                ocr_id    = f"o{uid}";   uid += 1
                word_id   = f"w{uid}";   uid += 1
                words     = r.get("words", [])
                analysis  = r.get("word_analysis", {})
                ambig_set = {w["text"] for w in analysis.get("ambiguous_words", [])}
                low_set   = {w["text"] for w in analysis.get("low_ocr_words",   [])}

                # Screenshot toggle
                if img_b64:
                    img_html = (
                        f'<span class="step-toggle" onclick="toggleEl(\'{img_id}\')">'
                        f'📷 screenshot</span>'
                        f'<div class="step-img" id="{img_id}">'
                        f'<img src="data:image/png;base64,{img_b64}"></div>'
                    )
                else:
                    img_html = ""

                # OCR raw text toggle
                ocr_label_color = "#16a34a" if ocr_chars >= 25 else "#dc2626"
                ocr_html = (
                    f'<span class="step-toggle" onclick="toggleEl(\'{ocr_id}\')">'
                    f'🔤 OCR text '
                    f'<span style="color:{ocr_label_color};font-weight:700">'
                    f'({ocr_chars} chars)</span></span>'
                    f'<div class="step-ocr" id="{ocr_id}">{ocr_colored}</div>'
                )

                # Word chips
                chips_html = ""
                for w in words:
                    txt = w["text"]
                    wconf = w["confidence"]

                    if txt in foreign_words:
                        cls = "foreign"
                        tip = "Foreign / untranslated word"

                    elif txt in universal_words:
                        cls = "ambig"
                        tip = "Accepted universal/shared term"

                    elif txt in ambig_set and txt in low_set:
                        cls = "warn"; tip = "Low OCR conf + ambiguous term"
                    elif txt in ambig_set:
                        cls = "ambig"; tip = "Shared across multiple languages"
                    elif txt in low_set:
                        cls = "warn"; tip = "Low OCR confidence"
                    else:
                        cls = "good"; tip = "OK"
                    chips_html += (
                        f'<span class="word-chip {cls}" title="{tip}">'
                        f'{txt}<span class="wc-conf">{wconf:.0%}</span></span>'
                    )

                # Language candidate bar
                cands = analysis.get("competing_languages", r.get("candidates", []))
                cands_html = ""
                for i, (clang, cprob) in enumerate(cands[:5]):
                    cls = "top" if i == 0 else "rest"
                    cands_html += f'<span class="cand-item {cls}">{clang} {cprob:.0%}</span>'

                explanation = analysis.get("explanation", "")
                legend = (
                    '<span class="word-chip good" style="pointer-events:none">'
                    'word <span class="wc-conf">conf</span></span> OK &nbsp;'
                    '<span class="word-chip foreign" style="pointer-events:none">'
                    'word <span class="wc-conf">conf</span></span> foreign / untranslated &nbsp;'
                    '<span class="word-chip warn" style="pointer-events:none">'
                    'word <span class="wc-conf">conf</span></span> low OCR confidence &nbsp;'
                    '<span class="word-chip ambig" style="pointer-events:none">'
                    'word <span class="wc-conf">conf</span></span> accepted universal / ambiguous'
                )

                word_html = (
                    f'<span class="step-toggle" onclick="toggleEl(\'{word_id}\')">'
                    f'🔍 word breakdown</span>'
                    f'<div class="word-panel" id="{word_id}">'
                    f'<div class="wp-title">Why this confidence?</div>'
                    f'<div class="wp-explanation">{explanation}</div>'
                    f'<div class="wp-title">Language candidates</div>'
                    f'<div class="candidates-bar" style="margin-bottom:8px">{cands_html}</div>'
                    f'<div class="wp-title">Per-word (OCR confidence)</div>'
                    f'<div class="word-grid">{chips_html if chips_html else "(no words)"}</div>'
                    f'<div style="font-size:.65rem;color:#9ca3af;margin-top:4px">{legend}</div>'
                    f'</div>'
                )

                h += (
                    f'      <div class="step-row">\n'
                    f'        <div class="step-icon">{s_icon}</div>\n'
                    f'        <div class="step-info">\n'
                    f'          <div class="step-action" title="{action}">{action[:55]}</div>\n'
                    f'          <div class="step-detail">{detail_colored}</div>\n'
                    f'          <div class="step-conf">'
                    f'detected: <b>{detected}</b> &nbsp;|&nbsp; conf: <b>{conf}</b></div>\n'
                )

                # Latin contamination badge (only for non-Latin languages)
                contam = r.get("latin_contamination", {})
                if contam.get("status") in ("PASS", "FAIL"):
                    c_status = contam["status"]
                    c_color  = "#16a34a" if c_status == "PASS" else "#dc2626"
                    c_bg     = "#dcfce7" if c_status == "PASS" else "#fee2e2"
                    c_icon   = "✅" if c_status == "PASS" else "❌"
                    c_ratio  = contam.get("latin_ratio", 0)
                    c_words  = contam.get("non_universal_latin", [])
                    h += (
                        f'          <div style="margin-top:4px;padding:4px 8px;'
                        f'border-radius:5px;background:{c_bg};font-size:.7rem;'
                        f'color:{c_color};font-weight:600">'
                        f'{c_icon} Latin contamination: {c_ratio:.0%} '
                        f'{"— untranslated: " + str(c_words) if c_words else "— all OK"}'
                        f'</div>\n'
                    )

                h += (
                    f'          {ocr_html}\n'
                    f'          {word_html}\n'
                    f'          {img_html}\n'
                    f'        </div>\n'
                    f'      </div>\n'
                )

                # ── Button check results for this step ────────────────────
                # FIX 4: guard against None step_index (END OF VIEW has no step_index)
                current_idx = r.get("step_index")
                btn_checks = [
                    b for b in btn_only
                    if b and current_idx is not None
                    and b.get("step_index") == current_idx
                ]
                for br in btn_checks:
                    bstatus = br.get("status", "ERROR")
                    bcls    = {"PASS":"pass","FAIL":"fail",
                               "LOW_CONFIDENCE":"low","ERROR":"err"}.get(bstatus,"err")
                    bicon   = STATUS_ICON.get(bstatus, "?")
                    btype   = br.get("check_type","").replace("_"," ")
                    bdetail = br.get("detail","")[:140]


                    # Color swatches for toggle/state checks
                    swatches = ""
                    if "dominant_rgb" in br:
                        rgb = br["dominant_rgb"]
                        swatches = (
                            f'<span class="color-swatch" '
                            f'style="background:rgb{rgb}" '
                            f'title="Detected color RGB{rgb}"></span>'
                        )
                    if br.get("state_before") and br.get("state_after"):
                        swatches += (
                            f' &nbsp;{br["state_before"]} → {br["state_after"]}'
                        )
                    copper = br.get("copper_ratio") or br.get("after_copper")
                    grey   = br.get("grey_ratio")   or br.get("after_grey")
                    ratios = ""
                    if copper is not None:
                        ratios = (
                            f'<span style="color:#b45309">copper:{copper:.0%}</span>'
                            f' &nbsp;'
                            f'<span style="color:#6b7280">grey:{grey:.0%}</span>'
                        )

                    h += (
                        f'      <div class="btn-check {bcls}">\n'
                        f'        <div class="bct">{bicon} {btype} {swatches}</div>\n'
                        f'        <div class="bcd">{bdetail}</div>\n'
                        f'        <div class="bcd" style="margin-top:2px">{ratios}</div>\n'
                        f'      </div>\n'
                    )

            # Render any btn checks not matched to a lang step (orphaned)
            rendered_idx = {r.get("step_index") for r in lang_checks if r}
            orphan_btns  = [b for b in btn_only
                            if b and b.get("step_index") not in rendered_idx]
            for br in orphan_btns:
                bstatus = br.get("status","ERROR")
                bcls = {"PASS":"pass","FAIL":"fail","LOW_CONFIDENCE":"low","ERROR":"err"}.get(bstatus,"err")
                bicon = STATUS_ICON.get(bstatus,"?")
                btype = br.get("check_type","").replace("_"," ")
                h += (f'      <div class="btn-check {bcls}">'
                      f'<div class="bct">{bicon} {btype}</div>'
                      f'<div class="bcd">{br.get("detail","")[:140]}</div>'
                      f'</div>\n')

            h += '    </div>\n  </td>\n'
        h += '</tr>\n'

    h += '</tbody></table></div></div>\n'

    h += """<script>
function toggle(id){document.getElementById(id).classList.toggle('open')}
function toggleEl(id){document.getElementById(id).classList.toggle('open')}
</script>
<div style="margin:0 34px 20px;background:#fff;border-radius:10px;
     padding:16px 20px;box-shadow:0 1px 4px rgba(0,0,0,.07)">
<h3 style="font-size:.9rem;font-weight:700;margin-bottom:10px;color:#1a1a2e">📖 Report Legend</h3>
<div style="display:flex;gap:24px;flex-wrap:wrap;font-size:.78rem;color:#374151">
  <div><b style="color:#16a34a">✅ PASS</b> — Correct language detected with high confidence</div>
  <div><b style="color:#dc2626">❌ FAIL</b> — Wrong language or untranslated content detected</div>
  <div><b style="color:#d97706">⚠️ LOW CONFIDENCE</b> — Language matches but confidence below threshold, or too few words</div>
  <div><b>Reading a cell:</b> the badge is the worst step in the view; the text next to it says how many steps had a problem and how many were OK (e.g. "1 low confidence · 23 of 24 steps OK")</div>
  <div><b style="color:#7c3aed">💥 ERROR</b> — Missing recording or setup problem</div>
  <div><span style="background:#fee2e2;color:#dc2626;padding:1px 5px;border-radius:3px;font-weight:700">word</span> Foreign/untranslated word detected</div>
  <div><span style="background:#dbeafe;color:#1e40af;padding:1px 5px;border-radius:3px;font-weight:700">word</span> Accepted universal/brand term (OK, USB, FM…)</div>
</div>
</div>
<footer>HMI Language Test Framework — click any matrix cell to expand per-step results</footer>
</body></html>"""

    with open(html_path, "w", encoding="utf-8") as f:
        f.write(h)
    return html_path
