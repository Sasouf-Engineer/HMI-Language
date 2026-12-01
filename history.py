"""
history.py  —  SQLite result history + trend data

Stores every test run result so you can track regressions across
software versions / builds over time.

Schema:
  runs   (id, run_name, timestamp, duration_s, total, passed, failed, low_conf, errors)
  checks (id, run_id, language, view, step, status, confidence, detected, ocr_chars, detail)
"""

import sqlite3
import os
import time
from config import REPORTS_DIR

DB_PATH = os.path.join(REPORTS_DIR, "history.db")


def _connect():
    os.makedirs(REPORTS_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create tables if they don't exist."""
    with _connect() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS runs (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            run_name    TEXT NOT NULL,
            timestamp   TEXT NOT NULL,
            duration_s  REAL,
            total       INTEGER,
            passed      INTEGER,
            failed      INTEGER,
            low_conf    INTEGER,
            errors      INTEGER,
            pass_rate   REAL
        );

        CREATE TABLE IF NOT EXISTS checks (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id      INTEGER REFERENCES runs(id),
            language    TEXT,
            view        TEXT,
            step        TEXT,
            status      TEXT,
            confidence  REAL,
            detected    TEXT,
            ocr_chars   INTEGER,
            detail      TEXT
        );
        """)


def save_run(run_name: str, results: dict, languages: list, views: list,
             duration_s: float) -> int:
    """
    Persist a full test run to the database.
    Returns the run_id.
    """
    init_db()

    # Aggregate totals
    all_checks = []
    for lang in languages:
        for view in views:
            vr = results.get(lang, {}).get(view, {})
            steps = vr.get("steps", [])
            final = vr.get("final")
            all_checks += steps
            if final:
                all_checks.append(final)

    total    = len(all_checks)
    passed   = sum(1 for c in all_checks if c.get("status") == "PASS")
    failed   = sum(1 for c in all_checks if c.get("status") == "FAIL")
    low_conf = sum(1 for c in all_checks if c.get("status") == "LOW_CONFIDENCE")
    errors   = sum(1 for c in all_checks if c.get("status") == "ERROR")
    pass_rate = (passed / total * 100) if total else 0.0

    with _connect() as conn:
        cur = conn.execute(
            """INSERT INTO runs
               (run_name, timestamp, duration_s, total, passed, failed, low_conf, errors, pass_rate)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (run_name, time.strftime("%Y-%m-%d %H:%M:%S"), round(duration_s, 1),
             total, passed, failed, low_conf, errors, round(pass_rate, 1))
        )
        run_id = cur.lastrowid

        # Save per-check rows
        rows = []
        for lang in languages:
            for view in views:
                vr    = results.get(lang, {}).get(view, {})
                steps = vr.get("steps", [])
                final = vr.get("final")
                all_v = steps + ([final] if final else [])
                for c in all_v:
                    if not c:
                        continue
                    rows.append((
                        run_id, lang, view,
                        c.get("action", c.get("context", "")),
                        c.get("status", "ERROR"),
                        c.get("confidence", 0.0),
                        c.get("detected", ""),
                        len(c.get("ocr_text", "") or ""),
                        c.get("detail", "")[:300],
                    ))

        conn.executemany(
            """INSERT INTO checks
               (run_id, language, view, step, status, confidence, detected, ocr_chars, detail)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            rows
        )

    print(f"  [DB] Run saved to history (run_id={run_id}, pass_rate={pass_rate:.1f}%)")
    return run_id


def get_trend(last_n: int = 10) -> list:
    """
    Return the last N runs for trend chart.
    Returns list of dicts: {run_name, timestamp, pass_rate, passed, total}
    """
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            """SELECT run_name, timestamp, pass_rate, passed, total, failed, low_conf, errors
               FROM runs ORDER BY id DESC LIMIT ?""",
            (last_n,)
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def get_view_trend(language: str, view: str, last_n: int = 10) -> list:
    """
    Return pass rate history for a specific language+view combination.
    Useful for spotting when a specific view started failing.
    """
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            """SELECT r.run_name, r.timestamp,
                      SUM(CASE WHEN c.status='PASS' THEN 1 ELSE 0 END) as passed,
                      COUNT(*) as total
               FROM checks c
               JOIN runs r ON c.run_id = r.id
               WHERE c.language=? AND c.view=?
               GROUP BY r.id
               ORDER BY r.id DESC LIMIT ?""",
            (language, view, last_n)
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def get_regression_summary(current_run_id: int) -> list:
    """
    Compare current run to the previous run.
    Returns list of {language, view, prev_status, curr_status} for any changes.
    """
    init_db()
    with _connect() as conn:
        # Find the run before current
        prev = conn.execute(
            "SELECT id FROM runs WHERE id < ? ORDER BY id DESC LIMIT 1",
            (current_run_id,)
        ).fetchone()
        if not prev:
            return []
        prev_id = prev["id"]

        # Find view-level status changes
        rows = conn.execute(
            """SELECT c1.language, c1.view,
                      GROUP_CONCAT(DISTINCT c1.status) as prev_statuses,
                      GROUP_CONCAT(DISTINCT c2.status) as curr_statuses
               FROM checks c1
               JOIN checks c2 ON c1.language=c2.language AND c1.view=c2.view
               WHERE c1.run_id=? AND c2.run_id=?
               GROUP BY c1.language, c1.view
               HAVING prev_statuses != curr_statuses""",
            (prev_id, current_run_id)
        ).fetchall()

    return [dict(r) for r in rows]
