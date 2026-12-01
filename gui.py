"""
gui.py  —  HMI Language Test GUI with ADB auto-connect
Run with:  python gui.py
Place in the same folder as run_language_tests.py
No extra installs — uses only Python built-in tkinter.

Enhancements vs previous version:
  - ADB device panel: enter IP, connect, auto-ping status
  - Auto-reconnect: checks ADB status every 5s and shows connected/disconnected
  - Device info: shows device model + Android version when connected
  - IP saved to config file so you don't retype it every launch
  - Run button disabled until device is connected
  - Last used IP remembered across sessions
  - Encoding fix for Windows (utf-8 + replace)
  - Report path fix (regex, handles spaces)
"""

import tkinter as tk
from tkinter import ttk, messagebox
import threading, subprocess, sys, os, re, queue, webbrowser, json, time
from pathlib import Path

# ── Paths ──────────────────────────────────────────────────────────────────────
BASE_DIR    = Path(__file__).parent
VIEWS_DIR   = BASE_DIR / "records" / "views"
SETUP_DIR   = BASE_DIR / "records" / "setup"
REPORTS_DIR = BASE_DIR / "reports"
SETTINGS_FILE = BASE_DIR / ".gui_settings.json"

# ── Palette ────────────────────────────────────────────────────────────────────
C = {
    "bg":       "#0F172A", "panel":    "#1E3A5F", "card":    "#162032",
    "border":   "#2D4A6B", "accent":   "#0EA5E9", "success": "#22C55E",
    "fail":     "#EF4444", "warn":     "#F59E0B", "text":    "#F1F5F9",
    "subtext":  "#94A3B8", "disabled": "#334155", "btn":     "#0EA5E9",
    "btn_hov":  "#0284C7", "sel":      "#1D4ED8", "log_bg":  "#080F1A",
    "log_txt":  "#A6E3A1", "green_dk": "#166534", "red_dk":  "#7F1D1D",
}

FT=("Calibri",22,"bold"); FH=("Calibri",13,"bold"); FB=("Calibri",11)
FS=("Calibri",9);          FM=("Consolas",10);       FK=("Calibri",11,"bold")
FC=("Consolas",9)


# ── Helpers ────────────────────────────────────────────────────────────────────

def mk_btn(parent, text, cmd, accent=True, w=16, state="normal"):
    bg  = C["btn"]     if accent else C["panel"]
    hv  = C["btn_hov"] if accent else C["border"]
    fg  = C["text"]
    b   = tk.Button(parent, text=text, command=cmd,
                    bg=bg, fg=fg, activebackground=hv, activeforeground=fg,
                    font=FK, relief="flat", cursor="hand2",
                    padx=12, pady=7, bd=0, highlightthickness=0, width=w,
                    state=state)
    def on_enter(e):
        if str(b["state"]) != "disabled": b.config(bg=hv)
    def on_leave(e):
        if str(b["state"]) != "disabled": b.config(bg=bg)
    b.bind("<Enter>", on_enter)
    b.bind("<Leave>", on_leave)
    b._bg = bg
    return b

def sec_hdr(parent, text):
    f = tk.Frame(parent, bg=C["bg"])
    tk.Label(f, text=text, font=FH, bg=C["bg"], fg=C["accent"]).pack(side="left")
    tk.Frame(f, height=1, bg=C["border"]).pack(
        side="left", fill="x", expand=True, padx=(10,0), pady=8)
    return f

def mk_card(parent, **kw):
    return tk.Frame(parent, bg=C["card"],
                    highlightbackground=C["border"], highlightthickness=1, **kw)

def chk(parent, text, var, cmd=None):
    return tk.Checkbutton(parent, text=text, variable=var, command=cmd,
                          bg=C["card"], fg=C["text"], selectcolor=C["panel"],
                          activebackground=C["card"], activeforeground=C["accent"],
                          font=FB)

def lbox(parent, h=7):
    f  = tk.Frame(parent, bg=C["card"])
    lb = tk.Listbox(f, selectmode="multiple", height=h,
                    bg=C["log_bg"], fg=C["text"],
                    selectbackground=C["sel"], selectforeground=C["text"],
                    font=FB, bd=0, highlightthickness=0, activestyle="none",
                    exportselection=False)   # FIX: don't clear selection on focus loss
    sb = ttk.Scrollbar(f, orient="vertical", command=lb.yview)
    lb.config(yscrollcommand=sb.set)
    lb.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    return f, lb


# ── ADB helpers (run in thread, never block UI) ───────────────────────────────

def _adb(args: list, timeout=6) -> tuple:
    """Run an adb command. Returns (stdout, stderr, returncode)."""
    try:
        r = subprocess.run(
            ["adb"] + args,
            capture_output=True, text=True,
            encoding="utf-8", errors="replace",
            timeout=timeout
        )
        return r.stdout.strip(), r.stderr.strip(), r.returncode
    except FileNotFoundError:
        return "", "adb not found — is Android SDK installed and in PATH?", -1
    except subprocess.TimeoutExpired:
        return "", "adb command timed out", -1


def adb_connect(ip: str) -> dict:
    """Connect to device. Returns {ok, message, device_info}."""
    if not ip:
        return {"ok": False, "message": "No IP address entered.", "device_info": ""}

    out, err, rc = _adb(["connect", ip])
    connected = rc == 0 and ("connected" in out.lower() or "already" in out.lower())

    device_info = ""
    if connected:
        model, _, _  = _adb(["shell", "getprop", "ro.product.model"], timeout=4)
        brand, _, _  = _adb(["shell", "getprop", "ro.product.brand"], timeout=4)
        android, _,_ = _adb(["shell", "getprop", "ro.build.version.release"], timeout=4)
        device_info  = f"{brand} {model}  (Android {android})".strip()

    return {
        "ok":          connected,
        "message":     out or err,
        "device_info": device_info,
    }


def adb_check_connected(ip: str) -> bool:
    """Quick check — is the device still in adb devices list?"""
    out, _, rc = _adb(["devices"], timeout=4)
    if rc != 0:
        return False
    # Look for the IP in the devices list with 'device' (not 'offline')
    for line in out.splitlines():
        if ip and ip in line and "device" in line and "offline" not in line:
            return True
    return False


def adb_disconnect(ip: str):
    _adb(["disconnect", ip], timeout=4)


# ── Settings persistence ───────────────────────────────────────────────────────

def load_settings() -> dict:
    try:
        if SETTINGS_FILE.exists():
            return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {"ip": "172.16.250.248", "auto_connect": True}


def save_settings(data: dict):
    try:
        SETTINGS_FILE.write_text(
            json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass


# ══════════════════════════════════════════════════════════════════════════════
class HMITestGUI:

    ADB_CHECK_INTERVAL_MS = 5000   # how often to auto-check ADB status (ms)

    def __init__(self, root):
        self.root        = root
        self.q           = queue.Queue()
        self.is_running  = False
        self.last_rpt    = None
        self._proc       = None
        self._connected  = False
        self._settings   = load_settings()
        self._adb_job    = None   # after() handle for periodic check

        root.title("HMI Language Test — Automation")
        root.configure(bg=C["bg"])
        root.geometry("1150x800")
        root.minsize(950, 660)

        self._ui()
        self._refresh()
        self._poll()

        # Auto-connect on startup if enabled
        if self._settings.get("auto_connect", True):
            ip = self._settings.get("ip", "")
            if ip:
                self.root.after(600, self._do_connect)

        # Start periodic ADB status checker
        self._schedule_adb_check()

    # ── Settings helpers ───────────────────────────────────────────────────────

    def _save(self):
        self._settings["ip"]           = self.ip_var.get().strip()
        self._settings["auto_connect"] = self.ac_var.get()
        save_settings(self._settings)

    # ── UI construction ────────────────────────────────────────────────────────

    def _ui(self):
        self._header()
        body = tk.Frame(self.root, bg=C["bg"])
        body.pack(fill="both", expand=True)
        lp = tk.Frame(body, bg=C["bg"], width=430)
        lp.pack(side="left", fill="y", padx=(18,10), pady=14)
        lp.pack_propagate(False)
        rp = tk.Frame(body, bg=C["bg"])
        rp.pack(side="left", fill="both", expand=True, padx=(0,18), pady=14)
        self._left(lp)
        self._right(rp)
        self._footer()

    def _header(self):
        h = tk.Frame(self.root, bg=C["panel"], height=62)
        h.pack(fill="x"); h.pack_propagate(False)
        tk.Label(h, text="⚙", font=("Calibri",26),
                 bg=C["panel"], fg=C["accent"]).pack(side="left", padx=(18,6))
        tk.Label(h, text="HMI Language Test Automation",
                 font=FT, bg=C["panel"], fg=C["text"]).pack(side="left")
        # Right side: ADB status indicator
        self.adb_dot  = tk.Label(h, text="●", font=("Calibri",18),
                                  bg=C["panel"], fg=C["fail"])
        self.adb_dot.pack(side="right", padx=(0,16))
        self.adb_lbl  = tk.Label(h, text="Not connected",
                                  font=FB, bg=C["panel"], fg=C["subtext"])
        self.adb_lbl.pack(side="right", padx=(0,4))
        tk.Label(h, text="ADB:", font=FB,
                 bg=C["panel"], fg=C["subtext"]).pack(side="right", padx=(0,2))

    def _left(self, p):
        # ── ADB Connection ────────────────────────────────────────────────────
        sec_hdr(p, "  Device Connection").pack(fill="x", pady=(0,6))
        ac = mk_card(p); ac.pack(fill="x", pady=(0,14))

        # IP row
        ip_row = tk.Frame(ac, bg=C["card"])
        ip_row.pack(fill="x", padx=10, pady=(10,6))
        tk.Label(ip_row, text="IP Address:", font=FB,
                 bg=C["card"], fg=C["subtext"]).pack(side="left")
        self.ip_var = tk.StringVar(value=self._settings.get("ip",""))
        ip_entry = tk.Entry(ip_row, textvariable=self.ip_var,
                            font=FC, bg=C["log_bg"], fg=C["log_txt"],
                            insertbackground=C["accent"],
                            relief="flat", bd=4, width=20)
        ip_entry.pack(side="left", padx=(8,0))
        ip_entry.bind("<Return>", lambda e: self._do_connect())

        # Buttons row
        btn_row = tk.Frame(ac, bg=C["card"])
        btn_row.pack(fill="x", padx=10, pady=(0,6))
        self.conn_btn = mk_btn(btn_row, "⚡ Connect", self._do_connect,
                               accent=True, w=14)
        self.conn_btn.pack(side="left")
        self.disc_btn = mk_btn(btn_row, "✕ Disconnect", self._do_disconnect,
                               accent=False, w=14, state="disabled")
        self.disc_btn.pack(side="left", padx=(8,0))

        # Auto-connect checkbox
        ac_row = tk.Frame(ac, bg=C["card"])
        ac_row.pack(fill="x", padx=10, pady=(0,4))
        self.ac_var = tk.BooleanVar(value=self._settings.get("auto_connect",True))
        chk(ac_row, "Auto-connect on startup", self.ac_var, self._save).pack(side="left")

        # Device info label
        self.dev_lbl = tk.Label(ac, text="No device connected",
                                font=FS, bg=C["card"], fg=C["subtext"])
        self.dev_lbl.pack(anchor="w", padx=10, pady=(0,8))

        # Connection status bar
        self.conn_bar = tk.Frame(ac, height=4, bg=C["fail"])
        self.conn_bar.pack(fill="x")

        # ── Languages ─────────────────────────────────────────────────────────
        sec_hdr(p, "  Languages").pack(fill="x", pady=(0,6))
        lc = mk_card(p); lc.pack(fill="x", pady=(0,12))
        r1 = tk.Frame(lc, bg=C["card"]); r1.pack(fill="x", padx=10, pady=(8,4))
        self.la_var = tk.BooleanVar(value=True)
        chk(r1, "All languages", self.la_var, self._tgl_lang).pack(side="left")
        rf = tk.Label(r1, text="↺ refresh", font=FS,
                      bg=C["card"], fg=C["accent"], cursor="hand2")
        rf.pack(side="right"); rf.bind("<Button-1>", lambda e: self._refresh())
        lf, self.lb_lang = lbox(lc, h=6)
        lf.pack(fill="x", padx=10, pady=(0,4))
        self.lc_lbl = tk.Label(lc, text="", font=FS, bg=C["card"], fg=C["subtext"])
        self.lc_lbl.pack(anchor="e", padx=10, pady=(0,6))

        # ── Views ─────────────────────────────────────────────────────────────
        sec_hdr(p, "  Views").pack(fill="x", pady=(0,6))
        vc = mk_card(p); vc.pack(fill="x", pady=(0,12))
        r2 = tk.Frame(vc, bg=C["card"]); r2.pack(fill="x", padx=10, pady=(8,4))
        self.va_var = tk.BooleanVar(value=True)
        chk(r2, "All views", self.va_var, self._tgl_view).pack(side="left")
        vf, self.lb_view = lbox(vc, h=5)
        vf.pack(fill="x", padx=10, pady=(0,4))
        self.vc_lbl = tk.Label(vc, text="", font=FS, bg=C["card"], fg=C["subtext"])
        self.vc_lbl.pack(anchor="e", padx=10, pady=(0,6))

        # ── Options ───────────────────────────────────────────────────────────
        sec_hdr(p, "  Options").pack(fill="x", pady=(0,6))
        oc = mk_card(p); oc.pack(fill="x")
        self.nh_var = tk.BooleanVar(value=False)
        chk(oc, "Skip history database", self.nh_var).pack(
            anchor="w", padx=10, pady=(8,2))
        tk.Label(oc, text="Reports → reports/", font=FS,
                 bg=C["card"], fg=C["subtext"]).pack(anchor="w", padx=10, pady=(2,2))
        fl = tk.Label(oc, text="📁  Open reports folder", font=FS,
                      bg=C["card"], fg=C["accent"], cursor="hand2")
        fl.pack(anchor="w", padx=10, pady=(0,8))
        fl.bind("<Button-1>", lambda e: self._open_folder())

    def _right(self, p):
        sec_hdr(p, "  Live Log").pack(fill="x", pady=(0,6))
        rc = mk_card(p); rc.pack(fill="both", expand=True)

        tb = tk.Frame(rc, bg=C["card"]); tb.pack(fill="x", padx=8, pady=(8,4))
        self.as_var = tk.BooleanVar(value=True)
        tk.Checkbutton(tb, text="Auto-scroll", variable=self.as_var,
                       bg=C["card"], fg=C["subtext"], selectcolor=C["panel"],
                       activebackground=C["card"], font=FS).pack(side="right", padx=8)
        cl = tk.Label(tb, text="✕ clear", font=FS,
                      bg=C["card"], fg=C["subtext"], cursor="hand2")
        cl.pack(side="right"); cl.bind("<Button-1>", lambda e: self._clr())

        tf = tk.Frame(rc, bg=C["card"]); tf.pack(fill="both", expand=True, padx=8, pady=(0,8))
        self.txt = tk.Text(tf, bg=C["log_bg"], fg=C["log_txt"], font=FM,
                           bd=0, highlightthickness=0, wrap="word", state="disabled")
        ts = ttk.Scrollbar(tf, orient="vertical", command=self.txt.yview)
        self.txt.config(yscrollcommand=ts.set)
        self.txt.pack(side="left", fill="both", expand=True)
        ts.pack(side="right", fill="y")
        self.txt.tag_config("pass", foreground=C["success"])
        self.txt.tag_config("fail", foreground=C["fail"])
        self.txt.tag_config("warn", foreground=C["warn"])
        self.txt.tag_config("info", foreground=C["accent"])
        self.txt.tag_config("dim",  foreground=C["subtext"])

        sf = tk.Frame(rc, bg=C["card"]); sf.pack(fill="x", padx=8, pady=(0,8))
        self.s_pass = tk.Label(sf, text="", font=FS, bg=C["card"], fg=C["success"])
        self.s_fail = tk.Label(sf, text="", font=FS, bg=C["card"], fg=C["fail"])
        self.s_low  = tk.Label(sf, text="", font=FS, bg=C["card"], fg=C["warn"])
        self.s_err  = tk.Label(sf, text="", font=FS, bg=C["card"], fg=C["fail"])
        for w in (self.s_pass, self.s_fail, self.s_low, self.s_err):
            w.pack(side="left", padx=8)

    def _footer(self):
        f = tk.Frame(self.root, bg=C["panel"], height=58)
        f.pack(fill="x", side="bottom"); f.pack_propagate(False)
        self.run_btn = mk_btn(f, "▶  Run Tests", self._run,
                              accent=True, w=18, state="disabled")
        self.run_btn.pack(side="left", padx=18, pady=10)
        self.stp_btn = mk_btn(f, "■  Stop", self._stop, accent=False, w=10)
        self.stp_btn.pack(side="left", pady=10)
        self.stp_btn.config(state="disabled", fg=C["disabled"])
        mk_btn(f, "↺  Refresh", self._refresh,
               accent=False, w=12).pack(side="left", padx=8, pady=10)
        self.op_btn = mk_btn(f, "📄  Open Report", self._open_rpt,
                             accent=False, w=16)
        self.op_btn.pack(side="right", padx=18, pady=10)
        self.op_btn.config(state="disabled", fg=C["disabled"])
        self.rpt_lbl = tk.Label(f, text="No report yet",
                                font=FS, bg=C["panel"], fg=C["subtext"])
        self.rpt_lbl.pack(side="right", padx=(0,8))

    # ── ADB connection logic ───────────────────────────────────────────────────

    def _do_connect(self):
        ip = self.ip_var.get().strip()
        if not ip:
            messagebox.showwarning("No IP", "Please enter the device IP address.")
            return
        self._save()
        self._set_adb_status("Connecting...", C["warn"], busy=True)
        self._log(f"⚡ Connecting to {ip}...", "info")
        threading.Thread(target=self._connect_thread, args=(ip,), daemon=True).start()

    def _connect_thread(self, ip):
        result = adb_connect(ip)
        self.root.after(0, self._on_connect_result, result, ip)

    def _on_connect_result(self, result, ip):
        if result["ok"]:
            self._connected = True
            self._set_adb_status(f"Connected  {ip}", C["success"], busy=False)
            dev = result["device_info"] or ip
            self.dev_lbl.config(text=f"📱  {dev}", fg=C["success"])
            self.conn_bar.config(bg=C["success"])
            self.disc_btn.config(state="normal", fg=C["text"])
            self.conn_btn.config(state="disabled", fg=C["disabled"])
            self.run_btn.config(state="normal", fg=C["text"])
            self._log(f"✅ Connected — {result['device_info'] or ip}", "pass")
        else:
            self._connected = False
            self._set_adb_status("Connection failed", C["fail"], busy=False)
            self.dev_lbl.config(text=f"✕  {result['message'][:60]}", fg=C["fail"])
            self.conn_bar.config(bg=C["fail"])
            self.run_btn.config(state="disabled", fg=C["disabled"])
            self._log(f"❌ Failed: {result['message']}", "fail")
            self._log("   Check: device powered, same network, ADB enabled in dev options", "dim")

    def _do_disconnect(self):
        ip = self.ip_var.get().strip()
        if ip:
            adb_disconnect(ip)
        self._connected = False
        self._set_adb_status("Disconnected", C["subtext"], busy=False)
        self.dev_lbl.config(text="No device connected", fg=C["subtext"])
        self.conn_bar.config(bg=C["disabled"])
        self.conn_btn.config(state="normal", fg=C["text"])
        self.disc_btn.config(state="disabled", fg=C["disabled"])
        self.run_btn.config(state="disabled", fg=C["disabled"])
        self._log("✕ Disconnected", "dim")

    def _set_adb_status(self, text, color, busy=False):
        self.adb_lbl.config(text=text, fg=color if not busy else C["warn"])
        self.adb_dot.config(fg=color if not busy else C["warn"])

    # ── Periodic ADB status check ─────────────────────────────────────────────

    def _schedule_adb_check(self):
        self._adb_job = self.root.after(
            self.ADB_CHECK_INTERVAL_MS, self._periodic_adb_check)

    def _periodic_adb_check(self):
        """Every 5s, silently verify device is still connected."""
        ip = self.ip_var.get().strip()
        if ip and self._connected and not self.is_running:
            threading.Thread(target=self._bg_adb_check, args=(ip,), daemon=True).start()
        self._schedule_adb_check()

    def _bg_adb_check(self, ip):
        still_ok = adb_check_connected(ip)
        if not still_ok and self._connected:
            self.root.after(0, self._on_device_lost)

    def _on_device_lost(self):
        if not self._connected:
            return
        self._connected = False
        self._set_adb_status("Device lost!", C["fail"])
        self.dev_lbl.config(text="⚠  Connection lost — device went offline", fg=C["warn"])
        self.conn_bar.config(bg=C["fail"])
        self.conn_btn.config(state="normal", fg=C["text"])
        self.disc_btn.config(state="disabled", fg=C["disabled"])
        self.run_btn.config(state="disabled", fg=C["disabled"])
        self._log("⚠  Device connection lost — reconnect to continue", "warn")

    # ── Lists ──────────────────────────────────────────────────────────────────

    def _refresh(self):
        for d in (REPORTS_DIR, VIEWS_DIR, SETUP_DIR):
            d.mkdir(parents=True, exist_ok=True)

        self.lb_lang.delete(0, "end")
        # Build case-insensitive map from config so filenames match regardless of case
        from config import LANGUAGES as _LANGS
        lang_map = {k.lower(): k for k in _LANGS}

        raw_langs = sorted([f.stem for f in SETUP_DIR.glob("*.txt")
                            if f.stem.lower() not in ("home_reset", "home")])
        # Normalise to config casing if available, else use file stem as-is
        langs = [lang_map.get(l.lower(), l) for l in raw_langs]
        for l in langs:
            self.lb_lang.insert("end", l)   # exact name matching config
        if self.la_var.get():
            self.lb_lang.select_set(0, "end")
        self.lc_lbl.config(text=f"{len(langs)} language(s) found")
        if not langs:
            self._log("⚠  No language setup files in records/setup/", "warn")

        self.lb_view.delete(0, "end")
        views = sorted([f.stem for f in VIEWS_DIR.glob("*.txt")])
        for v in views:
            self.lb_view.insert("end", v)   # exact stem, no padding
        if self.va_var.get():
            self.lb_view.select_set(0, "end")
        self.vc_lbl.config(text=f"{len(views)} view(s) found")
        if not views:
            self._log("⚠  No view files in records/views/", "warn")

    def _tgl_lang(self):
        if self.la_var.get(): self.lb_lang.select_set(0, "end")
        else: self.lb_lang.selection_clear(0, "end")

    def _tgl_view(self):
        if self.va_var.get(): self.lb_view.select_set(0, "end")
        else: self.lb_view.selection_clear(0, "end")

    def _sel_langs(self):
        return [self.lb_lang.get(i) for i in self.lb_lang.curselection()]

    def _sel_views(self):
        return [self.lb_view.get(i) for i in self.lb_view.curselection()]

    # ── Logging ────────────────────────────────────────────────────────────────

    def _log(self, text, tag=None):
        self.q.put((text, tag))

    def _poll(self):
        try:
            while True:
                text, tag = self.q.get_nowait()
                self.txt.config(state="normal")
                ts = time.strftime("%H:%M:%S")
                prefix = f"[{ts}] " if tag not in ("dim",) else ""
                self.txt.insert("end", prefix + text + "\n", tag or "")
                self.txt.config(state="disabled")
                if self.as_var.get():
                    self.txt.see("end")
        except queue.Empty:
            pass
        self.root.after(80, self._poll)

    def _clr(self):
        self.txt.config(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.config(state="disabled")

    # ── Test run ───────────────────────────────────────────────────────────────

    def _run(self):
        if self.is_running: return
        if not self._connected:
            messagebox.showwarning("Not connected",
                                   "Connect to the device first.")
            return
        langs = self._sel_langs()
        views = self._sel_views()
        if not langs:
            messagebox.showwarning("Nothing selected", "Select at least one language.")
            return
        if not views:
            messagebox.showwarning("Nothing selected", "Select at least one view.")
            return

        self.is_running = True
        self.last_rpt   = None
        self._set_adb_status(f"Running — {self.ip_var.get().strip()}", C["warn"])
        self.run_btn.config(state="disabled", fg=C["disabled"])
        self.stp_btn.config(state="normal",   fg=C["text"])
        self.op_btn.config( state="disabled", fg=C["disabled"])
        for w in (self.s_pass, self.s_fail, self.s_low, self.s_err):
            w.config(text="")
        self._clr()
        self._log("═" * 52, "dim")
        self._log(f"Languages : {langs}", "info")
        self._log(f"Views     : {views}", "info")
        self._log("═" * 52, "dim")

        cmd = [sys.executable,
               str(BASE_DIR / "run_language_tests.py"),
               "--lang"] + langs + ["--view"] + views
        if self.nh_var.get():
            cmd += ["--no-history"]
        threading.Thread(target=self._thread, args=(cmd,), daemon=True).start()

    def _thread(self, cmd):
        pc = fc = lc = ec = 0
        try:
            # Force child process to output UTF-8 regardless of Windows terminal encoding
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUTF8"]       = "1"     # Python 3.7+ UTF-8 mode

            self._proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, cwd=str(BASE_DIR),
                encoding="utf-8", errors="replace", env=env)
            for line in self._proc.stdout:
                line = line.rstrip()
                # Only count lines that are actual per-step check results.
                # Real check lines always contain "detected=" — this avoids
                # counting summary lines, DB lines, or header lines that also
                # happen to contain PASS/FAIL/✅/❌.
                is_check = "detected=" in line or "END " in line

                if   "✅" in line or "PASS"            in line:
                    tag="pass"
                    if is_check: pc+=1
                elif "❌" in line or "FAIL"            in line:
                    tag="fail"
                    if is_check: fc+=1
                elif "⚠"  in line or "LOW_CONFIDENCE" in line:
                    tag="warn"
                    if is_check: lc+=1
                elif "💥" in line or "ERROR"           in line:
                    tag="fail"
                    if is_check: ec+=1
                elif line.startswith("  →") or "[OCR]" in line: tag="dim"
                elif "═" in line or "─" in line:                tag="dim"
                elif "LANGUAGE:" in line or "View:" in line:    tag="info"
                elif "Report" in line and ".html" in line:
                    tag = "pass"
                    m = re.search(r'[\w/\\:\-\.]+\.html', line)
                    if m:
                        rpt = m.group(0)
                        rpt_path = Path(rpt) if Path(rpt).is_absolute() \
                                   else BASE_DIR / rpt
                        if rpt_path.exists():
                            self.last_rpt = str(rpt_path.resolve())
                else: tag = None
                self._log(line, tag)
                self.root.after(0, self._upd_sum, pc, fc, lc, ec)
            self._proc.wait()
            rc = self._proc.returncode
        except Exception as ex:
            self._log(f"💥 {ex}", "fail"); rc = -1
        self.root.after(0, self._done, rc)

    def _done(self, rc):
        self.is_running = False
        self.run_btn.config(state="normal" if self._connected else "disabled",
                            fg=C["text"] if self._connected else C["disabled"])
        self.stp_btn.config(state="disabled", fg=C["disabled"])
        ip = self.ip_var.get().strip()
        if   rc ==  0: self._set_adb_status(f"Done ✓  {ip}", C["success"])
        elif rc == -2: self._set_adb_status(f"Stopped  {ip}", C["warn"])
        else:          self._set_adb_status(f"Finished  {ip}", C["warn"])

        if not self.last_rpt:
            rpts = sorted(REPORTS_DIR.glob("lang_test_*.html"))
            if rpts:
                self.last_rpt = str(rpts[-1].resolve())

        if self.last_rpt and Path(self.last_rpt).exists():
            self.rpt_lbl.config(text=Path(self.last_rpt).name, fg=C["accent"])
            self.op_btn.config(state="normal", fg=C["text"])
            self._log(f"📄 Report → {self.last_rpt}", "info")
        else:
            self.rpt_lbl.config(text="No report found", fg=C["subtext"])

    def _stop(self):
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            self._log("■ Stop requested.", "warn")
            self._done(-2)

    def _upd_sum(self, p, f, l, e):
        self.s_pass.config(text=f"✅ {p} PASS")
        self.s_fail.config(text=f"❌ {f} FAIL")
        self.s_low.config( text=f"⚠ {l} LOW")
        self.s_err.config( text=f"💥 {e} ERR")

    # ── Report / folder ────────────────────────────────────────────────────────

    def _open_rpt(self):
        if self.last_rpt and Path(self.last_rpt).exists():
            webbrowser.open(Path(self.last_rpt).resolve().as_uri())
        else:
            messagebox.showinfo("No report", "No report yet. Run a test first.")

    def _open_folder(self):
        folder = str(REPORTS_DIR.resolve())
        if   sys.platform == "win32":  os.startfile(folder)
        elif sys.platform == "darwin": subprocess.Popen(["open", folder])
        else:                          subprocess.Popen(["xdg-open", folder])


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    root = tk.Tk()
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("Vertical.TScrollbar",
                    background=C["panel"], troughcolor=C["bg"],
                    arrowcolor=C["subtext"], bordercolor=C["border"])
    HMITestGUI(root)
    root.mainloop()
