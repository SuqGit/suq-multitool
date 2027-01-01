#!/usr/bin/env python3
"""Fast resumable downloader for transfer.it shares.

transfer.it stores files on MEGA's CDN, AES-CTR encrypted. A normal browser
or wget save is ciphertext. This script lists the share, pulls each file
over several HTTP connections, decrypts on the fly, and can resume.

    python transferit_download.py
    python transferit_download.py -o D:\\incoming

On Windows a folder picker opens so you can choose the export folder.
Pass -o to skip the picker. The last folder is remembered.

This share is ~538 mkv files / ~700 GB. MEGA's CDN, not your disk, is the
bottleneck. Start with the defaults; if you see HTTP 509, lower --conns.
"""

from __future__ import annotations

import queue
import re
import argparse
import base64
import hashlib
import json
import os
import struct
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

API = "https://bt7.api.mega.co.nz/cs"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) transferit-fast/1.0"
DEFAULT_URL = ""

APP_VERSION = "1.5.15"
# LITE mode (set by the suq_multitool_lite entry script): drops the tray
# and the heavy-dependency tabs (Transfer.it, Upload, Mega) so the build
# stays small and fast on very old hardware.
LITE = os.environ.get("SUQ_LITE") == "1"


# Where per-user data lives. Frozen (portable exe) -> next to the .exe so
# settings and the links index persist. Script mode -> next to the script.
if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
else:
    APP_DIR = Path(__file__).resolve().parent

# --- theme (dark / light) ------------------------------------------------------

THEMES = {
    "vista": {
        "bg": "#d7e7fa",          # pale Aero sky
        "entry": "#ffffff",
        "fg": "#123a63",          # deep navy text
        "log": "#eef6ff",
        "log_fg": "#123a63",
        "accent": "#2a7dde",      # Vista glass blue
        "hilite": "#aecdf2",
        "disabled": "#7d9cbd",
        "hover": "#c2dcf7",
        "odd": "#e6f1fc",
        "tree": "#ffffff",
        "expired": "#c62828",
        "warn": "#b26a00",
        # Aero extras
        "aero_top": "#a4d1ff", "glass_hi": "#7db8f5", "glass_lo": "#1d5fae",
        "tab": "#eaf3fd", "head": "#dceafb",
        "btn": "#ffffff", "btn_hover": "#dbeafe", "btn_dis": "#eef2f7",
        "card": "#ffffff", "card_bd": "#7db8f5",
    },
    "vista-dark": {
        "bg": "#0d1826",          # Aero Midnight
        "entry": "#14263c",
        "fg": "#d9e8f8",
        "log": "#0a141f",
        "log_fg": "#cfe0f2",
        "accent": "#3f8fe8",
        "hilite": "#24466e",
        "disabled": "#6c86a3",
        "hover": "#1d3550",
        "odd": "#11202f",
        "tree": "#0e1c2c",
        "expired": "#ff6b6b",
        "warn": "#ffb86c",
        # Aero extras
        "aero_top": "#1a3a5f", "glass_hi": "#6db2f7", "glass_lo": "#17406f",
        "tab": "#14263c", "head": "#1b3050",
        "btn": "#14263c", "btn_hover": "#1d3550", "btn_dis": "#101d2e",
        "card": "#0e1c2c", "card_bd": "#1d3550",
    },
    "xp": {
        "bg": "#ece9d8",          # XP Luna beige
        "entry": "#ffffff",
        "fg": "#000000",
        "log": "#ffffff",
        "log_fg": "#1a1a1a",
        "accent": "#0054e3",      # Luna blue
        "hilite": "#316ac5",
        "disabled": "#716f64",
        "hover": "#d8eafa",
        "odd": "#f4f2e7",
        "tree": "#ffffff",
        "expired": "#cc0000",
        "warn": "#a05a00",
        # XP extras
        "aero_top": "#4c8fe8", "aero_bot": "#0647b1",
        "glass_hi": "#66a4f2", "glass_lo": "#0647b1",
        "tab": "#ece9d8", "head": "#ece9d8",
        "btn": "#ece9d8", "btn_hover": "#d8eafa", "btn_dis": "#f1efe2",
        "card": "#ffffff", "card_bd": "#8ea9cc",
    },
    "xp-dark": {
        "bg": "#333338",          # Luna dark: graphite body, deep Luna blue header
        "entry": "#3e3e44",
        "fg": "#e8e8ea",
        "log": "#26262a",
        "log_fg": "#d8d8dc",
        "accent": "#3f7de0",
        "hilite": "#31609e",
        "disabled": "#8f8f96",
        "hover": "#3f4a5c",
        "odd": "#38383d",
        "tree": "#38383c",
        "expired": "#e05a5a",
        "warn": "#d9a04c",
        "aero_top": "#3f74cc", "aero_bot": "#0a2f78",
        "glass_hi": "#66a4f2", "glass_lo": "#0a2f78",
        "tab": "#3a3a40", "head": "#3f3f46",
        "btn": "#3e3e44", "btn_hover": "#46464e", "btn_dis": "#35353a",
        "card": "#38383c", "card_bd": "#4a4a52",
    },
    "win11": {
        "bg": "#f3f3f3",          # Fluent mica light
        "entry": "#ffffff",
        "fg": "#1a1a1a",
        "log": "#fbfbfb",
        "log_fg": "#242424",
        "accent": "#0067c0",      # Win11 blue
        "hilite": "#cde4f7",
        "disabled": "#8a8a8a",
        "hover": "#ebebeb",
        "odd": "#fafafa",
        "tree": "#ffffff",
        "expired": "#c42b1c",
        "warn": "#9d5d00",
        "aero_top": "#ffffff", "aero_bot": "#f2f5f9",
        "glass_hi": "#6ea6dc", "glass_lo": "#0067c0",
        "tab": "#f9f9f9", "head": "#f0f0f0",
        "btn": "#fbfbfb", "btn_hover": "#f5f8fb", "btn_dis": "#f0f0f0",
        "card": "#ffffff", "card_bd": "#e5e5e5",
    },
    "win11-dark": {
        "bg": "#202020",          # Fluent mica dark
        "entry": "#2c2c2c",
        "fg": "#eaeaea",
        "log": "#1a1a1a",
        "log_fg": "#d6d6d6",
        "accent": "#4cc2ff",      # Win11 dark accent
        "hilite": "#183a55",
        "disabled": "#767676",
        "hover": "#2a2a2a",
        "odd": "#252525",
        "tree": "#272727",
        "expired": "#e76b6b",
        "warn": "#e0a458",
        "aero_top": "#272727", "aero_bot": "#1e1e1e",
        "glass_hi": "#63c8ff", "glass_lo": "#0f6cbd",
        "tab": "#252525", "head": "#2d2d2d",
        "btn": "#2d2d2d", "btn_hover": "#333333", "btn_dis": "#262626",
        "card": "#272727", "card_bd": "#333333",
    },
    "linux": {
        "bg": "#f7f7f7",          # Yaru/Adwaita light with Ubuntu orange
        "entry": "#ffffff",
        "fg": "#241f31",
        "log": "#ffffff",
        "log_fg": "#242424",
        "accent": "#e95420",      # Ubuntu orange
        "hilite": "#f8cfc0",
        "disabled": "#77767b",
        "hover": "#ededed",
        "odd": "#fbfafa",
        "tree": "#ffffff",
        "expired": "#c0392b",
        "warn": "#a05a00",
        "aero_top": "#fbfaf9", "aero_bot": "#f1efed",
        "glass_hi": "#f08a5c", "glass_lo": "#c7431a",
        "tab": "#f2f0ee", "head": "#eae7e5",
        "btn": "#fdfdfd", "btn_hover": "#f7ece7", "btn_dis": "#f0eeec",
        "card": "#ffffff", "card_bd": "#dcd8d5",
    },
    "linux-dark": {
        "bg": "#2b292e",          # Yaru dark with the aubergine header
        "entry": "#3a373d",
        "fg": "#e8e4ea",
        "log": "#1c1a1f",
        "log_fg": "#ddd8e0",
        "accent": "#e95420",
        "hilite": "#5c2340",
        "disabled": "#8b868f",
        "hover": "#3a373c",
        "odd": "#2e2c31",
        "tree": "#333137",
        "expired": "#e05a5a",
        "warn": "#d9a04c",
        "aero_top": "#45102f", "aero_bot": "#300a24",
        "glass_hi": "#f07850", "glass_lo": "#b23c17",
        "tab": "#343138", "head": "#3a373d",
        "btn": "#3a373d", "btn_hover": "#463d44", "btn_dis": "#2e2c31",
        "card": "#323036", "card_bd": "#4a444e",
    },
    "dark": {
        "bg": "#1c1c1c",
        "entry": "#2a2a2a",
        "fg": "#f2f2f2",
        "log": "#111111",
        "log_fg": "#d8d8d8",
        "accent": "#3d8bfd",
        "hilite": "#444444",
        "disabled": "#8a8a8a",
        "hover": "#3a3a3a",
        "odd": "#1a1a1a",
        "tree": "#111111",
        "expired": "#ff6b6b",
        "warn": "#ffb86c",
    },
    "light": {
        "bg": "#f0f0f0",
        "entry": "#ffffff",
        "fg": "#1a1a1a",
        "log": "#ffffff",
        "log_fg": "#1a1a1a",
        "accent": "#0b63ce",
        "hilite": "#c9c9c9",
        "disabled": "#9a9a9a",
        "hover": "#e2e2e2",
        "odd": "#e8e8e8",
        "tree": "#ffffff",
        "expired": "#c62828",
        "warn": "#b26a00",
    },
}

theme_name = "dark"
accent_name = "default"  # "default" = theme's own accent, otherwise a key in ACCENTS
APP_ROOT = None
THEME_BUTTONS: list = []
THEME_LABELS: list = []  # (StringVar, prefix) pairs kept in sync by toggle_theme
ACCENT_BUTTONS: list = []  # accent picker buttons, refreshed on accent change

ACCENTS = {
    "blue": "#3d8bfd",
    "green": "#2ecc71",
    "purple": "#9b59b6",
    "orange": "#e67e22",
    "red": "#e74c3c",
    "teal": "#17a2b8",
    "pink": "#e84393",
    "yellow": "#d4a017",
}


def _load_accent() -> None:
    global accent_name
    try:
        saved = (APP_DIR / ".accent.txt").read_text(encoding="utf-8").strip().lower()
    except OSError:
        return
    if saved in ACCENTS:
        accent_name = saved


_load_accent()


def refresh_accents() -> None:
    for cb in ACCENT_BUTTONS:
        try:
            key = cb._suq_accent_key
        except AttributeError:
            continue
        try:
            cb.set(key.capitalize())
        except Exception:
            pass


def set_accent(key: str) -> None:
    global accent_name
    if key not in ACCENTS and key != "default":
        return
    accent_name = key
    try:
        (APP_DIR / ".accent.txt").write_text(key, encoding="utf-8")
    except OSError:
        pass
    if APP_ROOT is not None:
        retint(APP_ROOT)
    refresh_accents()


# --- settings (persisted across runs) -----------------------------------------

SETTINGS_DEFAULTS = {
    "ti_files": 1, "ti_conns": 2, "ti_limit": 0.0, "ti_folder": "",
    "ytdlp_fmt": "Best video", "ytdlp_subs": False, "ytdlp_template": "",
    "ytdlp_container": "MKV",
    "links_expiry": 90, "links_confirm_remove": True,
    "sleep_guard": True, "close_to_tray": False, "session_report": True,
    "tc_token": "",
    "win_geom": "",   # remembered window size/position, e.g. "1280x800+100+50"
}
SETTINGS_PATH = (APP_DIR / ".settings.json")
_settings_cache: dict | None = None


def load_settings() -> dict:
    global _settings_cache
    if _settings_cache is None:
        data = dict(SETTINGS_DEFAULTS)
        try:
            saved = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                data.update({k: v for k, v in saved.items() if k in SETTINGS_DEFAULTS})
        except (OSError, json.JSONDecodeError):
            pass
        _settings_cache = data
    return _settings_cache


def save_setting(key: str, value) -> None:
    data = load_settings()
    data[key] = value
    try:
        SETTINGS_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass


def _toast_root():
    """Lazily create the hidden host window for toasts."""
    global _toast_host
    if _toast_host is None or not _toast_host.winfo_exists():
        import tkinter as tk
        _toast_host = tk.Tk()
        _toast_host.withdraw()
        _toast_host.overrideredirect(True)
        _toast_host.attributes("-topmost", True)
    return _toast_host


_toast_host = None
_TOAST_STYLE = None


def toast(message: str, kind: str = "ok", seconds: int = 4) -> None:
    """Small fade-in popup in the bottom-right corner. Never blocks."""
    MINI["status_text"] = message
    if kind == "fail":
        log_error("message", message)
    try:
        import tkinter as tk
        from tkinter import ttk

        root = _toast_root()
        style = ttk.Style(root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        if _TOAST_STYLE is None:
            style.configure("Toast.TLabel", padding=(14, 10), font=("Segoe UI", 11))
            _TOAST_STYLE = True

        win = tk.Toplevel(root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        bg = {"ok": "#1e7e34", "fail": "#b02a37", "info": T("accent")}.get(kind, T("accent"))
        win.configure(bg=bg)
        lbl = ttk.Label(win, text=message, style="Toast.TLabel")
        lbl.configure(background=bg, foreground="#ffffff")
        lbl.pack(padx=2, pady=2)
        win.update_idletasks()
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        win.geometry(f"+{sw - w - 30}+{sh - h - 60}")
        win.after(seconds * 1000, win.destroy)
    except Exception:
        pass

# --- session stats (#18) ------------------------------------------------------

SESSION = {"start": time.time(), "files": 0, "bytes": 0, "failed": 0}


def session_note(ok: bool, size: int = 0) -> None:
    if ok:
        SESSION["files"] += 1
        SESSION["bytes"] += int(size or 0)
    else:
        SESSION["failed"] += 1


def show_session_report(root) -> None:
    """Summary of this run: files, data, speed, failures. Shown on quit."""
    import tkinter as tk
    from tkinter import ttk

    dur = max(1.0, time.time() - SESSION["start"])
    avg = SESSION["bytes"] / dur
    lines = [
        f"Session length:  {dur / 60:.0f} min",
        f"Files done:      {SESSION['files']}",
        f"Data moved:      {_fmt(SESSION['bytes'])}",
        f"Average speed:   {_fmt(avg)}/s",
        f"Failures:        {SESSION['failed']}",
    ]
    text = "\n".join(lines)
    win = tk.Toplevel(root)
    win.title("Session report")
    win.configure(bg=T("bg"))
    box = ttk.Frame(win, padding=14)
    box.pack(fill="both", expand=True)
    ttk.Label(box, text="This session", font=("Segoe UI", 13, "bold")).pack(anchor="w")
    txt = tk.Text(box, height=6, width=44, background=T("entry"), foreground=T("fg"),
                  relief="flat", font=("Consolas", 10))
    txt.insert("1.0", text)
    txt.configure(state="disabled")
    txt.pack(pady=(8, 10), fill="x")

    def copy_summary() -> None:
        win.clipboard_clear()
        win.clipboard_append(text)
        toast("Session summary copied", "ok")

    def quit_from_report() -> None:
        try:
            win.destroy()
        except Exception:
            pass
        _hard_exit(root)

    row = ttk.Frame(box)
    row.pack()
    ttk.Button(row, text="Copy summary", command=copy_summary).pack(side="left")
    ttk.Button(row, text="Quit", command=quit_from_report).pack(side="left", padx=8)
    win.protocol("WM_DELETE_WINDOW", quit_from_report)


def quit_app(root) -> None:
    """Close the app for real: stop the tray icon, destroy every window we
    own, then hard-exit the process (worker threads can keep Python alive
    after the last window closes, which left the exe stuck in Task Manager)."""
    if load_settings().get("session_report", True) and (SESSION["files"] or SESSION["failed"]):
        show_session_report(root)
        return
    _hard_exit(root)


def _hard_exit(root) -> None:
    """Destroy all windows + tray, then os._exit so no lingering thread
    can keep the process alive."""
    try:
        if TRAY.get("icon") is not None:
            try:
                TRAY["icon"].stop()
            except Exception:
                pass
            TRAY["icon"] = None
    except Exception:
        pass
    try:
        global _toast_host
        if _toast_host is not None and _toast_host.winfo_exists():
            _toast_host.destroy()
        _toast_host = None
    except Exception:
        pass
    try:
        root.destroy()
    except Exception:
        pass
    # give Tk a moment to finish tearing down windows, then leave
    try:
        root.after(200, lambda: os._exit(0))
    except Exception:
        os._exit(0)


# --- sleep guard (#4): keep Windows awake while transfers run -----------------

class _SleepGuard:
    """Set ES_CONTINUOUS|ES_SYSTEM_REQUIRED from a worker thread while at
    least one transfer is running, so big downloads are not interrupted by
    sleep. Honors the 'sleep_guard' setting."""

    def __init__(self) -> None:
        self._n = 0
        self._thr: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def _loop(self) -> None:
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            while not self._stop.is_set():
                k32.SetThreadExecutionState(0x80000000 | 0x00000001)
                self._stop.wait(60)
        except Exception:
            pass
        finally:
            try:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
            except Exception:
                pass

    def enable(self) -> None:
        if os.name != "nt":
            return
        try:
            if not load_settings().get("sleep_guard", True):
                return
        except Exception:
            return
        with self._lock:
            self._n += 1
            if self._n == 1:
                self._stop.clear()
                self._thr = threading.Thread(target=self._loop, daemon=True)
                self._thr.start()

    def disable(self) -> None:
        if os.name != "nt":
            return
        with self._lock:
            self._n = max(0, self._n - 1)
            if self._n == 0:
                self._stop.set()


SLEEP_GUARD = _SleepGuard()


def guarded(fn):
    """Wrap a worker function so the sleep guard is held while it runs."""
    def inner(*a, **kw):
        SLEEP_GUARD.enable()
        try:
            return fn(*a, **kw)
        finally:
            SLEEP_GUARD.disable()
    return inner


def mk_thread(fn):
    """Daemon thread whose target is sleep-guard-wrapped."""
    return threading.Thread(target=guarded(fn), daemon=True)


# --- mini mode (#17): compact always-on-top status bar -------------------------

MINI: dict = {"win": None, "root": None, "var": None, "bar": None,
              "status_text": "", "pct": None}


def set_mini(status: str, pct: float | None = None) -> None:
    MINI["status_text"] = status
    if pct is not None:
        MINI["pct"] = pct


def _mini_restore(root) -> None:
    if MINI["win"] is not None:
        try:
            MINI["win"].destroy()
        except Exception:
            pass
    MINI["win"] = None
    root.deiconify()


def toggle_mini(root) -> None:
    """Shrink the app to a small always-on-top bar; click Restore to bring it back."""
    import tkinter as tk
    from tkinter import ttk

    if MINI["win"] is not None and MINI["win"].winfo_exists():
        _mini_restore(root)
        return
    win = tk.Toplevel(root)
    win.title("suq_multitool - mini")
    win.geometry("500x132+80+80")
    win.attributes("-topmost", True)
    win.configure(bg=T("bg"))
    MINI["win"] = win
    MINI["root"] = root
    var = tk.StringVar(value=MINI.get("status_text") or "Idle - no active transfer.")
    MINI["var"] = var
    ttk.Label(win, textvariable=var, font=("Segoe UI", 10), padding=(12, 8)).pack(fill="x")
    bar = ttk.Progressbar(win, mode="determinate")
    bar.pack(fill="x", padx=12)
    MINI["bar"] = bar
    row = ttk.Frame(win, padding=(12, 8))
    row.pack()
    ttk.Button(row, text="Restore", command=lambda: _mini_restore(root)).pack(side="left")
    ttk.Button(row, text="Quit", command=lambda: quit_app(root)).pack(side="left", padx=8)
    ttk.Label(row, text="double-click bar to restore", foreground=T("disabled"),
              font=("Segoe UI", 8)).pack(side="left", padx=8)
    win.bind("<Double-Button-1>", lambda e: _mini_restore(root))
    root.withdraw()

    def poll() -> None:
        try:
            alive = win.winfo_exists()
        except tk.TclError:
            return
        if not alive:
            return
        var.set(MINI.get("status_text") or "Idle - no active transfer.")
        bar["value"] = MINI.get("pct") if MINI.get("pct") is not None else 0
        win.after(700, poll)

    poll()


# --- tray mode (#5): live in the system tray when closed -----------------------

TRAY: dict = {"icon": None, "root": None, "cmd": None}


def set_app_icon(root) -> None:
    """Give the main window the app icon: embedded ICO when running from the
    exe, otherwise the bundled logo-small-70.png (or a generated fallback)."""
    import tkinter as tk
    try:
        if getattr(sys, "frozen", False):
            if LITE:
                # lite build bundles a plain PNG: Tk reads it natively, no PIL
                try:
                    base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
                    png = base / "app.png"
                    if png.exists():
                        img = tk.PhotoImage(file=str(png))
                        root.iconphoto(True, img)
                        root._suq_icon_img = img
                        return
                except Exception:
                    pass
            # tk.PhotoImage cannot decode .ico (Tk reads GIF/PPM/PNG only), so
            # decode the bundled ICO through PIL and hand Tk real PNG bytes.
            # iconphoto then sets BOTH the title bar and the taskbar button on
            # every Windows build (iconbitmap(default=...) alone leaves the
            # generic folder icon). Keep a ref: a collected PhotoImage blanks
            # the icon again.
            import sys as _sys
            try:
                import io
                from PIL import Image as _PILImage
                base = Path(getattr(_sys, "_MEIPASS", Path(_sys.executable).resolve().parent))
                for cand in (base / "app.ico", Path(_sys.executable).resolve().parent / "app.ico"):
                    if not cand.exists():
                        continue
                    buf = io.BytesIO()
                    _PILImage.open(str(cand)).resize((64, 64), _PILImage.LANCZOS).save(buf, format="PNG")
                    img = tk.PhotoImage(data=buf.getvalue())
                    root.iconphoto(True, img)
                    root._suq_icon_img = img  # GC guard
                    return
            except Exception:
                pass
            try:
                root.iconbitmap(default=app_icon_ico())
            except Exception:
                pass
            return
        for cand in (APP_DIR / "logo-small-70.png", APP_DIR / "app_icon.png"):
            if cand.exists():
                img = tk.PhotoImage(file=str(cand))
                root.iconphoto(True, img)
                root._suq_icon_img = img  # GC guard
                return
        img = tk.PhotoImage(data=app_icon_png())
        root.iconphoto(True, img)
        root._suq_icon_img = img  # GC guard
    except Exception:
        pass


def _icon_bytes_16() -> bytes:
    """Render the 16x16 logo (S + arrows) to PNG bytes via PIL."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    blue, green, red = (0, 0, 255, 255), (0, 166, 81, 255), (139, 0, 0, 255)
    pts = [(10, 3), (5, 3), (5, 7), (10, 10), (10, 13), (5, 13)]
    d.line(pts, fill=blue, width=3, joint="curve")
    d.rectangle([8, 2, 11, 6], fill=blue)
    d.rectangle([4, 10, 7, 15], fill=blue)
    d.polygon([(13, 3), (12, 6), (15, 6)], fill=green)
    d.rectangle([13, 6, 14, 8], fill=green)
    d.rectangle([13, 9, 14, 12], fill=red)
    d.polygon([(13, 15), (12, 12), (15, 12)], fill=red)
    import io
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


_APP_ICON_CACHE: dict = {}


def app_icon_png() -> bytes:
    if "png" not in _APP_ICON_CACHE:
        try:
            _APP_ICON_CACHE["png"] = _icon_bytes_16()
        except Exception:
            _APP_ICON_CACHE["png"] = b""
    return _APP_ICON_CACHE["png"]


def app_icon_ico() -> bytes:
    """Build a multi-size .ico in memory (16/32/48) for the frozen exe."""
    if "ico" in _APP_ICON_CACHE:
        return _APP_ICON_CACHE["ico"]
    import io
    from PIL import Image
    imgs = [make_tray_image().resize((s, s), Image.LANCZOS) for s in (16, 32, 48)]
    buf = io.BytesIO()
    imgs[0].save(buf, format="ICO", append_images=imgs[1:],
                 sizes=[(16, 16), (32, 32), (48, 48)])
    _APP_ICON_CACHE["ico"] = buf.getvalue()
    return _APP_ICON_CACHE["ico"]


def make_tray_image():
    """Blue blocky S + green up / dark-red down arrows (app logo), 64x64 RGBA."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    blue, green, red = (0, 0, 255, 255), (0, 166, 81, 255), (139, 0, 0, 255)
    # S: centerline polyline, thickness 10
    pts = [(38, 14), (19, 14), (19, 27), (38, 39), (38, 54), (19, 54)]
    d.line(pts, fill=blue, width=10, joint="curve")
    # S hooks
    d.rectangle([33, 10, 43, 25], fill=blue)
    d.rectangle([14, 39, 24, 58], fill=blue)
    # green up arrow
    d.polygon([(52, 11), (45, 25), (59, 25)], fill=green)
    d.rectangle([49, 25, 55, 35], fill=green)
    # dark red down arrow
    d.rectangle([49, 37, 55, 47], fill=red)
    d.polygon([(52, 60), (45, 47), (59, 47)], fill=red)
    return img


def ensure_tray(root) -> None:
    """Create the tray icon once. Menu actions are queued and applied on the
    Tk thread by a poller (pystray callbacks run on their own thread)."""
    if LITE:
        return  # no pystray in the lite build
    if TRAY["icon"] is not None:
        return
    try:
        import pystray
        icon = pystray.Icon(
            "suq_multitool", make_tray_image(), "suq_multitool",
            pystray.Menu(
                pystray.MenuItem("Open", lambda it=None: TRAY.__setitem__("cmd", "open")),
                pystray.MenuItem("Quit", lambda it=None: TRAY.__setitem__("cmd", "quit")),
            ),
        )
        TRAY["icon"] = icon
        TRAY["root"] = root
        threading.Thread(target=icon.run, daemon=True).start()

        def poll() -> None:
            cmd = TRAY.pop("cmd", None)
            if cmd == "open":
                try:
                    icon.visible = True
                except Exception:
                    pass
                root.deiconify()
            elif cmd == "quit":
                try:
                    icon.stop()
                except Exception:
                    pass
                root.destroy()
            if TRAY["icon"] is icon:
                root.after(400, poll)

        root.after(400, poll)
    except Exception:
        TRAY["icon"] = None


# Per-tab status icons: which tab is busy / finished / failed.
TAB_BOOK = None
TAB_INDEX: dict = {}  # tool name -> its frame widget (survives moves/duplicates)
TAB_LABELS: dict[str, str] = {}
TAB_ICONS = {"busy": "⏳", "ok": "✅", "fail": "❌", "idle": ""}

# Transfers/uploads currently running. Tab name -> human-readable
# description. Filled by job_start() at each download entry point and cleared
# by job_end() (which set_tab_status calls on ok/fail).
ACTIVE_JOBS: dict[str, str] = {}


def job_start(tab: str, what: str) -> None:
    ACTIVE_JOBS[tab] = what


def job_end(tab: str) -> None:
    ACTIVE_JOBS.pop(tab, None)


def set_tab_status(name: str, state: str) -> None:
    """Mark a notebook tab busy / ok / fail / idle with a small icon prefix."""
    # ok / fail = job done; idle = job was cancelled or stopped. All three
    # are terminal states for a tracked job, so clear the running-job guard.
    if state in ("ok", "fail", "idle"):
        job_end(name)
    try:
        fr = TAB_INDEX[name]
        idx = TAB_BOOK.index(fr)
        icon = TAB_ICONS.get(state, "")
        base = TAB_LABELS.get(name, name)
        TAB_BOOK.tab(idx, text=f"{icon} {base}" if icon else base)
    except Exception:
        pass


def configure_tree_tags(tree) -> None:
    """Row colors for the links table, including expiry warning tags."""
    tree.tag_configure("even", background=T("tree"))
    tree.tag_configure("odd", background=T("odd"))
    for base, bg in (("even", T("tree")), ("odd", T("odd"))):
        tree.tag_configure(f"{base}-expired", background=bg, foreground=T("expired"))
        tree.tag_configure(f"{base}-warn", background=bg, foreground=T("warn"))


def _mix(c1: str, c2: str, t: float) -> str:
    """Blend two #rrggbb colors; t=0 -> c1, t=1 -> c2."""
    try:
        a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
        b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
        return "#%02x%02x%02x" % tuple(int(x + (y - x) * t) for x, y in zip(a, b))
    except Exception:
        return c1


def _style_vista(style) -> None:
    """Windows Vista / Aero glass: works for Aero light AND Aero Midnight."""
    bg, fg, accent, entry = T("bg"), T("fg"), T("accent"), T("entry")
    btn, btn_hover, btn_dis = T("btn"), T("btn_hover"), T("btn_dis")
    style.configure(".", background=bg, foreground=fg, fieldbackground=entry,
                    borderwidth=0, relief="flat")
    style.configure("TLabel", background=bg, foreground=fg, font=("Segoe UI", 11))
    # glossy buttons: glass body, blue glow on hover, solid blue when pressed
    style.configure("TButton", font=("Segoe UI", 11), padding=(10, 6),
                    background=btn, foreground=fg, borderwidth=1, relief="groove")
    style.map("TButton",
              background=[("disabled", btn_dis), ("active", btn_hover), ("pressed", accent)],
              foreground=[("disabled", T("disabled")), ("active", fg), ("pressed", "#ffffff")],
              bordercolor=[("active", accent)])
    style.configure("TEntry", fieldbackground=entry, foreground=fg, relief="groove", borderwidth=1)
    style.configure("Accent.TButton", font=("Segoe UI", 10), padding=(10, 5),
                    background=btn, foreground=fg)
    style.map("Accent.TButton",
              background=[("active", btn_hover), ("pressed", accent)],
              foreground=[("pressed", "#ffffff")])
    style.configure("Theme.TButton", font=("Segoe UI", 12, "bold"), padding=(16, 8),
                    background=accent, foreground="#ffffff")
    style.map("Theme.TButton",
              background=[("active", _mix(accent, "#ffffff", 0.25)), ("pressed", accent)],
              foreground=[("active", "#ffffff")])
    # Aero tabs: glass strip, selected tab glows blue
    style.configure("TNotebook", background=bg, borderwidth=0)
    style.configure("TNotebook.Tab", background=T("tab"), foreground=fg,
                    padding=(16, 7), borderwidth=1)
    style.map("TNotebook.Tab",
              background=[("selected", accent), ("active", _mix(accent, T("tab"), 0.55))],
              foreground=[("selected", "#ffffff")],
              bordercolor=[("selected", accent)])
    # glossy Vista progress bar (canvas-drawn by _vista_bar where available)
    style.configure("Horizontal.TProgressbar", troughcolor=_mix(bg, accent, 0.25),
                    background=accent, borderwidth=0, lightcolor=accent, darkcolor=accent)
    style.configure("Treeview", background=T("tree"), foreground=fg,
                    fieldbackground=T("tree"), rowheight=24, borderwidth=1)
    style.configure("Treeview.Heading", background=T("head"), foreground=fg,
                    font=("Segoe UI", 10, "bold"))
    style.map("Treeview", background=[("selected", accent)], foreground=[("selected", "#ffffff")])
    style.configure("Dark.TCombobox", fieldbackground=entry, background=entry,
                    foreground=fg, arrowcolor=fg)
    style.map("Dark.TCombobox",
              fieldbackground=[("readonly", entry)],
              foreground=[("readonly", fg)],
              background=[("readonly", entry)],
              selectbackground=[("readonly", accent)],
              selectforeground=[("readonly", "#ffffff")])
    # odd-row striping for lists stays visible in both Aero themes
    for tag, col in (("odd", T("odd")), ("expired", T("expired")), ("warn", T("warn"))):
        try:
            style.configure(tag, background=col)
        except Exception:
            pass


def _style_xp(style) -> None:
    """Windows XP Luna: beige body, Tahoma, raised borders, solid blue selection."""
    bg, fg, accent, entry = T("bg"), T("fg"), T("accent"), T("entry")
    btn, btn_hover, btn_dis = T("btn"), T("btn_hover"), T("btn_dis")
    style.configure(".", background=bg, foreground=fg, fieldbackground=entry,
                    borderwidth=1, relief="raised")
    style.configure("TLabel", background=bg, foreground=fg, font=("Tahoma", 9))
    # XP buttons: beige with a raised edge, blue when pressed
    style.configure("TButton", font=("Tahoma", 9), padding=(10, 4),
                    background=btn, foreground=fg, relief="raised", borderwidth=1)
    style.map("TButton",
              background=[("disabled", btn_dis), ("active", btn_hover), ("pressed", accent)],
              foreground=[("disabled", T("disabled")), ("pressed", "#ffffff")],
              bordercolor=[("pressed", "#003c9e"), ("active", accent)])
    style.configure("TEntry", fieldbackground=entry, foreground=fg,
                    relief="sunken", borderwidth=1)
    style.configure("Accent.TButton", font=("Tahoma", 9), padding=(8, 4),
                    background=btn, foreground=fg, relief="raised", borderwidth=1)
    style.map("Accent.TButton",
              background=[("active", btn_hover), ("pressed", accent)],
              foreground=[("pressed", "#ffffff")])
    style.configure("Theme.TButton", font=("Tahoma", 10, "bold"), padding=(14, 6),
                    background=accent, foreground="#ffffff")
    style.map("Theme.TButton",
              background=[("active", _mix(accent, "#ffffff", 0.2)), ("pressed", accent)],
              foreground=[("active", "#ffffff")])
    # Luna notebook tabs: beige strip, selected tab solid Luna blue
    style.configure("TNotebook", background=bg, borderwidth=0)
    style.configure("TNotebook.Tab", background=T("tab"), foreground=fg,
                    padding=(14, 5), borderwidth=1, relief="raised")
    style.map("TNotebook.Tab",
              background=[("selected", accent), ("active", btn_hover)],
              foreground=[("selected", "#ffffff"), ("active", fg)],
              bordercolor=[("selected", accent)])
    style.configure("Horizontal.TProgressbar", troughcolor=_mix(bg, "#7ba7e0", 0.35),
                    background=accent, borderwidth=1, lightcolor=accent, darkcolor=accent,
                    relief="sunken")
    style.configure("Treeview", background=T("tree"), foreground=fg,
                    fieldbackground=T("tree"), rowheight=22, borderwidth=1, relief="sunken")
    style.configure("Treeview.Heading", background=T("head"), foreground=fg,
                    font=("Tahoma", 9, "bold"), relief="raised")
    style.map("Treeview", background=[("selected", accent)], foreground=[("selected", "#ffffff")])
    style.configure("Dark.TCombobox", fieldbackground=entry, background=entry,
                    foreground=fg, arrowcolor=fg)
    style.map("Dark.TCombobox",
              fieldbackground=[("readonly", entry)],
              foreground=[("readonly", fg)],
              background=[("readonly", entry)],
              selectbackground=[("readonly", accent)],
              selectforeground=[("readonly", "#ffffff")])
    for tag, col in (("odd", T("odd")), ("expired", T("expired")), ("warn", T("warn"))):
        try:
            style.configure(tag, background=col)
        except Exception:
            pass


def _style_win11(style) -> None:
    """Windows 11 Fluent: flat, light, hairline borders, one calm accent blue."""
    bg, fg, accent, entry = T("bg"), T("fg"), T("accent"), T("entry")
    btn, btn_hover, btn_dis = T("btn"), T("btn_hover"), T("btn_dis")
    style.configure(".", background=bg, foreground=fg, fieldbackground=entry,
                    borderwidth=0, relief="flat")
    style.configure("TLabel", background=bg, foreground=fg, font=("Segoe UI", 10))
    # control buttons: near-white with a hairline border (the Fluent reveal look)
    style.configure("TButton", font=("Segoe UI", 10), padding=(12, 6),
                    background=btn, foreground=fg, borderwidth=1, relief="solid")
    style.map("TButton",
              background=[("disabled", btn_dis), ("active", btn_hover),
                          ("pressed", _mix(accent, bg, 0.25))],
              foreground=[("disabled", T("disabled")), ("pressed", fg)],
              bordercolor=[("active", T("card_bd"))])
    style.configure("TEntry", fieldbackground=entry, foreground=fg,
                    relief="solid", borderwidth=1, bordercolor=T("card_bd"))
    style.configure("Accent.TButton", font=("Segoe UI", 10), padding=(10, 5),
                    background=btn, foreground=fg, relief="solid", borderwidth=1)
    style.map("Accent.TButton",
              background=[("active", btn_hover), ("pressed", _mix(accent, bg, 0.25))],
              foreground=[("active", fg), ("pressed", fg)])
    style.configure("Theme.TButton", font=("Segoe UI", 11, "bold"), padding=(16, 8),
                    background=accent, foreground="#ffffff")
    style.map("Theme.TButton",
              background=[("active", _mix(accent, "#ffffff", 0.15)), ("pressed", accent)],
              foreground=[("active", "#ffffff")])
    # Win11 tabs: same surface; the selected tab turns white with accent text
    style.configure("TNotebook", background=bg, borderwidth=0)
    style.configure("TNotebook.Tab", background=T("tab"), foreground=fg,
                    padding=(16, 8), borderwidth=1, relief="flat")
    style.map("TNotebook.Tab",
              background=[("selected", T("card")), ("active", T("hover"))],
              foreground=[("selected", accent), ("active", fg)],
              bordercolor=[("selected", accent)])
    style.configure("Horizontal.TProgressbar", troughcolor=_mix(bg, "#8a8a8a", 0.35),
                    background=accent, borderwidth=0, lightcolor=accent, darkcolor=accent)
    style.configure("Treeview", background=T("tree"), foreground=fg,
                    fieldbackground=T("tree"), rowheight=26, borderwidth=1, relief="solid")
    style.configure("Treeview.Heading", background=T("head"), foreground=fg,
                    font=("Segoe UI", 10, "bold"))
    style.map("Treeview", background=[("selected", T("hilite"))], foreground=[("selected", fg)])
    style.configure("Dark.TCombobox", fieldbackground=entry, background=entry,
                    foreground=fg, arrowcolor=fg)
    style.map("Dark.TCombobox",
              fieldbackground=[("readonly", entry)],
              foreground=[("readonly", fg)],
              background=[("readonly", entry)],
              selectbackground=[("readonly", T("hilite"))],
              selectforeground=[("readonly", fg)])
    for tag, col in (("odd", T("odd")), ("expired", T("expired")), ("warn", T("warn"))):
        try:
            style.configure(tag, background=col)
        except Exception:
            pass


def _style_flat(style, font_name: str, font_size: int = 10) -> None:
    """Shared modern flat look for macOS / Linux: hairline borders, solid
    accent selection, calm surfaces. Colors come entirely from the palette."""
    bg, fg, accent, entry = T("bg"), T("fg"), T("accent"), T("entry")
    btn, btn_hover, btn_dis = T("btn"), T("btn_hover"), T("btn_dis")
    bd = T("card_bd")
    style.configure(".", background=bg, foreground=fg, fieldbackground=entry,
                    borderwidth=0, relief="flat")
    style.configure("TLabel", background=bg, foreground=fg, font=(font_name, font_size))
    style.configure("TButton", font=(font_name, font_size), padding=(12, 6),
                    background=btn, foreground=fg, borderwidth=1, relief="solid")
    style.map("TButton",
              background=[("disabled", btn_dis), ("active", btn_hover),
                          ("pressed", _mix(accent, bg, 0.3))],
              foreground=[("disabled", T("disabled")), ("pressed", fg)],
              bordercolor=[("active", bd)])
    style.configure("TEntry", fieldbackground=entry, foreground=fg,
                    relief="solid", borderwidth=1, bordercolor=bd)
    style.configure("Accent.TButton", font=(font_name, font_size), padding=(10, 5),
                    background=btn, foreground=fg, relief="solid", borderwidth=1)
    style.map("Accent.TButton",
              background=[("active", btn_hover), ("pressed", _mix(accent, bg, 0.3))],
              foreground=[("active", fg), ("pressed", fg)])
    style.configure("Theme.TButton", font=(font_name, font_size + 1, "bold"), padding=(16, 8),
                    background=accent, foreground="#ffffff")
    style.map("Theme.TButton",
              background=[("active", _mix(accent, "#ffffff", 0.15)), ("pressed", accent)],
              foreground=[("active", "#ffffff")])
    style.configure("TNotebook", background=bg, borderwidth=0)
    style.configure("TNotebook.Tab", background=T("tab"), foreground=fg,
                    padding=(16, 8), borderwidth=1, relief="flat")
    style.map("TNotebook.Tab",
              background=[("selected", T("card")), ("active", T("hover"))],
              foreground=[("selected", accent), ("active", fg)],
              bordercolor=[("selected", accent)])
    style.configure("Horizontal.TProgressbar", troughcolor=_mix(bg, T("disabled"), 0.3),
                    background=accent, borderwidth=0, lightcolor=accent, darkcolor=accent)
    style.configure("Treeview", background=T("tree"), foreground=fg,
                    fieldbackground=T("tree"), rowheight=26, borderwidth=1, relief="solid")
    style.configure("Treeview.Heading", background=T("head"), foreground=fg,
                    font=(font_name, font_size, "bold"))
    style.map("Treeview", background=[("selected", accent)], foreground=[("selected", "#ffffff")])
    style.configure("Dark.TCombobox", fieldbackground=entry, background=entry,
                    foreground=fg, arrowcolor=fg)
    style.map("Dark.TCombobox",
              fieldbackground=[("readonly", entry)],
              foreground=[("readonly", fg)],
              background=[("readonly", entry)],
              selectbackground=[("readonly", accent)],
              selectforeground=[("readonly", "#ffffff")])
    for tag, col in (("odd", T("odd")), ("expired", T("expired")), ("warn", T("warn"))):
        try:
            style.configure(tag, background=col)
        except Exception:
            pass


def _vista_bar(bar) -> None:
    """Paint a glossy Vista-style glass bar over a ttk.Progressbar (optional eye candy)."""
    try:
        import tkinter as tk
        cv = tk.Canvas(bar, highlightthickness=0, bd=0)
        cv.place(x=0, y=0, relwidth=1, relheight=1)

        def _rrect(x0, y0, x1, y1, r, **kw):
            """Rounded rectangle on the canvas."""
            r = max(1, min(r, (x1 - x0) // 2, (y1 - y0) // 2))
            pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
                   x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
            return cv.create_polygon(pts, smooth=True, **kw)

        def paint(_e=None) -> None:
            cv.delete("all")
            w = max(cv.winfo_width(), 2)
            h = max(cv.winfo_height(), 2)
            try:
                pct = float(bar["value"]) / max(float(bar["maximum"]), 1)
            except Exception:
                pct = 0
            pct = min(max(pct, 0.0), 1.0)
            bgc = T("entry")
            fam = _family(theme_name)
            if fam == "xp":
                # XP Luna bar: square, glossy blue fill, lighter top half
                cv.create_rectangle(0, 0, w, h, fill=_mix(bgc, "#7ba7e0", 0.35), outline="")
                fw = int(w * pct)
                if fw > 2:
                    a = T("accent")
                    cv.create_rectangle(0, 0, fw, h, fill=a, outline="")
                    cv.create_rectangle(1, 1, fw - 1, max(2, h // 2),
                                        fill=T("glass_hi"), outline="")
                return
            if fam == "win11":
                # Win11 bar: flat accent, tiny corner radius, no gloss
                r = min(3, h // 2)
                _rrect(0, 0, w, h, r, fill=_mix(bgc, T("disabled"), 0.22), outline="")
                fw = int(w * pct)
                if fw > 2:
                    _rrect(0, 0, fw, h, r, fill=T("accent"), outline="")
                return
            if fam == "linux":
                # GNOME/Yaru bar: medium rounding, solid fill
                r = min(6, h // 2)
                _rrect(0, 0, w, h, r, fill=_mix(bgc, T("disabled"), 0.25), outline="")
                fw = int(w * pct)
                if fw > 2:
                    _rrect(0, 0, fw, h, r, fill=T("accent"), outline="")
                return
            _rrect(0, 0, w, h, h // 2, fill=bgc, outline="")
            fw = int(w * pct)
            if fw > 2:
                a = T("accent")
                hi = T("glass_hi") if "glass_hi" in THEMES[theme_name] else _mix(a, "#ffffff", 0.45)
                # rounded glass bar: body + lighter top half + soft highlight
                _rrect(0, 0, fw, h, min(h // 2, fw // 2), fill=a, outline="")
                _rrect(1, 1, fw - 1, h // 2 + 1, max(1, h // 4), fill=hi, outline="")
                _rrect(2, 1, max(3, fw - 2), max(2, h // 4), 1,
                       fill=_mix(hi, "#ffffff", 0.55), outline="")
        bar.bind("<Configure>", paint)
        bar._vista_paint = paint  # keep a ref so it is not garbage collected
        cv.bind("<Configure>", lambda e: paint())
        paint()
    except Exception:
        pass


def T(key: str) -> str:
    """Color for the current theme (accent follows the user's accent choice).
    Never raises: unknown keys fall back to the Aero defaults."""
    if key == "accent" and accent_name in ACCENTS:
        return ACCENTS[accent_name]
    try:
        return THEMES[theme_name][key]
    except KeyError:
        return THEMES["vista"].get(key, THEMES["vista-dark"].get(key, "#888888"))


def _load_theme() -> None:
    global theme_name
    theme_name = "vista"  # default: Aero light
    try:
        saved = (APP_DIR / ".theme.txt").read_text(encoding="utf-8").strip().lower()
    except OSError:
        return
    # map any old/foreign theme onto the Aero pair so the header never crashes
    theme_name = {"dark": "vista-dark", "light": "vista"}.get(saved, saved)
    if theme_name not in THEMES:
        # fall back to the family (e.g. an old name), else Vista Aero
        fam = saved[:-5] if saved.endswith("-dark") else saved
        theme_name = fam if fam in THEMES else "vista"


_load_theme()


def _save_theme() -> None:
    try:
        (APP_DIR / ".theme.txt").write_text(theme_name, encoding="utf-8")
    except OSError:
        pass


def style_theme(style) -> None:
    """Apply the current theme to a ttk.Style."""
    fam = _family(theme_name)
    if fam == "vista":
        _style_vista(style)
        return
    if fam == "xp":
        _style_xp(style)
        return
    if fam == "win11":
        _style_win11(style)
        return
    if fam == "linux":
        _style_flat(style, "Cantarell")  # Tk silently falls back when the font is missing
        return
    style.configure(".", background=T("bg"), foreground=T("fg"), fieldbackground=T("entry"))
    style.configure("TLabel", background=T("bg"), foreground=T("fg"), font=("Segoe UI", 11))
    style.configure("TButton", font=("Segoe UI", 11), padding=6, background=T("entry"), foreground=T("fg"))
    style.map(
        "TButton",
        background=[("disabled", T("entry")), ("active", T("hover")), ("pressed", T("accent"))],
        foreground=[("disabled", T("disabled")), ("active", T("fg"))],
    )
    style.configure("TEntry", fieldbackground=T("entry"), foreground=T("fg"))
    style.configure(
        "Accent.TButton",
        font=("Segoe UI", 10), padding=(10, 5),
        background=T("entry"), foreground=T("fg"),
    )
    style.map(
        "Accent.TButton",
        background=[("active", T("hover")), ("pressed", T("accent"))],
        foreground=[("pressed", T("bg")), ("active", T("fg"))],
    )
    style.configure(
        "Theme.TButton",
        font=("Segoe UI", 12, "bold"), padding=(16, 8),
        background=T("accent"), foreground=T("bg"),
    )
    style.map(
        "Theme.TButton",
        background=[("active", T("hover")), ("pressed", T("accent"))],
        foreground=[("active", T("fg")), ("pressed", T("bg"))],
    )
    style.configure("TNotebook", background=T("bg"), borderwidth=0)
    style.configure("TNotebook.Tab", background=T("entry"), foreground=T("fg"), padding=(16, 6))
    style.map("TNotebook.Tab", background=[("selected", T("accent"))], foreground=[("selected", T("bg"))])
    style.configure("Horizontal.TProgressbar", troughcolor=T("entry"), background=T("accent"))
    style.configure("Treeview", background=T("tree"), foreground=T("fg"), fieldbackground=T("tree"), rowheight=22)
    style.configure("Treeview.Heading", background=T("entry"), foreground=T("fg"))
    style.map("Treeview", background=[("selected", T("accent"))], foreground=[("selected", T("bg"))])
    style.configure(
        "Dark.TCombobox",
        fieldbackground=T("entry"), background=T("entry"),
        foreground=T("fg"), arrowcolor=T("fg"),
    )
    style.map(
        "Dark.TCombobox",
        fieldbackground=[("readonly", T("entry"))],
        foreground=[("readonly", T("fg"))],
        background=[("readonly", T("entry"))],
        selectbackground=[("readonly", T("accent"))],
        selectforeground=[("readonly", T("bg"))],
    )


AERO_PAINTERS: list = []  # header repaints on theme change

# One-line function blurb per tab; shown in the header's blank right side
# whenever that tab is selected (see add_aero_header / _paint_desc).
TAB_DESC = {
    "Quick": "One box for every host: paste transfer.it, gofile, titancloud or archive.org links, add them to a list, download them all.",
    "yt-dlp": "Download videos and playlists from YouTube and 1000+ other sites, with subtitles and format choice.",
    "Transfer.it": "Browse transfer.it shares, pick files, and download them decrypted and resumable (MEGA-backed storage).",
    "Upload": "Upload files to transfer.it and get share links back, with optional expiry.",
    "Links": "Your link library and download history: what was saved, when it expires, and one-click re-download.",
    "Mega": "Download mega.nz links and folders. Paste the link with its key; folders list before you pick.",
    "Gofile": "Download gofile.io shares with a guest account: folder trees, password shares, and resume.",
    "TitanCloud": "Download titancloud.site zfile shares. The anti-bot proof-of-work gate is solved automatically.",
    "Archive.org": "List and download archive.org items file-by-file. No account needed.",
    "Settings": "Theme, accent colour, dark mode, error-log export, and app info.",
}


def _tab_desc_for(book) -> tuple[str, str]:
    """(tab name, description) for the currently selected notebook tab."""
    try:
        idx = book.index(book.select())
        label = str(book.tab(idx, "text") or "")
    except Exception:
        return "", ""
    label = re.sub(r"^[^\w]*\s*", "", label).strip()   # drop the busy/ok status icon
    label = re.sub(r"\s*\(\d+\)$", "", label)          # drop duplicate-tab counter
    return label, TAB_DESC.get(label, "")


def _paint_desc(cv, w: int, name_fill: str, desc_fill: str) -> None:
    """Draw the selected tab's function blurb in the header's blank right side."""
    try:
        book = TAB_BOOK
        name, desc = _tab_desc_for(book)
    except Exception:
        name, desc = "", ""
    if not desc or w < 720:
        return
    x = w - 26
    avail = max(220, w - 430)  # keep well clear of the title block on the left
    chars = max(24, int(avail / 6.4))  # ~6.4 px per char at Segoe UI 9
    words, lines, cur = desc.split(), [], ""
    for wd in words:
        if len(cur) + len(wd) + 1 <= chars:
            cur = (cur + " " + wd).strip()
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    if len(lines) > 2:  # keep it to two lines max
        lines = lines[:2]
        lines[-1] = lines[-1][: chars - 1] + "…"
    if name:
        cv.create_text(x, 32, anchor="e", text=name.upper(),
                       font=("Segoe UI Semibold", 9), fill=name_fill)
    y = 54 if name else 44
    for ln in lines:
        cv.create_text(x, y, anchor="e", text=ln,
                       font=("Segoe UI", 9), fill=desc_fill)
        y += 15


def _aero_logo(cv, x, y, s) -> None:
    """Mini blue-S + up/down arrows logo (the app icon) on the glass header."""
    blue, green, red = T("accent"), "#17a34a", "#8b1a1a"
    t = max(2, int(s * 0.16))
    pts = [(x + 0.62 * s, y + 0.14 * s), (x + 0.30 * s, y + 0.14 * s),
           (x + 0.30 * s, y + 0.40 * s), (x + 0.62 * s, y + 0.62 * s),
           (x + 0.62 * s, y + 0.86 * s), (x + 0.30 * s, y + 0.86 * s)]
    cv.create_line(pts, fill=blue, width=t, joinstyle="round", capstyle="round")
    cv.create_rectangle(x + 0.53 * s, y + 0.10 * s, x + 0.71 * s, y + 0.40 * s, fill=blue, outline="")
    cv.create_rectangle(x + 0.22 * s, y + 0.62 * s, x + 0.40 * s, y + 0.92 * s, fill=blue, outline="")
    ax = x + 0.88 * s
    cv.create_polygon(ax, y + 0.10 * s, ax - 0.13 * s, y + 0.36 * s, ax + 0.13 * s, y + 0.36 * s,
                      fill=green, outline="")
    cv.create_rectangle(ax - 0.05 * s, y + 0.36 * s, ax + 0.05 * s, y + 0.54 * s, fill=green, outline="")
    cv.create_rectangle(ax - 0.05 * s, y + 0.60 * s, ax + 0.05 * s, y + 0.76 * s, fill=red, outline="")
    cv.create_polygon(ax, y + 0.98 * s, ax - 0.13 * s, y + 0.76 * s, ax + 0.13 * s, y + 0.76 * s,
                      fill=red, outline="")


def add_wrap_buttons(parent, pady=(8, 0), padx=0) -> "callable":
    """A button bar that flows: add buttons with .add(btn) and whenever the
    window resizes they re-wrap onto more lines instead of clipping off the
    edge (plain pack(side=left) just hid features on narrow windows)."""
    import tkinter as tk
    from tkinter import ttk

    container = ttk.Frame(parent)
    container.grid(row=99, column=0, columnspan=99, sticky="ew", pady=pady)
    container.columnconfigure(0, weight=1)
    specs: list[tuple[str, object]] = []  # (text, command)
    last_w = [-1]

    def reflow() -> None:
        w = container.winfo_width()
        if w <= 1 or not specs:
            return
        last_w[0] = w
        for c in container.winfo_children():
            c.destroy()
        # greedily flow buttons left-to-right; buttons are created as children
        # of their row frame (pack(in_=) silently does nothing across frames,
        # which is what used to pile them all onto one clipped line)
        used = 0
        grid_row = 0
        cur: ttk.Frame | None = None
        for text, cmd in specs:
            # measure with a throwaway probe, then place in the right row
            probe = ttk.Button(container, text=text, command=cmd)
            bw = max(70, probe.winfo_reqwidth()) + 12  # + inter-button gap
            probe.destroy()
            if cur is None or (used and used + bw > w):
                cur = ttk.Frame(container)
                cur.grid(row=grid_row, column=0, sticky="w")
                grid_row += 1
                used = 0
            b = ttk.Button(cur, text=text, command=cmd)
            b.pack(side="left", padx=6, pady=3)
            used += bw

    def on_configure(_e=None) -> None:
        w = container.winfo_width()
        if w <= 1 or w == last_w[0]:
            return
        reflow()

    container.bind("<Configure>", on_configure)

    def add(text: str, command=None) -> None:
        specs.append((text, command))
        if container.winfo_width() > 1:
            reflow()  # re-wrap immediately so the first paint is already correct

    add.reflow = reflow
    return add


def add_aero_header(shell, book) -> None:
    """Vista-style glass gradient band above the tabs, with the app title in
    Segoe UI Light (the font Vista shipped with) and the app logo."""
    import tkinter as tk
    cv = tk.Canvas(shell, height=96, highlightthickness=0, bd=0)
    cv.pack(fill="x", before=book)

    def paint(_e=None) -> None:
        cv.delete("all")
        w = max(cv.winfo_width(), 10)
        h = 96
        fam = _family(theme_name)
        dark = theme_name.endswith("-dark")
        if fam == "xp":
            # Luna title bar: saturated blue gradient, white Tahoma title
            top, bot = T("aero_top"), T("aero_bot")
            for i in range(h):
                cv.create_line(0, i, w, i, fill=_mix(top, bot, i / h))
            cv.create_rectangle(0, h - 3, w, h, fill="#04276b", outline="")
            # white icon tile so the logo pops on Luna blue
            cv.create_rectangle(18, 22, 74, 74, fill="#ffffff", outline="#0a3ea8")
            _aero_logo(cv, 24, 26, 46)
            cv.create_text(88, 38, anchor="w", text="suq_multitool",
                           font=("Tahoma", 20, "bold"), fill="#ffffff")
            cv.create_text(90, 68, anchor="w",
                           text="Windows XP edition · Luna blue",
                           font=("Tahoma", 9), fill="#cfe1fa")
            _paint_desc(cv, w, "#ffffff", "#cfe1fa")
            return
        if fam == "win11":
            # Fluent mica: soft vertical gradient, hairline, accent nav pill
            top, bot = T("aero_top"), T("aero_bot")
            for i in range(h):
                cv.create_line(0, i, w, i, fill=_mix(top, bot, i / h))
            # faint accent wash along the bottom edge, very subtle
            for i in range(14):
                col = _mix(T("accent"), bot, 1 - i / 14 * 0.92)
                col = _mix(col, bot, 0.82)  # keep it whisper-quiet
                cv.create_line(0, h - 1 - i, w, h - 1 - i, fill=col)
            cv.create_line(0, h - 1, w, h - 1, fill=T("card_bd"))
            _aero_logo(cv, 20, 24, 50)
            cv.create_text(88, 40, anchor="w", text="suq_multitool",
                           font=("Segoe UI Semibold", 22), fill=T("fg"))
            cv.create_text(90, 70, anchor="w",
                           text="Windows 11 edition · Fluent design",
                           font=("Segoe UI", 9), fill=T("disabled"))
            cv.create_rectangle(88, 84, 132, 87, fill=T("accent"), outline="")
            _paint_desc(cv, w, T("accent"), T("disabled"))
            return
        if fam == "linux":
            # Yaru: flat header bar; dark mode gets the classic Ubuntu
            # aubergine
            top, bot = T("aero_top"), T("aero_bot")
            for i in range(h):
                cv.create_line(0, i, w, i, fill=_mix(top, bot, i / h))
            cv.create_line(0, h - 1, w, h - 1, fill=T("card_bd"))
            fg_col = "#f6eff3" if dark else T("fg")
            sub_col = "#c9a8bd" if dark else T("disabled")
            _aero_logo(cv, 20, 24, 50)
            cv.create_text(88, 38, anchor="w", text="suq_multitool",
                           font=("Cantarell", 17, "bold"), fill=fg_col)
            cv.create_text(90, 66, anchor="w",
                           text="Linux edition · Yaru style",
                           font=("Cantarell", 9), fill=sub_col)
            cv.create_rectangle(88, 82, 132, 85, fill=T("accent"), outline="")
            _paint_desc(cv, w, fg_col, sub_col)
            return
        top, bot = T("aero_top"), T("bg")
        for i in range(h):
            cv.create_line(0, i, w, i, fill=_mix(top, bot, i / h))
        acc = T("accent")
        # single soft accent line that fades out toward the right edges
        for i in range(w):
            fade = min(1.0, abs(i - w / 2) / (w * 0.55)) ** 2  # 0 center -> 1 edges
            col = _mix(acc, bot, fade * 0.85)
            cv.create_line(i, h - 3, i, h, fill=col)
        _aero_logo(cv, 20, 24, 50)
        cv.create_text(88, 36, anchor="w", text="suq_multitool",
                       font=("Segoe UI Light", 26), fill=T("fg"))
        cv.create_text(90, 68, anchor="w",
                       text="Vista edition · Aero glass",
                       font=("Segoe UI", 9), fill=T("disabled"))
        _paint_desc(cv, w, T("accent"), T("disabled"))

    AERO_PAINTERS.clear()
    AERO_PAINTERS.append(paint)
    cv.bind("<Configure>", paint)
    # re-paint the header (and its tab blurb) whenever the selected tab changes.
    # (the ttk event is <<NotebookTabChanged>>; <<NotebookChanged>> never fires,
    # which left the header stuck showing the first tab's blurb)
    try:
        book.bind("<<NotebookTabChanged>>", lambda _e=None: paint(), add="+")
    except Exception:
        pass
    paint()


def retint(root) -> None:
    """Push the current theme into every widget that is already on screen."""
    try:
        from tkinter import ttk

        style_theme(ttk.Style(root))
    except Exception:
        pass
    for painter in list(AERO_PAINTERS):
        try:
            painter()
        except Exception:
            pass

    def walk(w) -> None:
        try:
            cls = w.winfo_class()
            if getattr(w, "_suq_card", False):
                pass  # the card keeps its own surface color from the theme
            elif getattr(w, "_suq_sash", False):
                w.configure(bg=T("card_bd"))  # keep drag handles visible
            elif cls in ("Tk", "Toplevel", "Frame"):
                w.configure(bg=T("bg"))
            elif cls == "Text":
                w.configure(bg=T("log"), fg=T("log_fg"), insertbackground=T("fg"),
                            highlightbackground=T("hilite"))
            elif cls == "Listbox":
                w.configure(bg=T("entry"), fg=T("fg"), selectbackground=T("accent"),
                            highlightbackground=T("hilite"))
            elif cls == "Entry":
                w.configure(bg=T("entry"), fg=T("fg"), insertbackground=T("fg"),
                            highlightbackground=T("hilite"))
            elif cls == "Spinbox":
                w.configure(bg=T("entry"), fg=T("fg"), insertbackground=T("fg"),
                            buttonbackground=T("entry"), highlightbackground=T("hilite"))
            elif cls == "Canvas":
                w.configure(bg=T("bg"))
            elif cls == "Label":
                w.configure(bg=T("bg"), fg=T("fg"))
            elif cls == "Checkbutton":
                w.configure(bg=T("bg"), fg=T("fg"), selectcolor=T("entry"),
                            activebackground=T("bg"), activeforeground=T("fg"))
            elif cls == "Treeview":
                # ttk.Treeview rejects -background/-foreground via configure;
                # colors come from the style, row tags are set directly.
                configure_tree_tags(w)
            elif cls == "TLabel":
                w.configure(background=T("bg"), foreground=T("fg"))
        except Exception:
            pass
        for child in w.winfo_children():
            walk(child)

    walk(root)


def fit_window(root, min_w: int, min_h: int) -> None:
    """Open the window big enough to show everything: at least min_w x min_h,
    grown to the content's requested size, never larger than ~95% of the screen."""
    import tkinter as tk
    root.update_idletasks()
    req_w, req_h = root.winfo_reqwidth(), root.winfo_reqheight()
    w, h = max(req_w, min_w), max(req_h, min_h)
    try:
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w = min(w, int(sw * 0.95))
        h = min(h, int(sh * 0.92))
    except tk.TclError:
        pass
    root.geometry(f"{w}x{h}")
    root.minsize(min(min_w, w), min(min_h, h))


def restore_geometry(root) -> bool:
    """Apply the remembered window size/position (settings win_geom) if there is
    one and it still fits on the current screen. True when applied."""
    import tkinter as tk
    geo = str(load_settings().get("win_geom") or "").strip()
    m = re.match(r"^(\d+)x(\d+)([+-]\d+[+-]\d+)?$", geo)
    if not m:
        return False
    w, h = int(m.group(1)), int(m.group(2))
    try:
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        if w < 500 or h < 400 or w > sw or h > sh:
            return False  # stale size from another monitor: fall back to fit_window
        root.geometry(geo)
        return True
    except (tk.TclError, ValueError):
        return False


def remember_geometry(root) -> None:
    """Save the window's size/position after the user changes it (debounced,
    so dragging around does not hammer the disk)."""
    box = {"job": None}

    def _write() -> None:
        box["job"] = None
        try:
            save_setting("win_geom",
                         f"{root.winfo_width()}x{root.winfo_height()}"
                         f"+{root.winfo_x()}+{root.winfo_y()}")
        except Exception:
            pass

    def _on_config(_e=None) -> None:
        if box["job"] is not None:
            try:
                root.after_cancel(box["job"])
            except Exception:
                pass
        box["job"] = root.after(900, _write)

    root.bind("<Configure>", _on_config)


def make_block_resizable(block, min_h: int = 40, manager: str = "grid") -> None:
    """Give a block a drag-sash on its bottom edge so the user can resize it.

    Until the first drag the block keeps its natural size. Dragging the sash
    pins the block to a pixel height and zeroes its grid row's weight, so a
    later window resize cannot override the user's choice. Pass frames
    (LabelFrames, host frames); leaf widgets like Text/Treeview should be
    gridded inside a host frame first. ``manager`` is the geometry manager
    the block uses for ITS OWN children (Tk forbids mixing pack and grid in
    one parent, so the sash must join whichever one is already in use).
    """
    import tkinter as tk

    st = {"frozen": False, "h": 0, "y0": 0, "h0": 0}

    def freeze() -> None:
        """Pin the block at its CURRENT height so later window resizes don't
        override the user's layout. Safe to call repeatedly."""
        if st["frozen"]:
            return
        st["frozen"] = True
        try:
            st["h"] = block.winfo_height() or block.winfo_reqheight() or min_h
        except Exception:
            st["h"] = min_h
        try:
            if manager == "pack":
                block.pack_propagate(False)
            else:
                info = block.grid_info()
                block.master.grid_rowconfigure(int(info.get("row", 0)), weight=0)
                block.grid_propagate(False)
        except Exception:
            pass
        try:
            block.configure(height=st["h"])
        except Exception:
            pass
        # Re-wire the block's OWN children so the content row fills the space
        # above the sash instead of being squashed into it. (Without this the
        # content stays at its requested height and the block just grows empty.)
        try:
            srow = int(sash.grid_info().get("row", 999))
            for c in block.winfo_children():
                if c is sash:
                    continue
                try:
                    ci = c.grid_info()
                    crow = int(ci.get("row", 0))
                    if crow < srow:
                        block.grid_rowconfigure(crow, weight=1)
                        if ci.get("sticky"):
                            c.grid(sticky="nsew")
                except Exception:
                    pass
        except Exception:
            pass

    def press(e) -> None:
        freeze()
        st["y0"] = e.y_root
        st["h0"] = block.winfo_height() or st["h"]

    def drag(e) -> None:
        if not st["frozen"]:
            return
        st["h"] = max(min_h, st["h0"] + (e.y_root - st["y0"]))
        try:
            block.configure(height=st["h"])
        except Exception:
            pass

    sash = tk.Frame(block, height=5, bg=T("card_bd"), cursor="sb_v_double_arrow")
    sash._suq_sash = True  # retint keeps this a visible handle colour
    try:
        if manager == "pack":
            sash.pack(side="bottom", fill="x")
        else:
            # content rows are 0..N; put the sash on the row right after the
            # highest content row so it never sits between content rows
            maxrow = 0
            for c in block.winfo_children():
                try:
                    maxrow = max(maxrow, int(c.grid_info().get("row", 0)))
                except Exception:
                    pass
            sash.grid(row=maxrow + 1, column=0, columnspan=10, sticky="ew")
    except Exception:
        pass
    sash.bind("<ButtonPress-1>", press, add="+")
    sash.bind("<B1-Motion>", drag, add="+")
    # No <Map> freeze: ttk frames don't emit it, and freezing on the first
    # <Configure> would pin the block at its collapsed height before layout
    # completes. The block stays naturally sized until the user drags the
    # sash; press() then captures the real height and pins it from there.


# Five editions, each with a light and a dark variant ("<fam>" / "<fam>-dark").
FAMILIES = ["vista", "xp", "win11", "linux"]
FAMILY_NICE = {"vista": "Vista Aero", "xp": "Windows XP", "win11": "Windows 11",
               "linux": "Linux"}
FAMILY_ICONS = {"vista": "✨", "xp": "🪟", "win11": "⊞", "linux": "🐧"}
THEME_VARRADIOS: list = []  # Settings-tab edition radio StringVars, synced by set_theme
MODE_SWITCHES: list = []    # canvas dark-mode switches, repainted by set_theme


def _family(name: str) -> str:
    """'win11-dark' -> 'win11'; anything else passes through."""
    return name[:-5] if name.endswith("-dark") else name


def app_window_title() -> str:
    nice = "Aero Midnight" if theme_name == "vista-dark" else \
        FAMILY_NICE.get(_family(theme_name), theme_name)
    return f"suq_multitool {APP_VERSION} — {nice}"


def theme_button_text() -> str:
    """Label for the cycle button: shows the NEXT edition it will switch to."""
    fam = _family(theme_name)
    try:
        i = FAMILIES.index(fam)
    except ValueError:
        nxt = FAMILIES[0]
    else:
        nxt = FAMILIES[(i + 1) % len(FAMILIES)]
    return f"{FAMILY_ICONS[nxt]}  {FAMILY_NICE[nxt]}"


def mode_button_text() -> str:
    return "☀  Light mode" if theme_name.endswith("-dark") else "🌙  Dark mode"


def add_mode_switch(parent) -> "tk.Frame":
    """A sliding pill switch for dark mode, macOS-style."""
    import tkinter as tk

    # bd=0/highlightthickness=0 are not enough: ttk.Frame parents use the
    # "clam" focus border, which tk.Label/Frame ignore (they show default
    # sunken/raised borders) - hence the stray box around the label.
    frm = tk.Frame(parent, bd=0, highlightthickness=0)
    cv = tk.Canvas(frm, width=54, height=26, highlightthickness=0, bd=0, cursor="hand2")
    cv.pack(side="left", padx=(0, 8))

    def paint(_e=None) -> None:
        # NOTE: don't configure(bg=...) here — a Configure event fires after the
        # theme switches and would repaint the canvas with the OLD theme color
        # (leaving a mismatched box around the pill). retint()'s walk() handles
        # the canvas background; this only draws the pill itself.
        cv.delete("all")
        on = theme_name.endswith("-dark")
        w, h, r = 54, 26, 13
        # track
        pts = [r, 1, w - r, 1, w, 1, w, h - 1, w - r, h - 1, r, h - 1,
               0, h - 1, 0, 1, r, 1]
        track = T("accent") if on else _mix(T("entry"), T("disabled"), 0.55)
        cv.create_polygon(pts, smooth=True, fill=track, outline="")
        # knob slides left (light) / right (dark)
        kx = w - 14 if on else 14
        cv.create_oval(kx - 9, 4, kx + 9, 22, fill="#ffffff",
                       outline=_mix(track, "#000000", 0.15))
        # the label next to the switch shows the current mode
        try:
            lbl.configure(text="Dark" if on else "Light",
                          bg=T("bg"), fg=T("fg"))
        except Exception:
            pass

    cv._suq_paint = paint  # kept so set_theme can repaint it
    cv.bind("<Button-1>", lambda e: toggle_mode())
    cv.bind("<Configure>", paint)
    MODE_SWITCHES.append(cv)
    lbl = tk.Label(frm, text="Light", bg=T("bg"), fg=T("fg"), bd=0, highlightthickness=0)
    lbl.pack(side="left")
    cv._suq_lbl = lbl
    paint()
    return frm


def add_theme_toggle(parent):
    """Frame with just the dark-mode switch; theme selection happens in
    the Themes dropdown."""
    import tkinter as tk

    frm = tk.Frame(parent)
    add_mode_switch(frm).pack(side="left")
    return frm


def set_theme(name: str) -> None:
    """Switch to a theme by name and repaint everything already on screen."""
    global theme_name
    if name not in THEMES:
        return
    theme_name = name
    _save_theme()
    if APP_ROOT is not None:
        try:
            APP_ROOT.title(app_window_title())
        except Exception:
            pass
        retint(APP_ROOT)
    label = theme_button_text()
    for btn in THEME_BUTTONS:
        try:
            btn.configure(text=label)
        except Exception:
            pass
    for sw in MODE_SWITCHES:
        try:
            sw._suq_paint()
        except Exception:
            pass
    nice = FAMILY_NICE.get(_family(theme_name), _family(theme_name))
    for var in THEME_VARRADIOS:
        try:
            var.set(nice)
        except Exception:
            pass
    for var, prefix in THEME_LABELS:
        try:
            var.set(prefix + theme_name)
        except Exception:
            pass


def toggle_theme() -> None:
    """Cycle themes (Vista -> XP -> Win11 -> Linux), keeping the
    current light/dark mode."""
    fam = _family(theme_name)
    dark = theme_name.endswith("-dark")
    try:
        i = FAMILIES.index(fam)
    except ValueError:
        i = 0
    nxt = FAMILIES[(i + 1) % len(FAMILIES)]
    set_theme(nxt + ("-dark" if dark else ""))


def toggle_mode() -> None:
    """Flip the current edition between its light and dark variant."""
    fam = _family(theme_name)
    if theme_name.endswith("-dark"):
        set_theme(fam)
    else:
        set_theme(fam + "-dark")


# --- error log ----------------------------------------------------------------

ERROR_LOG: list = []  # (timestamp, source, message, traceback)


def log_error(source: str, message: str = "") -> None:
    """Record an error for the export button in Settings. Never raises."""
    try:
        import traceback
        tb = "".join(traceback.format_exception(*sys.exc_info())).strip()
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        ERROR_LOG.append((stamp, source, str(message), tb))
    except Exception:
        pass


def export_error_log() -> None:
    """Save everything captured in ERROR_LOG to a text file."""
    from tkinter import filedialog, messagebox

    if APP_ROOT is None:
        return
    path = filedialog.asksaveasfilename(
        parent=APP_ROOT,
        title="Export error log",
        defaultextension=".txt",
        initialfile="suq_multitool_errorlog.txt",
        filetypes=[("Text file", "*.txt"), ("All files", "*.*")])
    if not path:
        return
    try:
        lines = ["suq_multitool error log", f"Exported: {time.strftime('%Y-%m-%d %H:%M:%S')}",
                 f"Version: {APP_VERSION}", "=" * 70]
        if not ERROR_LOG:
            lines.append("")
            lines.append("No errors recorded during this run.")
        for stamp, source, msg, tb in ERROR_LOG:
            lines += ["", f"[{stamp}]  {source}", msg]
            if tb:
                lines += [tb]
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
    except Exception as exc:
        toast(f"Could not write the log: {exc}", "fail")
        return
    toast(f"Error log exported ({len(ERROR_LOG)} error{'s' if len(ERROR_LOG) != 1 else ''})",
          "ok")


# --- crypto (pycryptodome preferred, cryptography as fallback) ---------------

try:
    from Cryptodome.Cipher import AES as _AES
    from Cryptodome.Util import Counter as _Counter

    def _new_ctr(aes_key: bytes, nonce: bytes, block_index: int):
        ctr = _Counter.new(64, prefix=nonce, initial_value=block_index)
        return _AES.new(aes_key, _AES.MODE_CTR, counter=ctr)

    def _aes_cbc_decrypt(key: bytes, data: bytes) -> bytes:
        return _AES.new(key, _AES.MODE_CBC, b"\x00" * 16).decrypt(data)

except ImportError:
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except ImportError:
        _AES = None

        def _new_ctr(aes_key: bytes, nonce: bytes, block_index: int):
            raise RuntimeError("Missing crypto library. Run: pip install pycryptodome")

        def _aes_cbc_decrypt(key: bytes, data: bytes) -> bytes:
            raise RuntimeError("Missing crypto library. Run: pip install pycryptodome")
    else:
        def _new_ctr(aes_key: bytes, nonce: bytes, block_index: int):
            iv = nonce + block_index.to_bytes(8, "big")
            return Cipher(algorithms.AES(aes_key), modes.CTR(iv)).decryptor()

        def _aes_cbc_decrypt(key: bytes, data: bytes) -> bytes:
            dec = Cipher(algorithms.AES(key), modes.CBC(b"\x00" * 16)).decryptor()
            return dec.update(data) + dec.finalize()


def b64url_decode(s: str | bytes) -> bytes:
    if isinstance(s, str):
        s = s.encode()
    return base64.urlsafe_b64decode(s + b"=" * ((-len(s)) % 4))


def a32_to_bytes(a: list[int]) -> bytes:
    return struct.pack(f">{len(a)}I", *(x & 0xFFFFFFFF for x in a))


def bytes_to_a32(b: bytes) -> list[int]:
    if len(b) % 4:
        b += b"\x00" * (4 - len(b) % 4)
    return list(struct.unpack(f">{len(b) // 4}I", b))


def attr_key(key_a32: list[int]) -> bytes:
    k = list(key_a32) + [0] * max(0, 8 - len(key_a32))
    return a32_to_bytes([k[0] ^ k[4], k[1] ^ k[5], k[2] ^ k[6], k[3] ^ k[7]])


def decrypt_attr(enc_b64: str, key_a32: list[int]) -> dict | None:
    raw = b64url_decode(enc_b64)
    if len(raw) % 16:
        raw += b"\x00" * (16 - len(raw) % 16)
    plain = _aes_cbc_decrypt(attr_key(key_a32), raw)
    if not plain.startswith(b"MEGA"):
        return None
    body = plain[4:].rstrip(b"\x00").rstrip()
    end = body.rfind(b"}")
    if end < 0:
        return None
    try:
        return json.loads(body[: end + 1].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def decrypt_range(aes_key: bytes, nonce: bytes, start: int, data: bytes) -> bytes:
    """AES-CTR decrypt a ciphertext slice that begins at absolute offset `start`."""
    block = start // 16
    skip = start % 16
    cipher = _new_ctr(aes_key, nonce, block)
    if skip:
        data = b"\x00" * skip + data
    plain = cipher.decrypt(data) if hasattr(cipher, "decrypt") else cipher.update(data) + cipher.finalize()
    return plain[skip:]


# --- Gofile (self-contained, no external module) ------------------------------

GF_API = "https://api.gofile.io"
GF_UA = "Mozilla/5.0"
GF_LOCALE = "en-US"
GF_SALT = os.environ.get("GOFILE_WT_SALT", "12af056dacea0b")
GF_BAD = '<>:"|?*'


def gf_website_token(account_token: str, offset: int = 0) -> str:
    window = int(time.time()) // 14400 + offset
    data = f"{GF_UA}::{GF_LOCALE}::{account_token}::{window}::{GF_SALT}"
    return hashlib.sha256(data.encode()).hexdigest()


def gf_api(method: str, path: str, token: str = "", offset: int = 0) -> dict:
    headers = {"User-Agent": GF_UA, "Accept": "*/*", "Connection": "keep-alive"}
    if token:
        headers["Authorization"] = "Bearer " + token
        headers["X-Website-Token"] = gf_website_token(token, offset)
        headers["X-BL"] = GF_LOCALE
        headers["Cookie"] = "accountToken=" + token
        headers["Origin"] = "https://gofile.io"
        headers["Referer"] = "https://gofile.io/"
    last = None
    for attempt in range(5):
        req = urllib.request.Request(GF_API + path, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode())
            break
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code == 429:
                time.sleep(min(8, 2 * (attempt + 1)))
                continue
            raise
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(min(8, 1.5 ** attempt))
    else:
        raise RuntimeError(f"gofile rate limit, wait a minute: {last}")
    if body.get("status") != "ok":
        raise RuntimeError(body.get("status") or "gofile error")
    return body.get("data") or {}


def gf_guest_token() -> str:
    remember = (APP_DIR / ".gofile_token.txt")
    if remember.exists():
        saved = remember.read_text(encoding="utf-8").strip()
        if saved:
            return saved
    last = None
    for offset in (0, -1):
        try:
            data = gf_api("POST", "/accounts", offset=offset)
            token = data.get("token") or ""
            if token:
                remember.write_text(token, encoding="utf-8")
                return token
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise RuntimeError(f"could not create a gofile guest account: {last}")


def gf_content_id(url: str) -> str:
    text = url.strip().rstrip("/")
    if "/d/" in text:
        text = text.split("/d/", 1)[1]
    text = text.split("?", 1)[0].split("#", 1)[0]
    if not text:
        raise ValueError("paste a gofile.io/d/ link")
    return text


def gf_fetch(token: str, cid: str, password: str = "") -> dict:
    q = "cache=true&sortField=createTime&sortDirection=1"
    if password:
        q += "&password=" + hashlib.sha256(password.encode()).hexdigest()
    last = None
    for offset in (0, -1):
        try:
            return gf_api("GET", f"/contents/{cid}?{q}", token, offset)
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise RuntimeError(str(last))


def gf_safe(name: str) -> str:
    name = "".join("_" if c in GF_BAD or ord(c) < 32 else c for c in name)
    return name.rstrip(" .") or "unnamed"


def gf_list_files(token: str, cid: str, password: str = "") -> tuple[str, list[dict]]:
    root = gf_fetch(token, cid, password)
    title = gf_safe(root.get("name") or cid)
    files: list[dict] = []

    def walk(node: dict, rel: Path) -> None:
        children = node.get("children") or node.get("contents") or {}
        items = list(children.values()) if isinstance(children, dict) else list(children)
        for child in items:
            kind = child.get("type")
            name = gf_safe(child.get("name") or child.get("id") or "file")
            if kind == "folder":
                nested = child
                if "children" not in child and child.get("id"):
                    nested = gf_fetch(token, child["id"], password)
                walk(nested, rel / name)
            else:
                link = child.get("link") or ""
                if not link:
                    continue
                files.append({"name": name, "rel": rel / name, "size": int(child.get("size") or 0), "link": link})

    walk(root, Path())
    files.sort(key=lambda f: str(f["rel"]).lower())
    return title, files


def gf_download_one(item: dict, dest: Path, conns: int, progress, cancel, token: str = "") -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    size = item["size"]
    if dest.exists() and size and dest.stat().st_size == size:
        progress.add(size)
        return "skip"
    part = dest.with_name(dest.name + ".part")
    if part.exists() and size and part.stat().st_size == size:
        os.replace(part, dest)
        progress.add(size)
        return "skip"
    # GoFile's store servers only send raw bytes when the accountToken cookie is
    # present; without it the link answers with an HTML page (verified live 2026-12).
    if not token:
        token = gf_guest_token()
    req = urllib.request.Request(item["link"], headers={"User-Agent": GF_UA, "Cookie": "accountToken=" + token})
    with urllib.request.urlopen(req, timeout=120) as resp:
        if "text/html" in (resp.headers.get("Content-Type") or "").lower():
            raise OSError("gofile returned a web page instead of the file - link may be dead, private, or blocked")
        total = int(resp.headers.get("Content-Length") or size or 0)
        with open(part, "wb") as fh:
            while True:
                if cancel.is_set():
                    raise Cancelled()
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
                progress.add(len(chunk))
        if total and part.stat().st_size != total:
            raise OSError(f"short file {part.stat().st_size} != {total}")
    os.replace(part, dest)
    return "ok"


def gf_fmt(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{int(n)}B" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}TB"


# --- link index (uploads + downloads) ----------------------------------------

LINKS_FILE = (APP_DIR / ".links_index.json")


def load_links() -> list[dict]:
    if not LINKS_FILE.exists():
        return []
    try:
        data = json.loads(LINKS_FILE.read_text(encoding="utf-8"))
        return data.get("links") or []
    except (OSError, json.JSONDecodeError):
        return []


def save_links(items: list[dict]) -> None:
    try:
        LINKS_FILE.write_text(json.dumps({"links": items}, indent=2), encoding="utf-8")
    except OSError:
        pass


def _parse_expiry_days(text: str) -> int:
    text = (text or "90d").strip().lower()
    if text.endswith("d") and text[:-1].isdigit():
        return int(text[:-1])
    return 90


def add_link(
    url: str,
    kind: str,
    service: str,
    created: str | None = None,
    expiry_days: int = 90,
    title: str = "",
    note: str = "",
    size: int = 0,
    downloaded: bool = False,
) -> None:
    url = (url or "").strip()
    if not url:
        return
    items = load_links()
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    for it in items:
        if it.get("url") == url:
            it["kind"] = kind
            it["service"] = service
            if created:
                it["created"] = created
            it["expiry_days"] = expiry_days
            if title:
                it["title"] = title
            if note:
                it["note"] = note
            if size:
                it["size"] = int(size)
            if downloaded:
                it["downloaded"] = True
                it["downloaded_at"] = now
            it["updated"] = now
            save_links(items)
            return
    items.insert(0, {
        "url": url,
        "kind": kind,
        "service": service,
        "created": created or now,
        "expiry_days": expiry_days,
        "title": title or "",
        "note": note or "",
        "size": int(size or 0),
        "downloaded": bool(downloaded),
        "downloaded_at": now if downloaded else "",
        "updated": now,
    })
    save_links(items)


def link_history() -> list[dict]:
    """Indexed links that were actually downloaded, newest download first."""
    items = [it for it in load_links() if it.get("downloaded")]
    items.sort(key=lambda it: it.get("downloaded_at") or "", reverse=True)
    return items


def export_links_csv() -> str:
    """Write the link index to a CSV and return the path."""
    import csv
    from tkinter import filedialog

    path = filedialog.asksaveasfilename(
        title="Export links as CSV",
        defaultextension=".csv",
        filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        initialfile="links_export.csv",
    )
    if not path:
        return ""
    items = load_links()
    cols = ["url", "kind", "service", "title", "size", "created", "expiry_days", "downloaded", "downloaded_at", "note"]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for it in items:
            w.writerow(it)
    return path


def import_links_csv(parent) -> None:
    """Merge links from a CSV (or JSON) file into the index."""
    import csv
    import json as _json
    from tkinter import filedialog, messagebox, ttk as _ttk

    root = parent.winfo_toplevel()
    path = filedialog.askopenfilename(
        title="Import links",
        filetypes=[("CSV / JSON", "*.csv *.json"), ("All files", "*.*")],
    )
    if not path:
        return
    rows: list[dict] = []
    try:
        if path.lower().endswith(".json"):
            data = _json.loads(Path(path).read_text(encoding="utf-8"))
            rows = data.get("links") if isinstance(data, dict) else data
        else:
            with open(path, newline="", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
    except Exception as exc:  # noqa: BLE001
        messagebox.showerror("Import", f"Could not read {path}: {exc}")
        return
    added = updated = 0
    existing = {it.get("url"): it for it in load_links()}
    for row in rows:
        url = (row.get("url") or "").strip()
        if not url:
            continue
        it = existing.get(url)
        if it is None:
            add_link(
                url,
                row.get("kind") or "download",
                row.get("service") or "other",
                created=row.get("created") or None,
                expiry_days=int(row.get("expiry_days") or 90) if str(row.get("expiry_days") or "").isdigit() else 90,
                title=row.get("title") or "",
                note=row.get("note") or "imported",
                size=int(row.get("size") or 0) if str(row.get("size") or "").isdigit() else 0,
                downloaded=str(row.get("downloaded") or "").lower() in ("1", "true", "yes"),
            )
            added += 1
        else:
            updated += 1
    messagebox.showinfo("Import", f"Imported {path.name}\n{added} new, {updated} already in the index.")


def find_duplicate_links() -> list[str]:
    """Human-readable description of duplicate files in the index (same size + name, different URL)."""
    from collections import defaultdict

    groups: dict[tuple, list[dict]] = defaultdict(list)
    for it in load_links():
        size = int(it.get("size") or 0)
        if size <= 0:
            continue
        key = (size, (it.get("title") or "").strip().lower())
        groups[key].append(it)
    dupes = []
    for (size, title), items in groups.items():
        urls = {it.get("url") for it in items}
        if len(urls) > 1:
            dupes.append(f"{title or '(untitled)'}  {_fmt(size)}  in {len(urls)} links")
    return dupes


def days_left(item: dict) -> int:
    try:
        created = time.strptime(item.get("created") or "", "%Y-%m-%dT%H:%M:%S")
        created_ts = time.mktime(created)
    except (ValueError, OverflowError):
        return 0
    expiry_ts = created_ts + int(item.get("expiry_days") or 90) * 86400
    return max(0, int((expiry_ts - time.time()) // 86400))


def link_created_ts(nodes: list[dict]) -> str | None:
    """Best-effort creation time from MEGA/transfer.it node timestamps."""
    best = 0
    for n in nodes:
        ts = n.get("ts") or 0
        if isinstance(ts, (int, float)) and ts > best:
            best = int(ts)
    if best:
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(best))
    return None

_seq = 0
_seq_lock = threading.Lock()


def _next_id() -> int:
    global _seq
    with _seq_lock:
        _seq += 1
        return _seq


def api(xh: str, payload: list[dict], retries: int = 6) -> object:
    last = None
    for attempt in range(retries):
        req = urllib.request.Request(
            f"{API}?id={_next_id()}&x={xh}",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "User-Agent": UA},
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.loads(resp.read().decode())
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(min(20, 1.5 ** attempt))
            continue
        if isinstance(body, int):
            if body == -3:  # EAGAIN
                time.sleep(min(20, 1.5 ** attempt))
                last = RuntimeError(f"MEGA EAGAIN ({body})")
                continue
            raise RuntimeError(f"MEGA error {body}")
        item = body[0]
        if isinstance(item, int) and item < 0:
            if item == -3:
                time.sleep(min(20, 1.5 ** attempt))
                last = RuntimeError(f"MEGA EAGAIN ({item})")
                continue
            raise RuntimeError(f"MEGA error {item}")
        return item
    raise RuntimeError(f"API failed: {last}")


def parse_xh(url_or_xh: str) -> str:
    text = url_or_xh.strip().rstrip("/")
    if "/t/" in text:
        text = text.split("/t/", 1)[1]
    elif "transfer.it/" in text:
        text = text.split("transfer.it/", 1)[1]
    text = text.split("?", 1)[0].split("#", 1)[0]
    text = text.strip("/")
    if len(text) < 12:
        raise SystemExit(f"not a transfer.it handle: {url_or_xh}")
    return text[:12]


def list_nodes(xh: str) -> list[dict]:
    res = api(xh, [{"a": "f", "c": 1, "r": 1}])
    return res["f"]


MEGA_API = "https://g.api.mega.co.nz/cs"


def parse_mega_link(url: str) -> tuple[str, str, bytes]:
    """Return kind (folder/file), id, and raw key from a public mega.nz link."""
    text = url.strip()
    if "#" not in text:
        raise ValueError("Link needs the #key part. Copy the full mega.nz link.")
    left, key_part = text.split("#", 1)
    key_part = key_part.split("?", 1)[0].split("/")[0]
    kind = "folder" if "/folder/" in left or "/#F!" in text else "file"
    node_id = left.rstrip("/").split("/")[-1]
    if "!" in node_id:
        node_id = node_id.split("!")[-1]
    if not node_id or not key_part:
        raise ValueError("Not a mega.nz link.")
    return kind, node_id, b64url_decode(key_part)


def mega_api(node: str, payload: list[dict], retries: int = 6) -> object:
    last = None
    for attempt in range(retries):
        req = urllib.request.Request(
            f"{MEGA_API}?id={_next_id()}&n={node}",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "User-Agent": UA},
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.loads(resp.read().decode())
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(min(20, 1.5 ** attempt))
            continue
        if isinstance(body, int):
            raise RuntimeError(f"MEGA error {body}")
        item = body[0]
        if isinstance(item, int) and item < 0:
            if item == -3:
                time.sleep(min(20, 1.5 ** attempt))
                last = RuntimeError("MEGA busy")
                continue
            raise RuntimeError(f"MEGA error {item}")
        return item
    raise RuntimeError(f"MEGA API failed: {last}")


def _aes_ecb(key: bytes, data: bytes) -> bytes:
    if len(key) < 16:
        key = key.ljust(16, b"\x00")
    key = key[:16]
    try:
        from Cryptodome.Cipher import AES as _AES
        return _AES.new(key, _AES.MODE_ECB).decrypt(data)
    except ImportError:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        dec = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
        return dec.update(data) + dec.finalize()


def mega_public_files(url: str) -> tuple[str, list[dict]]:
    kind, node_id, share_key = parse_mega_link(url)
    if kind == "file":
        info = mega_api(node_id, [{"a": "g", "p": node_id, "g": 1, "ssl": 1}])
        size = int(info.get("s") or 0)
        key = bytes_to_a32(share_key[:32] if len(share_key) >= 32 else share_key)
        name = "mega_file"
        at = info.get("at")
        if at:
            attr = decrypt_attr(at, key)
            if attr and attr.get("n"):
                name = safe_name(attr["n"])
        return node_id, [{
            "h": node_id,
            "name": name,
            "rel": Path(name),
            "size": size,
            "key": key,
            "mega": True,
        }]

    res = mega_api(node_id, [{"a": "f", "c": 1, "r": 1}])
    nodes = res["f"]
    by_h = {n["h"]: n for n in nodes}
    keys: dict[str, list[int]] = {}
    names: dict[str, str] = {}
    folder_key = share_key[:16]

    def node_key(n: dict) -> list[int] | None:
        raw = n.get("k") or ""
        if ":" in raw:
            raw = raw.split(":", 1)[1]
        if not raw:
            return None
        enc = b64url_decode(raw)
        if n.get("t") == 0:
            plain = _aes_ecb(folder_key, enc[:32] if len(enc) >= 32 else enc)
            return bytes_to_a32(plain[:32])
        plain = _aes_ecb(folder_key, enc[:16])
        return bytes_to_a32(plain[:16])

    for n in nodes:
        key = node_key(n)
        if not key:
            continue
        keys[n["h"]] = key
        attr = decrypt_attr(n.get("a") or "", key)
        names[n["h"]] = safe_name((attr or {}).get("n") or n["h"])

    root = node_id if node_id in by_h else next(
        (n["h"] for n in nodes if n.get("t") == 1 and not n.get("p")), node_id
    )

    def rel(handle: str) -> Path:
        parts: list[str] = []
        cur = handle
        seen = set()
        while cur and cur != root and cur not in seen:
            seen.add(cur)
            node = by_h.get(cur)
            if node is None:
                break
            if node.get("t") == 1 and cur in names:
                parts.append(names[cur])
            cur = node.get("p") or ""
        return Path(*reversed(parts)) if parts else Path()

    files = []
    for n in nodes:
        if n.get("t") != 0 or n["h"] not in keys:
            continue
        files.append({
            "h": n["h"],
            "name": names.get(n["h"], n["h"]),
            "rel": rel(n["p"]) / names.get(n["h"], n["h"]),
            "size": int(n.get("s") or 0),
            "key": keys[n["h"]],
            "mega": True,
        })
    files.sort(key=lambda f: str(f["rel"]).lower())
    return node_id, files


def download_url(xh: str, handle: str) -> str:
    res = api(xh, [{"a": "g", "n": handle, "g": 1, "ssl": 1}])
    return res["g"]


def mega_download_url(node: str) -> str:
    res = mega_api(node, [{"a": "g", "g": 1, "ssl": 1}])
    return res["g"]
    res = api(xh, [{"a": "g", "n": handle, "g": 1, "ssl": 1}])
    return res["g"]


# --- listing ------------------------------------------------------------------

WIN_BAD = '<>:"|?*'


def safe_name(name: str) -> str:
    name = "".join("_" if c in WIN_BAD or ord(c) < 32 else c for c in name)
    name = name.rstrip(" .")
    return name or "unnamed"


def build_files(nodes: list[dict]) -> list[dict]:
    by_h = {n["h"]: n for n in nodes}
    names: dict[str, str] = {}
    keys: dict[str, list[int]] = {}
    for n in nodes:
        key = bytes_to_a32(b64url_decode(n["k"]))
        keys[n["h"]] = key
        attr = decrypt_attr(n["a"], key)
        names[n["h"]] = safe_name((attr or {}).get("n") or n["h"])

    root = next(n["h"] for n in nodes if n.get("p") == "" and n.get("t") == 1)

    def rel(handle: str) -> Path:
        parts: list[str] = []
        cur = handle
        seen = set()
        while cur and cur != root and cur not in seen:
            seen.add(cur)
            node = by_h.get(cur)
            if node is None:
                break
            if node.get("t") == 1:
                parts.append(names[cur])
            cur = node.get("p") or ""
        return Path(*reversed(parts)) if parts else Path()

    files = []
    for n in nodes:
        if n.get("t") != 0:
            continue
        files.append(
            {
                "h": n["h"],
                "name": names[n["h"]],
                "rel": rel(n["p"]) / names[n["h"]],
                "size": int(n.get("s") or 0),
                "key": keys[n["h"]],
            }
        )
    files.sort(key=lambda f: str(f["rel"]).lower())
    return files


# --- download -----------------------------------------------------------------

class Progress:
    def __init__(self, total: int):
        self.total = total
        self.done = 0
        self.downloaded = 0
        self.lock = threading.Lock()
        self.t0 = time.monotonic()
        self._mark_t = self.t0
        self._mark_done = 0
        self.current = 0.0

    def add(self, n: int, *, real: bool = True) -> None:
        with self.lock:
            self.done += n
            if real:
                self.downloaded += n

    def sample(self) -> tuple[float, float, float]:
        """Return percent, average bytes/s, and current bytes/s. Skips do not count as speed."""
        now = time.monotonic()
        with self.lock:
            done = self.done
            downloaded = self.downloaded
            if now - self._mark_t >= 0.4:
                self.current = (downloaded - self._mark_done) / max(now - self._mark_t, 0.001)
                self._mark_t = now
                self._mark_done = downloaded
            current = self.current
        avg = downloaded / max(now - self.t0, 0.001)
        pct = (100.0 * done / self.total) if self.total else 100.0
        return pct, avg, current

    def line(self, extra: str = "") -> str:
        pct, avg, current = self.sample()
        with self.lock:
            done = self.done
        rate = current or avg
        left = max(0, self.total - done)
        eta = _fmt_eta(left / rate) if rate > 1 else "--"
        return f"{pct:5.1f}%  {_fmt(done)}/{_fmt(self.total)}  now {_fmt(current)}/s  avg {_fmt(avg)}/s  ETA {eta}  {extra}"


class _EntryTap:
    """Counts bytes for ONE Transfer.it queue entry while forwarding every
    byte to the global bar. download_one/gf_download_one only ever call
    .add(), so this drops in wherever a Progress does. speed() gives the
    entry's live bytes/s (sum over its concurrently downloaded files)."""

    def __init__(self, inner: "Progress"):
        self.inner = inner
        self.n = 0
        self._mt = time.monotonic()
        self._mn = 0
        self._last = 0.0

    def add(self, k: int, *, real: bool = True) -> None:
        self.inner.add(k, real=real)
        self.n += k

    def speed(self) -> float:
        now = time.monotonic()
        dt = now - self._mt
        if dt < 0.4:
            return self._last
        self._last = (self.n - self._mn) / max(dt, 0.001)
        self._mt, self._mn = now, self.n
        return self._last


class RateLimiter:
    """Shared cap. 0 means unlimited."""

    def __init__(self) -> None:
        self.limit = 0.0
        self.lock = threading.Lock()
        self.allowance = 0.0
        self.last = time.monotonic()

    def set_mbps(self, mbps: float) -> None:
        with self.lock:
            self.limit = max(0.0, mbps) * 1024 * 1024
            self.allowance = self.limit
            self.last = time.monotonic()

    def take(self, n: int) -> None:
        if n <= 0:
            return
        with self.lock:
            limit = self.limit
            if limit <= 0:
                return
            now = time.monotonic()
            self.allowance = min(limit, self.allowance + (now - self.last) * limit)
            self.last = now
            if self.allowance >= n:
                self.allowance -= n
                return
            wait = (n - self.allowance) / limit
            self.allowance = 0
        if wait > 0:
            time.sleep(wait)


class Cancelled(Exception):
    pass


def _fmt_eta(seconds: float) -> str:
    if seconds <= 0 or seconds > 86400 * 14:
        return "--"
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m}m"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"


def _fmt(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f}{unit}" if unit != "B" else f"{int(n)}B"
        n /= 1024
    return f"{n:.1f}TB"


def _http_get(url: str, start: int, end: int) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": UA, "Range": f"bytes={start}-{end}"},
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def _download_segment(
    xh: str,
    handle: str,
    url_box: list[str],
    url_lock: threading.Lock,
    fh,
    fh_lock: threading.Lock,
    aes_key: bytes,
    nonce: bytes,
    start: int,
    end: int,
    progress: Progress,
    chunk: int,
    cancel: threading.Event | None = None,
    limiter: RateLimiter | None = None,
    url_fn=None,
) -> None:
    """Download [start, end] inclusive, decrypt, write. Refreshes the CDN URL on 403."""
    if url_fn is None:
        url_fn = lambda: download_url(xh, handle)
    pos = start
    while pos <= end:
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        take = min(chunk, end - pos + 1)
        data = None
        for attempt in range(6):
            with url_lock:
                url = url_box[0]
            try:
                data = _http_get(url, pos, pos + take - 1)
                if len(data) != take:
                    raise OSError(f"short read {len(data)} != {take}")
                break
            except urllib.error.HTTPError as exc:
                if exc.code in (403, 509, 429):
                    time.sleep(min(30, 2 ** attempt))
                    with url_lock:
                        url_box[0] = url_fn()
                    continue
                time.sleep(min(20, 1.5 ** attempt))
            except Exception:
                time.sleep(min(20, 1.5 ** attempt))
                if attempt == 2:
                    with url_lock:
                        url_box[0] = url_fn()
        else:
            raise RuntimeError(f"segment failed at {pos}")
        plain = decrypt_range(aes_key, nonce, pos, data)
        with fh_lock:
            fh.seek(pos)
            fh.write(plain)
        progress.add(len(plain))
        if limiter is not None:
            limiter.take(len(plain))
        pos += take


def download_one(
    xh: str,
    item: dict,
    dest: Path,
    conns: int,
    chunk: int,
    progress: Progress,
    cancel: threading.Event | None = None,
    limiter: RateLimiter | None = None,
) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    size = item["size"]
    if dest.exists() and dest.stat().st_size == size:
        progress.add(size, real=False)
        return "skip"

    part = dest.with_name(dest.name + ".part")
    state_path = dest.with_name(dest.name + ".part.json")
    key = item["key"]
    aes_key = attr_key(key)
    nonce = a32_to_bytes(key[4:6])

    # Segment boundaries stay 16-byte aligned so CTR counters line up.
    conns = max(1, min(conns, max(1, size // (8 * 1024 * 1024)) or 1))
    seg = max(16, ((size // conns + 15) // 16) * 16)
    spans = []
    off = 0
    while off < size:
        spans.append([off, min(size, off + seg) - 1])
        off += seg

    done_upto = [s[0] for s in spans]
    if state_path.exists() and part.exists():
        try:
            saved = json.loads(state_path.read_text())
            if saved.get("size") == size and len(saved.get("pos", [])) == len(spans):
                done_upto = saved["pos"]
        except (OSError, json.JSONDecodeError):
            pass

    already = sum(max(0, p - s[0]) for p, s in zip(done_upto, spans))
    progress.add(already, real=False)

    with open(part, "r+b" if part.exists() else "w+b") as fh:
        fh.truncate(size)
        url_box = [mega_download_url(item["h"]) if item.get("mega") else download_url(xh, item["h"])]
        refresh = (lambda: mega_download_url(item["h"])) if item.get("mega") else (lambda: download_url(xh, item["h"]))
        url_lock = threading.Lock()
        fh_lock = threading.Lock()
        state_lock = threading.Lock()

        def run(i: int) -> None:
            start, end = spans[i]
            pos = done_upto[i]
            if pos > end:
                return
            # download in sub-chunks so a crash loses at most one chunk
            while pos <= end:
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                sub_end = min(end, pos + chunk - 1)
                _download_segment(
                    xh, item["h"], url_box, url_lock, fh, fh_lock,
                    aes_key, nonce, pos, sub_end, progress, chunk, cancel, limiter, refresh,
                )
                pos = sub_end + 1
                done_upto[i] = pos
                with state_lock:
                    state_path.write_text(json.dumps({
                        "size": size, "pos": done_upto,
                        "xh": xh, "handle": item["h"], "name": item["name"],
                        "rel": str(item.get("rel", item["name"])),
                        "mega": bool(item.get("mega")), "key": key,
                    }))

        workers = min(conns, len(spans))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(run, range(len(spans))))
        fh.flush()
        os.fsync(fh.fileno())

    os.replace(part, dest)
    state_path.unlink(missing_ok=True)
    return "ok"


def choose_export_folder() -> Path:
    """Ask where the export folder should be. Remembers the last pick."""
    remember = (APP_DIR / ".last_export_folder.txt")
    initial = str(Path.home())
    if remember.exists():
        saved = remember.read_text(encoding="utf-8").strip()
        if saved and Path(saved).is_dir():
            initial = saved
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError:
        typed = input(f"Export folder [{initial}]: ").strip()
        chosen = typed or initial
    else:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        root.update()
        chosen = filedialog.askdirectory(
            title="Choose export folder — files will be saved here",
            initialdir=initial,
            mustexist=False,
            parent=root,
        )
        root.destroy()
        if not chosen:
            raise SystemExit("No export folder chosen.")
    path = Path(chosen)
    path.mkdir(parents=True, exist_ok=True)
    remember.write_text(str(path), encoding="utf-8")
    return path


def main() -> None:
    p = argparse.ArgumentParser(description="Download a transfer.it share, decrypted, in parallel.")
    p.add_argument("url", nargs="?", default=DEFAULT_URL, help="transfer.it URL or 12-char handle")
    p.add_argument("-o", "--out", default="", help="export folder. If omitted, a folder picker opens.")
    p.add_argument("--files", type=int, default=3, help="files downloading at once (default 3)")
    p.add_argument("--conns", type=int, default=6, help="connections per file (default 6)")
    p.add_argument("--chunk", type=int, default=8 * 1024 * 1024, help="read size in bytes (default 8 MiB)")
    p.add_argument("--only", default="", help="only paths containing this text (case-insensitive)")
    p.add_argument("--list", action="store_true", help="print the file list and exit")
    args = p.parse_args()

    xh = parse_xh(args.url)
    print(f"listing {xh} ...", flush=True)
    nodes = list_nodes(xh)
    files = build_files(nodes)
    if args.only:
        needle = args.only.lower()
        files = [f for f in files if needle in str(f["rel"]).lower()]
    total = sum(f["size"] for f in files)
    print(f"{len(files)} files, {_fmt(total)}", flush=True)
    if args.list:
        for f in files:
            print(f"{f['size']:>14}  {f['rel']}")
        return
    if not files:
        return

    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
    else:
        print("Choose the export folder...", flush=True)
        out = choose_export_folder()
    print(f"Export folder: {out}", flush=True)
    progress = Progress(total)
    stop = threading.Event()

    def ticker() -> None:
        while not stop.wait(2):
            print("\r" + progress.line(), end="", flush=True)

    threading.Thread(target=ticker, daemon=True).start()
    failed: list[str] = []
    lock = threading.Lock()

    def job(item: dict) -> None:
        dest = out / item["rel"]
        try:
            status = download_one(xh, item, dest, args.conns, args.chunk, progress)
            print(f"\n[{status}] {item['rel']}", flush=True)
        except Exception as exc:  # noqa: BLE001
            with lock:
                failed.append(f"{item['rel']}: {exc}")
            print(f"\n[fail] {item['rel']}: {exc}", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, args.files)) as pool:
        futs = [pool.submit(job, item) for item in files]
        for fut in as_completed(futs):
            fut.result()

    stop.set()
    print("\n" + progress.line("done"))
    if failed:
        print(f"{len(failed)} failed (re-run the same command to resume):")
        for line in failed:
            print("  ", line)
        sys.exit(1)


def show_of(rel: Path) -> str:
    """Top folder under send/ is the show. Abbott seasons stay separate."""
    parts = rel.parts
    if parts and parts[0].lower() == "send":
        parts = parts[1:]
    return parts[0] if parts else "files"


def rel_inside_show(rel: Path) -> Path:
    """Path under the chosen folder. The show name is the folder they picked, so it is not repeated."""
    parts = rel.parts
    if parts and parts[0].lower() == "send":
        parts = parts[1:]
    if len(parts) > 1:
        parts = parts[1:]
    return Path(*parts) if parts else Path(rel.name)


def windows_drives() -> list[str]:
    import string
    if os.name != "nt":
        home = str(Path.home())
        return [home, str(Path.home() / "Downloads")]
    found = [f"{letter}:\\" for letter in string.ascii_uppercase if Path(f"{letter}:\\").exists()]
    return found or ["C:\\"]


def open_path(folder: str) -> None:
    if os.name == "nt":
        os.startfile(folder)  # type: ignore[attr-defined]
        return
    import subprocess
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    subprocess.Popen([opener, folder])


def launch_gui(parent=None) -> None:
    global APP_ROOT
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    remember = (APP_DIR / ".last_export_folder.txt")
    initial = ""
    if remember.exists():
        initial = remember.read_text(encoding="utf-8").strip()
        if len(initial) <= 3 and initial[1:2] == ":":
            initial = ""
            remember.write_text("", encoding="utf-8")

    owns_root = parent is None
    if owns_root:
        root = tk.Tk()
        APP_ROOT = root
        root.title("Download")
        set_app_icon(root)  # works frozen (embedded/generated ICO) and as a script
        root.geometry("980x680")
        root.minsize(780, 560)
        root.configure(bg=T("bg"))
    else:
        root = parent.winfo_toplevel()

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style_theme(style)


    out_var = tk.StringVar(value=initial)
    only_var = tk.StringVar()
    _cfg = load_settings()
    files_var = tk.IntVar(value=int(_cfg.get("ti_files", 1)))
    conns_var = tk.IntVar(value=int(_cfg.get("ti_conns", 2)))
    status_var = tk.StringVar(value="List files, then pick a folder for each show.")
    speed_var = tk.StringVar(value="Speed: idle")
    assignments_path = (APP_DIR / ".show_drives.json")
    saved_drives = {}
    if assignments_path.exists():
        try:
            saved_drives = json.loads(assignments_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            saved_drives = {}

    frm = ttk.Frame(parent if parent is not None else root, padding=(10, 8, 10, 8))
    frm.pack(fill="both", expand=True)
    frm.columnconfigure(1, weight=1)

    ttk.Label(frm, text="Links (one per line)").grid(row=0, column=0, sticky="nw", pady=2)
    links_wrap = ttk.Frame(frm)
    links_wrap.grid(row=0, column=1, columnspan=2, sticky="nsew", pady=4)
    links_wrap.columnconfigure(0, weight=1)
    make_block_resizable(links_wrap)
    url_box = tk.Text(
        links_wrap, height=2, bg=T("entry"), fg=T("fg"), insertbackground=T("fg"),
        font=("Consolas", 10), relief="flat", wrap="none",
        highlightthickness=1, highlightbackground=T("hilite"),
    )
    url_box.grid(row=0, column=0, sticky="nsew")
    url_box.insert("1.0", "# Paste transfer.it links, one per line")
    url_sb = ttk.Scrollbar(links_wrap, orient="vertical", command=url_box.yview)
    url_box.configure(yscrollcommand=url_sb.set)
    url_sb.grid(row=0, column=1, sticky="ns")

    def get_urls() -> list[str]:
        out: list[str] = []
        for line in url_box.get("1.0", "end").splitlines():
            u = line.strip()
            if u and not u.startswith("#") and u not in out:
                out.append(u)
        return out

    ttk.Label(frm, text="Paths").grid(row=1, column=0, sticky="nw", pady=4)
    path_frame = ttk.Frame(frm)
    path_frame.grid(row=1, column=1, sticky="nsew", pady=4)
    path_frame.columnconfigure(0, weight=1)
    make_block_resizable(path_frame)
    path_list = tk.Listbox(
        path_frame, height=2, bg=T("entry"), fg=T("fg"),
        selectbackground=T("accent"), selectforeground="white",
        font=("Consolas", 9), relief="flat", highlightthickness=1,
        highlightbackground=T("hilite"), activestyle="none",
    )
    path_scroll = ttk.Scrollbar(path_frame, orient="vertical", command=path_list.yview)
    path_list.configure(yscrollcommand=path_scroll.set)
    path_list.grid(row=0, column=0, sticky="nsew")
    path_scroll.grid(row=0, column=1, sticky="ns")
    paths_file = (APP_DIR / ".download_paths.json")
    paths: list[str] = []
    if paths_file.exists():
        try:
            paths.extend(json.loads(paths_file.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            paths.clear()
    if initial and initial not in paths and not (len(initial) <= 3 and initial[1:2] == ":"):
        paths.insert(0, initial)

    def save_paths() -> None:
        try:
            paths_file.write_text(json.dumps(paths, indent=2), encoding="utf-8")
        except OSError:
            pass
        path_list.delete(0, "end")
        for p in paths:
            path_list.insert("end", p)
        if paths:
            out_var.set(paths[0])
            remember.write_text(paths[0], encoding="utf-8")

    def browse_paths() -> None:
        """Add one folder per click, like the other tabs. Click again for another."""
        start_dir = out_var.get().strip() or str(Path.home())
        chosen = filedialog.askdirectory(
            title="Add a folder",
            initialdir=start_dir if Path(start_dir).is_dir() else str(Path.home()),
            parent=root,
        )
        if chosen and chosen not in paths:
            paths.append(chosen)
        save_paths()

    def remove_path() -> None:
        for i in reversed(path_list.curselection()):
            del paths[i]
        save_paths()

    path_btns = ttk.Frame(frm)
    path_btns.grid(row=1, column=2, sticky="ne", padx=(8, 0), pady=4)
    ttk.Button(path_btns, text="Add folders", command=browse_paths).pack(fill="x", pady=2)
    ttk.Button(path_btns, text="Remove", command=remove_path).pack(fill="x", pady=2)
    save_paths()

    ttk.Label(frm, text="Only (optional)").grid(row=2, column=0, sticky="w", pady=4)
    ttk.Entry(frm, textvariable=only_var).grid(row=2, column=1, sticky="ew", pady=4)
    ttk.Label(frm, text="Password").grid(row=2, column=2, sticky="e", padx=(8, 0))
    password_var = tk.StringVar()
    ttk.Entry(frm, textvariable=password_var, show="*", width=16).grid(row=3, column=2, sticky="e", padx=(8, 0))

    opt = ttk.Frame(frm)
    opt.grid(row=3, column=0, columnspan=3, sticky="w", pady=4)
    ttk.Label(opt, text="Files at once").pack(side="left")
    ttk.Spinbox(opt, from_=1, to=8, textvariable=files_var, width=4).pack(side="left", padx=(6, 16))
    ttk.Label(opt, text="Connections / file").pack(side="left")
    ttk.Spinbox(opt, from_=1, to=16, textvariable=conns_var, width=4).pack(side="left", padx=(6, 16))
    ttk.Label(opt, text="Speed limit MB/s").pack(side="left")
    limit_var = tk.DoubleVar(value=float(_cfg.get("ti_limit", 0)))
    ttk.Spinbox(opt, from_=0, to=200, increment=1, textvariable=limit_var, width=5).pack(side="left", padx=(6, 0))
    ttk.Label(opt, text="0 = no limit").pack(side="left", padx=(6, 0))

    hints = ttk.Frame(frm)
    hints.grid(row=4, column=0, columnspan=3, sticky="w", pady=(0, 4))
    hint_fg = T("disabled")
    ttk.Label(hints, text="Files at once:", foreground=hint_fg, font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w")
    ttk.Label(hints, text="how many files download at the same time. 1-2 is calm, 4 is a good speed-up, 8 is the max.",
              foreground=hint_fg, font=("Segoe UI", 9)).grid(row=0, column=1, columnspan=2, sticky="w")
    ttk.Label(hints, text="Connections / file:", foreground=hint_fg, font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w")
    ttk.Label(hints, text="parallel parts each file is split into. 2-6 suits most connections; small files use fewer automatically. If you see HTTP 509 (rate limit), lower it.",
              foreground=hint_fg, font=("Segoe UI", 9)).grid(row=1, column=1, columnspan=2, sticky="w")
    ttk.Label(hints, text="Speed limit:", foreground=hint_fg, font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w")
    ttk.Label(hints, text="caps the whole tab in MB/s. 0 = unlimited; set it if downloads choke other apps.",
              foreground=hint_fg, font=("Segoe UI", 9)).grid(row=2, column=1, columnspan=2, sticky="w")

    buttons = ttk.Frame(frm)
    buttons.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(6, 2))

    shows_wrap = ttk.LabelFrame(frm, text="Show  ->  folder")
    shows_wrap.grid(row=6, column=0, columnspan=3, sticky="nsew", pady=2)
    frm.rowconfigure(6, weight=1)
    make_block_resizable(shows_wrap, manager="pack")  # its canvas+scrollbar are packed
    canvas = tk.Canvas(shows_wrap, bg=T("bg"), highlightthickness=0, height=80)
    scroll = ttk.Scrollbar(shows_wrap, orient="vertical", command=canvas.yview)
    show_box = ttk.Frame(canvas)
    show_box.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.create_window((0, 0), window=show_box, anchor="nw")
    canvas.configure(yscrollcommand=scroll.set)
    canvas.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-e.delta / 120), "units"))
    canvas.bind_all("<Button-4>", lambda e: canvas.yview_scroll(-1, "units"))
    canvas.bind_all("<Button-5>", lambda e: canvas.yview_scroll(1, "units"))

    queue_wrap = ttk.LabelFrame(frm, text="Download queue  (links run in order)")
    queue_wrap.grid(row=7, column=0, columnspan=3, sticky="nsew", pady=2)
    queue_wrap.columnconfigure(0, weight=1)
    q_list = tk.Listbox(
        queue_wrap, height=2, bg=T("entry"), fg=T("fg"),
        selectbackground=T("accent"), selectforeground="white",
        font=("Consolas", 9), relief="flat", highlightthickness=1,
        highlightbackground=T("hilite"), activestyle="none",
    )
    q_list.grid(row=0, column=0, sticky="nsew")
    q_btns = ttk.Frame(queue_wrap)
    q_btns.grid(row=0, column=1, sticky="ns", padx=(6, 0))
    make_block_resizable(queue_wrap)

    log_host = ttk.Frame(frm)
    log = tk.Text(log_host, height=4, bg=T("log"), fg=T("log_fg"), insertbackground=T("fg"),
                  font=("Consolas", 9), relief="flat", wrap="none")
    log_host.grid(row=8, column=0, columnspan=3, sticky="nsew", pady=4)
    log_host.rowconfigure(0, weight=1)
    log_host.columnconfigure(0, weight=1)
    log.grid(row=0, column=0, sticky="nsew")
    frm.rowconfigure(8, weight=1)
    make_block_resizable(log_host)

    bar = ttk.Progressbar(frm, mode="determinate", maximum=100)
    _vista_bar(bar)
    bar.grid(row=9, column=0, columnspan=3, sticky="ew", pady=(4, 2))
    ttk.Label(frm, textvariable=speed_var, font=("Segoe UI", 12)).grid(row=10, column=0, columnspan=3, sticky="w")
    ttk.Label(frm, textvariable=status_var).grid(row=11, column=0, columnspan=3, sticky="w")
    if owns_root:
        add_theme_toggle(frm).grid(row=12, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(frm, text="_Suq", foreground=T("disabled"), font=("Segoe UI", 9)).grid(
            row=12, column=2, sticky="e", pady=(8, 0)
        )

    rows: list[dict] = []
    state = {"cancel": None, "thread": None, "all_files": [], "picked_all": None, "queue": [], "pause": None}
    uiq: queue.Queue = queue.Queue()

    def pump() -> None:
        try:
            while True:
                kind, payload = uiq.get_nowait()
                if kind == "write":
                    write(payload)
                elif kind == "status":
                    status_var.set(payload)
                elif kind == "queue":
                    refresh_queue()
                elif kind == "queue_add":
                    queue_add(*payload)
                elif kind == "show":
                    files, total = payload
                    state["all_files"] = files
                    state["picked_all"] = None
                    set_tab_status("Transfer.it", "idle")
                    try:
                        pick_all_btn.configure(text="Pick files (all)")
                    except Exception:
                        pass
                    log.delete("1.0", "end")
                    write(f"{len(files)} files, {_fmt(total)}")
                    fill_shows(files)
                    for r in rows:
                        write(f"{r['folder'].get()}  <-  {r['name']}")
                    status_var.set("Browse a folder for each show, then Start.")
                    set_busy(False)
                elif kind == "finish":
                    done_line, failed_n, stopped = payload
                    bar["value"] = 0 if stopped else 100
                    status_var.set(done_line)
                    set_tab_status("Transfer.it", "idle" if stopped else ("fail" if failed_n else "ok"))
                    if failed_n:
                        write(f"{failed_n} failed. Start again to resume.")
                    elif not stopped:
                        write("Done.")
                    set_busy(False)
                elif kind == "error":
                    write(f"error: {payload}")
                    set_tab_status("Transfer.it", "fail")
                    set_busy(False)
                    messagebox.showerror("Failed", str(payload))
        except queue.Empty:
            pass
        root.after(200, pump)

    root.after(200, pump)

    Q_ICON = {"pending": "⏳", "downloading": "⏳", "done": "✅", "failed": "❌", "skipped": "⏭"}

    def _qtext(q: dict) -> str:
        mark = "✓" if q["include"] else "✗"
        icon = Q_ICON.get(q["status"], "")
        line = f"{mark} {icon} {q['xh']}   {q['nfiles']} files  {_fmt(q['size'])}   {q['status']}"
        tap = q.get("tap")
        if tap is not None and q["status"] == "downloading":
            sp = tap.speed()
            if sp > 1:
                line += f"  ·  {_fmt(sp)}/s"
        return line

    def refresh_queue() -> None:
        q_list.delete(0, "end")
        for q in state["queue"]:
            q_list.insert("end", _qtext(q))

    def queue_add(url: str, xh: str, files: list[dict]) -> None:
        for q in state["queue"]:
            if q["xh"] == xh:
                q.update(url=url, files=files, nfiles=len(files),
                         size=sum(f["size"] for f in files), status="pending")
                refresh_queue()
                return
        state["queue"].append({
            "url": url, "xh": xh, "files": files, "nfiles": len(files),
            "size": sum(f["size"] for f in files), "include": True,
            "status": "pending", "skip": threading.Event(),
        })
        refresh_queue()

    def q_sel() -> int | None:
        sel = q_list.curselection()
        return sel[0] if sel else None

    def q_include() -> None:
        i = q_sel()
        if i is not None:
            state["queue"][i]["include"] = not state["queue"][i]["include"]
            refresh_queue()
            q_list.selection_set(i)  # listbox redraw clears the selection

    def q_skip() -> None:
        i = q_sel()
        if i is not None:
            q = state["queue"][i]
            if q["status"] == "pending":
                q["skip"].set()
                q["status"] = "skipped"
            elif q["status"] == "skipped":
                q["skip"].clear()
                q["status"] = "pending"
            refresh_queue()
            q_list.selection_set(i)

    def q_up() -> None:
        i = q_sel()
        if i:
            state["queue"][i - 1], state["queue"][i] = state["queue"][i], state["queue"][i - 1]
            refresh_queue()
            q_list.selection_set(i - 1)

    def q_down() -> None:
        i = q_sel()
        if i is not None and i < len(state["queue"]) - 1:
            state["queue"][i + 1], state["queue"][i] = state["queue"][i], state["queue"][i + 1]
            refresh_queue()
            q_list.selection_set(i + 1)

    def q_remove() -> None:
        i = q_sel()
        if i is not None:
            del state["queue"][i]
            refresh_queue()
            if state["queue"]:
                q_list.selection_set(min(i, len(state["queue"]) - 1))

    ttk.Button(q_btns, text="Include", command=q_include, width=9).pack(pady=1)
    ttk.Button(q_btns, text="Skip", command=q_skip, width=9).pack(pady=1)
    ttk.Button(q_btns, text="Up", command=q_up, width=9).pack(pady=1)
    ttk.Button(q_btns, text="Down", command=q_down, width=9).pack(pady=1)
    ttk.Button(q_btns, text="Remove", command=q_remove, width=9).pack(pady=1)

    def save_drives() -> None:
        data = {r["name"]: r["folder"].get().strip() for r in rows if r["folder"].get().strip()}
        assignments_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def fill_shows(files: list[dict]) -> None:
        for child in show_box.winfo_children():
            child.destroy()
        rows.clear()
        fallback = out_var.get().strip() or ""
        grouped: dict[str, list[dict]] = {}
        for f in files:
            grouped.setdefault(show_of(f["rel"]), []).append(f)
        for i, name in enumerate(sorted(grouped, key=str.lower)):
            items = grouped[name]
            on = tk.BooleanVar(value=True)
            folder = tk.StringVar(value=saved_drives.get(name) or fallback)
            if folder.get() and len(folder.get()) <= 3 and folder.get()[1:2] == ":":
                folder.set("")
            ttk.Checkbutton(show_box, variable=on).grid(row=i, column=0, padx=4, pady=2)
            ttk.Label(
                show_box,
                text=f"{name}   ({len(items)} files, {_fmt(sum(x['size'] for x in items))})",
                width=42,
            ).grid(row=i, column=1, sticky="w")
            folder_box = ttk.Combobox(show_box, textvariable=folder, values=paths or [fallback], width=36)
            folder_box.grid(row=i, column=2, padx=6, sticky="ew")

            def browse_show(var=folder, show_name=name) -> None:
                start = var.get().strip() or fallback
                chosen = filedialog.askdirectory(
                    title=f"Folder for {show_name}",
                    initialdir=start if Path(start).is_dir() else str(Path(start).anchor or start),
                    parent=root,
                )
                if chosen:
                    var.set(chosen)
                    save_drives()

            ttk.Button(show_box, text="Browse", command=browse_show).grid(row=i, column=3, padx=4)
            picked: set[str] | None = None
            row = {"name": name, "on": on, "folder": folder, "files": items, "picked": picked}
            rows.append(row)

            def pick_files(this=row) -> None:
                win = tk.Toplevel(root)
                win.title(f"Pick files — {this['name']}")
                win.geometry("760x520")
                win.configure(bg=T("bg"))
                box = ttk.Frame(win, padding=10)
                box.pack(fill="both", expand=True)
                ttk.Label(box, text="Untick anything you do not want. Tick a folder to take all of it.").pack(anchor="w")
                cv = tk.Canvas(box, bg=T("bg"), highlightthickness=0)
                sb = ttk.Scrollbar(box, orient="vertical", command=cv.yview)
                inner = ttk.Frame(cv)
                inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
                cv.create_window((0, 0), window=inner, anchor="nw")
                cv.configure(yscrollcommand=sb.set)
                cv.pack(side="left", fill="both", expand=True, pady=8)
                sb.pack(side="right", fill="y", pady=8)
                groups: dict[str, list[dict]] = {}
                for item in this["files"]:
                    parent = str(item["rel"].parent)
                    groups.setdefault(parent, []).append(item)
                chosen = set(this["picked"]) if this["picked"] is not None else {str(f["rel"]) for f in this["files"]}
                vars_by_rel: dict[str, tk.BooleanVar] = {}
                row_i = 0
                for folder_name in sorted(groups, key=str.lower):
                    kids = groups[folder_name]
                    folder_on = tk.BooleanVar(value=all(str(f["rel"]) in chosen for f in kids))

                    def toggle_folder(var=folder_on, members=kids) -> None:
                        for f in members:
                            vars_by_rel[str(f["rel"])].set(var.get())

                    ttk.Checkbutton(inner, variable=folder_on, command=toggle_folder).grid(row=row_i, column=0, sticky="w")
                    ttk.Label(inner, text=f"{folder_name}   ({len(kids)} files)").grid(row=row_i, column=1, sticky="w")
                    row_i += 1
                    for f in kids:
                        var = tk.BooleanVar(value=str(f["rel"]) in chosen)
                        vars_by_rel[str(f["rel"])] = var
                        ttk.Checkbutton(inner, variable=var).grid(row=row_i, column=0, padx=(18, 0))
                        ttk.Label(inner, text=f"{f['name']}   {_fmt(f['size'])}").grid(row=row_i, column=1, sticky="w")
                        row_i += 1

                def save_pick() -> None:
                    selected = {rel for rel, var in vars_by_rel.items() if var.get()}
                    this["picked"] = None if len(selected) == len(this["files"]) else selected
                    label = "all files" if this["picked"] is None else f"{len(selected)} files"
                    this["pick_btn"].configure(text=f"Files ({label})")
                    win.destroy()

                ttk.Button(box, text="Use these", command=save_pick).pack(anchor="w")

            pick_btn = ttk.Button(show_box, text="Files (all)", command=pick_files)
            pick_btn.grid(row=i, column=4, padx=4)
            row["pick_btn"] = pick_btn
        show_box.columnconfigure(2, weight=1)
        save_drives()

    def write(line: str) -> None:
        log.insert("end", line + "\n")
        log.see("end")

    def set_busy(busy: bool) -> None:
        start_btn.configure(state="disabled" if busy else "normal")
        list_btn.configure(state="disabled" if busy else "normal")
        pick_all_btn.configure(state="disabled" if busy else "normal")
        stop_btn.configure(state="normal" if busy else "disabled")
        pause_btn.configure(state="normal" if busy else "disabled")
        if not busy:
            pause_btn.configure(text="Pause")

    def goto_gofile_tab() -> None:
        """When embedded in the app, switch the main notebook to the Gofile tab."""
        def find(widget):
            for child in widget.winfo_children():
                if isinstance(child, ttk.Notebook):
                    for i, tab in enumerate(child.tabs()):
                        if str(child.tab(tab, "text")) == "Gofile":
                            child.select(i)
                            return True
                if find(child):
                    return True
            return False
        try:
            find(root)
        except tk.TclError:
            pass

    def open_folder() -> None:
        folder = out_var.get().strip()
        if folder and Path(folder).is_dir():
            open_path(folder)

    def pick_all_files() -> None:
        """Pick individual files from the whole share, across every show."""
        files = state.get("all_files") or []
        if not files:
            messagebox.showinfo("Files", "List files first.")
            return
        win = tk.Toplevel(root)
        win.title("Pick files - all shows")
        win.geometry("760x520")
        win.configure(bg=T("bg"))
        box = ttk.Frame(win, padding=10)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text="Untick anything you do not want. Tick a folder to take all of it.").pack(anchor="w")
        cv = tk.Canvas(box, bg=T("bg"), highlightthickness=0)
        sb = ttk.Scrollbar(box, orient="vertical", command=cv.yview)
        inner = ttk.Frame(cv)
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.create_window((0, 0), window=inner, anchor="nw")
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True, pady=8)
        sb.pack(side="right", fill="y", pady=8)
        groups: dict[str, list[dict]] = {}
        for item in files:
            groups.setdefault(str(item["rel"].parent), []).append(item)
        chosen = state.get("picked_all")
        if chosen is None:
            chosen = {str(f["rel"]) for f in files}
        vars_by_rel: dict[str, tk.BooleanVar] = {}
        row_i = 0
        for folder_name in sorted(groups, key=str.lower):
            kids = groups[folder_name]
            folder_on = tk.BooleanVar(value=all(str(f["rel"]) in chosen for f in kids))

            def toggle_folder(var=folder_on, members=kids) -> None:
                for f in members:
                    vars_by_rel[str(f["rel"])].set(var.get())

            ttk.Checkbutton(inner, variable=folder_on, command=toggle_folder).grid(row=row_i, column=0, sticky="w")
            ttk.Label(inner, text=f"{folder_name}   ({len(kids)} files)").grid(row=row_i, column=1, sticky="w")
            row_i += 1
            for f in kids:
                var = tk.BooleanVar(value=str(f["rel"]) in chosen)
                vars_by_rel[str(f["rel"])] = var
                ttk.Checkbutton(inner, variable=var).grid(row=row_i, column=0, padx=(18, 0))
                ttk.Label(inner, text=f"{f['name']}   {_fmt(f['size'])}").grid(row=row_i, column=1, sticky="w")
                row_i += 1

        def all_on() -> None:
            for var in vars_by_rel.values():
                var.set(True)

        def all_off() -> None:
            for var in vars_by_rel.values():
                var.set(False)

        def save_pick() -> None:
            selected = {rel for rel, var in vars_by_rel.items() if var.get()}
            state["picked_all"] = None if len(selected) == len(files) else selected
            label = "all files" if state["picked_all"] is None else f"{len(selected)} files"
            pick_all_btn.configure(text=f"Pick files ({label})")
            win.destroy()

        btns = ttk.Frame(box)
        btns.pack(anchor="w", pady=(8, 0))
        ttk.Button(btns, text="All", command=all_on).pack(side="left")
        ttk.Button(btns, text="None", command=all_off).pack(side="left", padx=6)
        ttk.Button(btns, text="Use these", command=save_pick).pack(side="left", padx=6)

    def run_list() -> None:
        urls = get_urls()
        if not urls:
            messagebox.showinfo("Links", "Paste at least one transfer.it link, one per line.")
            return
        if any("gofile.io" in u for u in urls):
            messagebox.showinfo("Gofile", "Gofile links are handled in the Gofile tab.")
            goto_gofile_tab()
            return
        only = only_var.get().strip().lower()
        password = password_var.get()
        set_busy(True)
        set_tab_status("Transfer.it", "busy")
        status_var.set("Listing... the window stays usable.")
        write("Listing...")

        def work() -> None:
            try:
                all_files: list[dict] = []
                bad: list[str] = []
                for i, u in enumerate(urls, 1):
                    uiq.put(("status", f"Listing {i}/{len(urls)}..."))
                    try:
                        hx = parse_xh(u)
                        nodes = list_nodes(hx)
                        created = link_created_ts(nodes)
                        files = build_files(nodes)
                        for f in files:
                            f["src_xh"] = hx  # remember which share this file came from
                        all_files.extend(files)
                        add_link(u, "download", "transfer.it", created=created, expiry_days=90, note="from share" if created else "first seen", size=sum(f["size"] for f in files))
                        uiq.put(("write", f"[ok] {hx}  ({len(files)} files, {_fmt(sum(f['size'] for f in files))})"))
                        uiq.put(("queue_add", (u, hx, files)))
                    except (Exception, SystemExit) as exc:  # noqa: BLE001
                        msg = str(exc)
                        if "-9" in msg:
                            msg = "Share not found (MEGA -9). Link should be https://transfer.it/t/HANDLE and the share must still exist."
                        if not msg:
                            msg = "empty or unexpected response from the share"
                        bad.append(f"{u}: {msg}")
                        uiq.put(("write", f"[fail] {u}: {msg}"))
                if only:
                    all_files = [f for f in all_files if only in str(f["rel"]).lower()]
                if not all_files:
                    raise RuntimeError("; ".join(bad) or "no files found")
                uiq.put(("show", (all_files, sum(f["size"] for f in all_files))))
                if bad:
                    uiq.put(("write", f"{len(bad)} link(s) failed, the rest are listed."))
            except Exception as exc:  # noqa: BLE001
                uiq.put(("error", str(exc)))

        mk_thread(work).start()

    def run_download() -> None:
        urls = get_urls()
        if not urls:
            messagebox.showinfo("Links", "Paste at least one transfer.it link, one per line.")
            return
        if any("gofile.io" in u for u in urls):
            messagebox.showinfo("Gofile", "Gofile links are handled in the Gofile tab.")
            goto_gofile_tab()
            return
        folder = out_var.get().strip()
        if not folder:
            messagebox.showinfo("Paths", "Add at least one folder first.")
            browse_paths()
            folder = out_var.get().strip()
            if not folder:
                return
        out = Path(folder)
        out.mkdir(parents=True, exist_ok=True)
        remember.write_text(str(out), encoding="utf-8")
        save_setting("ti_folder", str(out))
        save_drives()
        only = only_var.get().strip().lower()
        nfiles = max(1, int(files_var.get() or 3))
        nconns = max(1, int(conns_var.get() or 6))
        save_setting("ti_files", nfiles)
        save_setting("ti_conns", nconns)
        save_setting("ti_limit", float(limit_var.get() or 0))
        limiter = RateLimiter()
        limiter.set_mbps(float(limit_var.get() or 0))
        chosen = [r for r in rows if r["on"].get()] if rows else []
        picked_all = state.get("picked_all")
        plan = []
        if chosen:
            for r in chosen:
                folder = r["folder"].get().strip() or str(out)
                if len(folder) == 2 and folder[1] == ":":
                    folder += "\\"
                dest_root = Path(folder)
                for item in r["files"]:
                    if only and only not in str(item["rel"]).lower():
                        continue
                    if r.get("picked") is not None and str(item["rel"]) not in r["picked"]:
                        continue
                    if picked_all is not None and str(item["rel"]) not in picked_all:
                        continue
                    plan.append((item, dest_root / item["name"] if item["name"].lower().endswith(".zip") else dest_root / rel_inside_show(item["rel"])))
        # Build the queue from the pasted links. Anything not listed yet gets
        # listed when the queue starts, so fresh links work without List files.
        for u in urls:
            try:
                hx = parse_xh(u)
            except (ValueError, SystemExit):
                continue
            if not any(q["xh"] == hx for q in state["queue"]):
                state["queue"].append({
                    "url": u, "xh": hx, "files": None, "nfiles": 0, "size": 0,
                    "include": True, "status": "pending", "skip": threading.Event(),
                })
        entries = [q for q in state["queue"] if q["include"]]
        if not entries:
            messagebox.showinfo("Queue", "No links in the queue - include at least one, or list files first.")
            return
        # Retry failed links, keep done and user-skipped entries as they are.
        for q in entries:
            if q["status"] == "failed":
                q["status"] = "pending"
                q["skip"].clear()
        refresh_queue()
        cancel = threading.Event()
        pause = threading.Event()
        state["cancel"] = cancel
        state["pause"] = pause
        set_busy(True)
        set_tab_status("Transfer.it", "busy")
        job_start("Transfer.it", f"{len(entries)} file(s)")
        log.delete("1.0", "end")
        if plan:
            for r in chosen:
                write(f"{r['name']}  ->  {r['folder'].get().strip()}")
        else:
            write(f"Export folder: {out}")

        def work() -> None:
            failed: list[str] = []
            lock = threading.Lock()
            try:
                # Phase 1: list anything not listed yet.
                for q in entries:
                    if cancel.is_set():
                        break
                    if q["files"] is not None:
                        continue
                    uiq.put(("status", f"Listing {q['xh']}..."))
                    try:
                        nodes = list_nodes(q["xh"])
                        files = build_files(nodes)
                        for f in files:
                            f["src_xh"] = q["xh"]
                        created = link_created_ts(nodes)
                        q["files"] = files
                        q["nfiles"] = len(files)
                        q["size"] = sum(f["size"] for f in files)
                        add_link(q["url"], "download", "transfer.it", created=created, expiry_days=90, note="downloaded" if created else "first seen", size=q["size"], downloaded=True)
                        uiq.put(("write", f"[ok] {q['xh']}  ({len(files)} files, {_fmt(q['size'])})"))
                    except (Exception, SystemExit) as exc:  # noqa: BLE001
                        msg = str(exc) or "empty or unexpected response from the share"
                        q["status"] = "failed"
                        failed.append(f"{q['xh']}: {msg}")
                        uiq.put(("write", f"[fail] {q['url']}: {msg}"))
                    uiq.put(("queue", None))

                # Phase 2: total size across the whole queue -> one progress bar.
                total = 0
                for q in entries:
                    if q["status"] in ("failed", "skipped") or q["skip"].is_set():
                        continue
                    if plan:
                        total += sum(it["size"] for it, _d in plan if it.get("src_xh") == q["xh"])
                    else:
                        total += q["size"]
                progress = Progress(total)
                state["progress"] = progress
                uiq.put(("write", f"Queue: {len(entries)} link(s), {_fmt(total)}"))

                # Phase 3: download each link in queue order.
                for q in entries:
                    if cancel.is_set():
                        break
                    if q["status"] in ("failed", "skipped") or q["skip"].is_set():
                        continue
                    if plan:
                        jobs = [(it, d) for (it, d) in plan if it.get("src_xh") == q["xh"]]
                    else:
                        files = [f for f in (q["files"] or []) if not only or only in str(f["rel"]).lower()]
                        if picked_all is not None:
                            files = [f for f in files if str(f["rel"]) in picked_all]
                        jobs = [(f, out / (f["name"] if str(f["name"]).lower().endswith(".zip") else rel_inside_show(f["rel"]))) for f in files]
                    if not jobs:
                        q["status"] = "skipped"
                        uiq.put(("write", f"[skip] {q['xh']} - nothing selected for it"))
                        uiq.put(("queue", None))
                        continue
                    q["status"] = "downloading"
                    q["tap"] = _EntryTap(progress)
                    uiq.put(("queue", None))
                    uiq.put(("write", f"== {q['xh']}  ({len(jobs)} files) =="))
                    qskip = q["skip"]
                    entry_failed: list[str] = []
                    qtap = q["tap"]

                    def job(pair: tuple, qskip=qskip, entry_failed=entry_failed, qtap=qtap) -> None:
                        item, dest = pair
                        # Pause / skip wait here; in-flight chunks always finish.
                        while (pause.is_set() or qskip.is_set()) and not cancel.is_set():
                            time.sleep(0.2)
                        if cancel.is_set() or qskip.is_set():
                            return
                        try:
                            if item.get("link"):
                                status = gf_download_one(item, dest, nconns, qtap, cancel)
                            else:
                                status = download_one(item.get("src_xh") or q["xh"], item, dest, nconns, 1024 * 1024, qtap, cancel, limiter)
                            session_note(status == "ok", item.get("size", 0) if status == "ok" else 0)
                            uiq.put(("write", f"[{status}] {dest}"))
                        except Cancelled:
                            return
                        except Exception as exc:  # noqa: BLE001
                            session_note(False)
                            with lock:
                                failed.append(f"{dest}: {exc}")
                            entry_failed.append(str(exc))
                            crash = f"[fail] {item['name']}: {exc}\n"
                            (APP_DIR / "transferit_download_error.log").open("a", encoding="utf-8").write(crash)
                            uiq.put(("write", f"[fail] {item['name']}: {exc}"))

                    with ThreadPoolExecutor(max_workers=nfiles) as pool:
                        futs = [pool.submit(job, pair) for pair in jobs]
                        for fut in as_completed(futs):
                            if cancel.is_set():
                                break
                            fut.result()
                    if cancel.is_set():
                        break
                    if qskip.is_set():
                        q["status"] = "skipped"
                    elif entry_failed:
                        q["status"] = "failed"
                    else:
                        q["status"] = "done"
                    if q["status"] in ("done", "failed"):
                        add_link(q["url"], "download", "transfer.it", expiry_days=90, note="downloaded", size=q["size"], downloaded=True)
                    uiq.put(("queue", None))

                stopped = cancel.is_set()
                if not stopped and failed:
                    toast(f"Transfer.it done with {len(failed)} failure(s)", "fail")
                elif not stopped:
                    toast("Transfer.it download complete", "ok")
                uiq.put(("finish", (
                    "Stopped. Run again to resume." if stopped else progress.line("done"),
                    len(failed),
                    stopped,
                )))
            except Exception as exc:  # noqa: BLE001
                import traceback
                (APP_DIR / "transferit_download_error.log").write_text(
                    traceback.format_exc(), encoding="utf-8"
                )
                uiq.put(("error", str(exc)))

        state["thread"] = mk_thread(work)
        state["thread"].start()

        def tick() -> None:
            progress = state.get("progress")
            if progress is not None:
                pct, avg, current = progress.sample()
                bar["value"] = pct
                rate = current or avg
                left = max(0, progress.total - progress.done)
                eta = _fmt_eta(left / rate) if rate > 1 else "--"
                speed_var.set(f"Speed: {_fmt(current)}/s    average {_fmt(avg)}/s    ETA {eta}")
                status_var.set(progress.line())
                set_mini(status_var.get(), pct)
            # live per-share speed in the queue: rewrite only the downloading
            # rows and keep whatever the user has selected
            sel = q_list.curselection()
            for i, q in enumerate(state["queue"]):
                if q.get("tap") is not None and q["status"] == "downloading":
                    text = _qtext(q)
                    try:
                        if q_list.get(i) != text:
                            q_list.delete(i)
                            q_list.insert(i, text)
                    except Exception:
                        pass
            if sel:
                q_list.selection_set(sel)
            if state["thread"] is not None and state["thread"].is_alive():
                root.after(500, tick)

        root.after(500, tick)

    def stop() -> None:
        if state["cancel"] is not None:
            state["cancel"].set()
            status_var.set("Stopping after the current chunk...")
            write("Stopping...")

    def toggle_pause() -> None:
        p = state.get("pause")
        if p is None:
            return
        if p.is_set():
            p.clear()
            pause_btn.configure(text="Pause")
            status_var.set("Resuming...")
            write("Resuming...")
        else:
            p.set()
            pause_btn.configure(text="Resume")
            status_var.set("Paused - current chunks finish, then it waits.")
            write("Paused...")

    list_btn = ttk.Button(buttons, text="List files", command=run_list)
    list_btn.pack(side="left")
    pick_all_btn = ttk.Button(buttons, text="Pick files (all)", command=pick_all_files)
    pick_all_btn.pack(side="left", padx=8)
    start_btn = ttk.Button(buttons, text="Download", style="Accent.TButton", command=run_download)
    start_btn.pack(side="left", padx=8)
    pause_btn = ttk.Button(buttons, text="Pause", command=toggle_pause, state="disabled")
    pause_btn.pack(side="left", padx=8)
    stop_btn = ttk.Button(buttons, text="Stop", command=stop, state="disabled")
    stop_btn.pack(side="left")
    ttk.Button(buttons, text="Open folder", command=open_folder).pack(side="right")

    if owns_root:
        fit_window(root, 780, 560)
        root.mainloop()


SPEED_MAP = {"Light": 1, "~5 MB/s": 1, "~10 MB/s": 2, "~20 MB/s": 3, "~50 MB/s": 6, "Maximum": 6}


def build_upload(parent) -> None:
    import shutil
    import tempfile
    import traceback
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = parent.winfo_toplevel()
    BG = T("bg")
    ENTRY_BG = T("entry")
    ACCENT = T("accent")
    LOG_BG = T("log")

    paths: list[str] = []
    memory_path = (APP_DIR / ".last_upload.json")
    saved = {}
    if memory_path.exists():
        try:
            saved = json.loads(memory_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            saved = {}
    title_var = tk.StringVar(value=saved.get("title") or "")
    sender_var = tk.StringVar(value=saved.get("sender") or "")
    pass_var = tk.StringVar()
    expiry_var = tk.StringVar(value=saved.get("expiry") or "90d")
    speed_var = tk.StringVar(value=saved.get("speed") or "Light")
    status_var = tk.StringVar(value="Ready")
    state = {"url": None, "busy": False, "stop": False,
             "stopped_reported": False, "thread": None, "uiq": None}

    frm = ttk.Frame(parent, padding=14)
    frm.pack(fill="both", expand=True)
    frm.columnconfigure(1, weight=1)

    ttk.Label(frm, text="Files / folders").grid(row=0, column=0, sticky="nw", pady=(0, 4))
    list_frame = ttk.Frame(frm)
    list_frame.grid(row=0, column=1, sticky="nsew", pady=(0, 4), padx=(0, 8))
    list_frame.columnconfigure(0, weight=1)
    list_frame.rowconfigure(0, weight=1)
    make_block_resizable(list_frame)
    listbox = tk.Listbox(
        list_frame, height=4, bg=ENTRY_BG, fg=T("fg"),
        selectbackground=ACCENT, selectforeground="white",
        font=("Consolas", 10), relief="flat", highlightthickness=1,
        highlightbackground=T("hilite"), activestyle="none",
    )
    sb = ttk.Scrollbar(list_frame, orient="vertical", command=listbox.yview)
    listbox.configure(yscrollcommand=sb.set)
    listbox.grid(row=0, column=0, sticky="nsew")
    sb.grid(row=0, column=1, sticky="ns")

    def refresh() -> None:
        listbox.delete(0, "end")
        for p in paths:
            listbox.insert("end", Path(p).name or p)

    def add_files() -> None:
        files = filedialog.askopenfilenames(parent=root, title="Select files")
        for f in files or []:
            if f not in paths:
                paths.append(f)
        refresh()

    def add_folder() -> None:
        folder = filedialog.askdirectory(parent=root, title="Select folder")
        if folder and folder not in paths:
            paths.append(folder)
            refresh()

    def clear() -> None:
        paths.clear()
        refresh()

    def remove() -> None:
        for i in reversed(listbox.curselection()):
            del paths[i]
        refresh()

    btns = ttk.Frame(frm)
    btns.grid(row=0, column=2, sticky="ne")
    ttk.Button(btns, text="Files", command=add_files, width=10).pack(pady=2)
    ttk.Button(btns, text="Folders", command=add_folder, width=10).pack(pady=2)
    ttk.Button(btns, text="Remove", command=remove, width=10).pack(pady=2)
    ttk.Button(btns, text="Clear", command=clear, width=10).pack(pady=2)
    # keep the full button stack visible even when the window is squashed:
    # row 0 must never shrink below the stack it hosts (4 buttons ~132px).
    frm.rowconfigure(0, minsize=140)

    ttk.Label(frm, text="Title").grid(row=1, column=0, sticky="w", pady=6)
    title_entry = tk.Entry(
        frm, textvariable=title_var, bg=ENTRY_BG, fg=T("fg"), insertbackground=T("fg"),
        relief="flat", highlightthickness=1, highlightbackground=T("hilite"), font=("Segoe UI", 11),
    )
    title_entry.grid(row=1, column=1, columnspan=2, sticky="ew", pady=6, ipady=4)
    ttk.Label(frm, text="Sender email").grid(row=2, column=0, sticky="w", pady=6)
    tk.Entry(
        frm, textvariable=sender_var, bg=ENTRY_BG, fg=T("fg"), insertbackground=T("fg"),
        relief="flat", highlightthickness=1, highlightbackground=T("hilite"), font=("Segoe UI", 11),
    ).grid(row=2, column=1, columnspan=2, sticky="ew", pady=6, ipady=4)
    ttk.Label(frm, text="Description").grid(row=3, column=0, sticky="nw", pady=6)
    desc = tk.Text(
        frm, height=2, bg=ENTRY_BG, fg=T("fg"), insertbackground=T("fg"),
        font=("Segoe UI", 10), relief="flat", wrap="word",
        highlightthickness=1, highlightbackground=T("hilite"),
    )
    desc.grid(row=3, column=1, columnspan=2, sticky="ew", pady=6)
    if saved.get("description"):
        desc.insert("1.0", saved["description"])

    def save_memory(*_args) -> None:
        try:
            data = {
                "title": title_var.get(),
                "description": desc.get("1.0", "end").rstrip("\n"),
                "sender": sender_var.get(),
                "expiry": expiry_var.get(),
                "speed": speed_var.get(),
            }
        except Exception:
            return  # widgets already gone (window closing)
        try:
            memory_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except OSError:
            pass

    title_var.trace_add("write", save_memory)
    sender_var.trace_add("write", save_memory)
    desc.bind("<KeyRelease>", save_memory)
    desc.bind("<FocusOut>", save_memory)
    desc.bind("<<Paste>>", lambda e: root.after(80, save_memory))
    root.bind("<Destroy>", lambda e: save_memory() if e.widget is root else None, add="+")
    ttk.Label(frm, text="Password").grid(row=4, column=0, sticky="w", pady=6)
    tk.Entry(
        frm, textvariable=pass_var, show="*", bg=ENTRY_BG, fg=T("fg"), insertbackground=T("fg"),
        relief="flat", highlightthickness=1, highlightbackground=T("hilite"), font=("Segoe UI", 11),
    ).grid(row=4, column=1, columnspan=2, sticky="ew", pady=6, ipady=4)

    style = ttk.Style(root)
    style.configure("Dark.TCombobox", fieldbackground=ENTRY_BG, background=ENTRY_BG, foreground=T("fg"), arrowcolor=T("fg"))
    style.map(
        "Dark.TCombobox",
        fieldbackground=[("readonly", ENTRY_BG)],
        foreground=[("readonly", T("fg"))],
        background=[("readonly", ENTRY_BG)],
        selectbackground=[("readonly", ACCENT)],
        selectforeground=[("readonly", T("bg"))],
    )
    opt = ttk.Frame(frm)
    opt.grid(row=5, column=0, columnspan=3, sticky="w", pady=10)
    ttk.Label(opt, text="Expiry").pack(side="left")
    ttk.Combobox(
        opt, textvariable=expiry_var, values=["1d", "3d", "7d", "14d", "30d", "90d"],
        width=8, state="readonly", style="Dark.TCombobox",
    ).pack(side="left", padx=(8, 20))
    ttk.Label(opt, text="Connections").pack(side="left")
    ttk.Combobox(
        opt, textvariable=speed_var, values=list(SPEED_MAP.keys()),
        width=12, state="readonly", style="Dark.TCombobox",
    ).pack(side="left", padx=(8, 0))
    ttk.Label(opt, text="Light = low RAM, 50 MB/s = 6 connections").pack(side="left", padx=(8, 0))

    bar = ttk.Progressbar(frm, mode="determinate", maximum=100)
    _vista_bar(bar)
    bar.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(6, 2))
    ttk.Label(frm, textvariable=status_var).grid(row=7, column=0, columnspan=3, sticky="w")
    log_host = ttk.Frame(frm)
    log = tk.Text(
        log_host, height=5, bg=LOG_BG, fg=T("log_fg"), insertbackground=T("fg"),
        font=("Consolas", 10), relief="flat", wrap="word", state="disabled",
    )
    log_host.grid(row=8, column=0, columnspan=3, sticky="nsew", pady=4)
    log_host.rowconfigure(0, weight=1)
    log_host.columnconfigure(0, weight=1)
    log.grid(row=0, column=0, sticky="nsew")
    frm.rowconfigure(0, weight=1)
    frm.rowconfigure(8, weight=1)
    make_block_resizable(log_host)

    buttons = ttk.Frame(frm)
    buttons.grid(row=9, column=0, columnspan=3, sticky="ew", pady=(8, 0))
    upload_btn = ttk.Button(buttons, text="Upload")
    upload_btn.pack(side="left")
    stop_btn = ttk.Button(buttons, text="Stop", state="disabled")
    stop_btn.pack(side="left", padx=8)
    copy_btn = ttk.Button(buttons, text="Copy link", state="disabled")
    copy_btn.pack(side="left")

    def log_write(text: str) -> None:
        log.configure(state="normal")
        log.insert("end", text + "\n")
        log.see("end")
        log.configure(state="disabled")

    def set_busy(busy: bool) -> None:
        state["busy"] = busy
        upload_btn.configure(state="disabled" if busy else "normal")
        stop_btn.configure(state="normal" if busy else "disabled")
        copy_btn.configure(state="normal" if (not busy and state["url"]) else "disabled")

    def start() -> None:
        if state["busy"] or not paths:
            if not paths:
                messagebox.showwarning("Empty", "Add at least one file or folder.")
            return
        try:
            from transferit import Transferit
        except ImportError:
            messagebox.showerror("Missing package", "Run: pip install transferit-py")
            return
        state["stop"] = False
        state["stopped_reported"] = False
        set_busy(True)
        set_tab_status("Upload", "busy")
        job_start("Upload", "file upload")
        bar["value"] = 0
        status_var.set("Preparing...")
        log.configure(state="normal")
        log.delete("1.0", "end")
        log.configure(state="disabled")
        state["url"] = None
        title = title_var.get().strip() or None
        message = desc.get("1.0", "end").strip() or None
        password = pass_var.get().strip() or None
        sender = sender_var.get().strip() or None
        expiry = expiry_var.get() or "90d"
        conc = SPEED_MAP.get(speed_var.get(), 1)
        kwargs = {"title": title, "concurrency": conc}
        if sender:
            kwargs["sender"] = sender
            if message:
                kwargs["message"] = message
            if password:
                kwargs["password"] = password
            if expiry:
                kwargs["expiry"] = expiry
        else:
            if message or password or (expiry and expiry != "90d"):
                pass  # no account: skip message, password, expiry
        items = list(paths)
        uiq: queue.Queue = queue.Queue()
        state["uiq"] = uiq

        def pump() -> None:
            try:
                while True:
                    kind, payload = uiq.get_nowait()
                    if kind == "log":
                        log_write(payload)
                    elif kind == "status":
                        status_var.set(payload)
                    elif kind == "bar":
                        bar["value"] = payload
                    elif kind == "done":
                        if state["stopped_reported"]:
                            log_write("Note: the stopped upload finished in the background.")
                        else:
                            state["url"] = payload
                            set_tab_status("Upload", "ok")
                            toast("Upload complete", "ok")
                            session_note(True)
                            set_busy(False)
                            try:
                                days = _parse_expiry_days(expiry)
                                add_link(payload, "upload", "transfer.it", expiry_days=days, title=title or "")
                            except Exception:
                                pass
                    elif kind == "stopped":
                        state["stopped_reported"] = True
                        if payload == "force":
                            status_var.set("Stopped (the upload may still finish in the background).")
                            log_write("Stop forced after 6s - the upload library ignored the stop request. It may still complete in the background.")
                        else:
                            status_var.set("Stopped")
                        set_tab_status("Upload", "idle")
                        set_busy(False)
                    elif kind == "fail":
                        if state["stopped_reported"]:
                            log_write(f"Note: the stopped upload failed in the background: {payload}")
                        else:
                            log_write(f"Error: {payload}")
                            status_var.set("Failed")
                            set_tab_status("Upload", "fail")
                            set_busy(False)
                            messagebox.showerror("Upload failed", str(payload))
            except queue.Empty:
                pass
            if state["busy"]:
                root.after(200, pump)

        def worker() -> None:
            temp_dir = None
            try:
                if os.name == "nt":
                    try:
                        import ctypes
                        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x00004000)
                    except Exception:
                        pass
                if not sender:
                    uiq.put(("log", "No email. Uploading with no account. Password, description, and expiry are skipped."))
                if len(items) == 1 and Path(items[0]).is_dir():
                    upload_path = Path(items[0])
                    uiq.put(("log", f"Uploading folder: {upload_path.name}"))
                else:
                    # Put the bundle dir on the same drive as the first file when
                    # possible so hardlinks can succeed (no copy needed).
                    _drv = Path(items[0]).drive.rstrip("\\\\/")
                    temp_dir = None
                    if _drv:
                        for _cand in (Path(_drv) / "Users" / os.environ.get("USERNAME", "") / "AppData" / "Local" / "Temp",
                                      Path(_drv) / "Temp"):
                            if _cand.is_dir():
                                try:
                                    temp_dir = tempfile.mkdtemp(prefix="transferit_", dir=_cand)
                                    break
                                except OSError:
                                    pass
                    if not temp_dir:
                        temp_dir = tempfile.mkdtemp(prefix="transferit_")
                    uiq.put(("log", f"Bundling {len(items)} item(s) into one transfer..."))
                    uiq.put(("status", "Bundling..."))

                    def link_into(src_path: Path, dest: Path) -> str:
                        # Try links first (fast, no disk cost), but always fall
                        # back to a real copy: hardlinks can't cross drives and
                        # symlinks/junctions may be blocked on some systems.
                        if src_path.is_dir():
                            try:
                                os.symlink(src_path, dest, target_is_directory=True)
                                return "linked"
                            except OSError:
                                pass
                            if os.name == "nt":
                                import subprocess
                                r = subprocess.run(
                                    ["cmd", "/c", "mklink", "/J", str(dest), str(src_path)],
                                    capture_output=True, text=True,
                                )
                                if r.returncode == 0:
                                    return "junction"
                            import shutil as _sh
                            _sh.copytree(src_path, dest, symlinks=True, dirs_exist_ok=True)
                            return "copied"
                        try:
                            os.link(src_path, dest)
                            return "linked"
                        except OSError:
                            pass
                        try:
                            os.symlink(src_path, dest)
                            return "linked"
                        except OSError:
                            pass
                        import shutil as _sh
                        _sh.copy2(src_path, dest)
                        return "copied"

                    for i, src in enumerate(items, 1):
                        if state["stop"]:
                            raise InterruptedError("Stopped")
                        src_path = Path(src)
                        dest = Path(temp_dir) / src_path.name
                        n = 1
                        while dest.exists():
                            dest = Path(temp_dir) / f"{src_path.stem}_{n}{src_path.suffix}"
                            n += 1
                        how = link_into(src_path, dest)
                        uiq.put(("log", f"  [{i}/{len(items)}] {src_path.name} ({how})"))
                    upload_path = Path(temp_dir)
                    uiq.put(("log", "Bundle ready. Starting upload..."))

                prog = {"start": time.monotonic(), "last_t": time.monotonic(), "last_sent": 0, "spd": 0.0}

                def on_progress(sent, total):
                    if state["stop"]:
                        raise InterruptedError("Stopped")
                    if not total:
                        return
                    now = time.monotonic()
                    pct = sent / total * 100
                    elapsed = now - prog["start"]
                    avg = sent / elapsed if elapsed else 0
                    dt = now - prog["last_t"]
                    if dt >= 0.4:
                        prog["spd"] = (sent - prog["last_sent"]) / dt
                        prog["last_t"] = now
                        prog["last_sent"] = sent
                    eta = (total - sent) / prog["spd"] if prog["spd"] else 0
                    uiq.put(("bar", pct))
                    uiq.put(("status", f"{pct:.1f}%  {_fmt(sent)}/{_fmt(total)}  now {_fmt(prog['spd'])}/s  avg {_fmt(avg)}/s  ETA {_fmt_eta(eta)}"))

                def on_file_start(fileno, path, size):
                    uiq.put(("log", f"-> {path.name}  ({_fmt(size)})"))

                def on_file_done(fileno, path, size):
                    uiq.put(("log", f"ok {path.name}"))

                kwargs["on_progress"] = on_progress
                kwargs["on_file_start"] = on_file_start
                kwargs["on_file_done"] = on_file_done
                with Transferit(default_concurrency=conc) as tx:
                    result = tx.upload(upload_path, **kwargs)
                uiq.put(("log", f"{result.url}\nSize: {result.total_bytes:,} bytes  |  Files: {result.file_count}"))
                uiq.put(("bar", 100))
                uiq.put(("status", "Upload complete"))
                uiq.put(("done", result.url))
            except InterruptedError:
                uiq.put(("log", "Upload stopped."))
                uiq.put(("stopped", None))
            except Exception as exc:  # noqa: BLE001
                err = traceback.format_exc()
                (APP_DIR / "transferit_upload_error.log").write_text(err, encoding="utf-8")
                uiq.put(("log", err))
                uiq.put(("fail", str(exc)))
            finally:
                if temp_dir and Path(temp_dir).exists():
                    bundle = Path(temp_dir)
                    for child in list(bundle.iterdir()):
                        is_link = child.is_symlink() or (hasattr(child, "is_junction") and child.is_junction())
                        try:
                            if is_link or child.is_dir():
                                # rmdir removes a junction without touching the real folder
                                try:
                                    child.rmdir()
                                except OSError:
                                    if os.name == "nt":
                                        import subprocess
                                        subprocess.run(["cmd", "/c", "rmdir", str(child)], capture_output=True)
                                    else:
                                        child.unlink(missing_ok=True)
                            else:
                                child.unlink(missing_ok=True)
                        except OSError:
                            pass
                    try:
                        bundle.rmdir()
                    except OSError:
                        if os.name == "nt":
                            import subprocess
                            subprocess.run(["cmd", "/c", "rmdir", "/s", "/q", str(bundle)], capture_output=True)
                    uiq.put(("log", "Temp bundle deleted."))

        root.after(200, pump)
        state["thread"] = mk_thread(worker)
        state["thread"].start()

    def do_stop() -> None:
        if state["busy"]:
            state["stop"] = True
            status_var.set("Stopping...")
            # Watchdog: if the library ignores the stop request (exception
            # swallowed between chunks), unblock the UI after 6s anyway.
            uiq = state.get("uiq")
            if uiq is not None:
                def watchdog() -> None:
                    time.sleep(6)
                    th = state.get("thread")
                    if state["stop"] and not state["stopped_reported"] and th is not None and th.is_alive():
                        uiq.put(("stopped", "force"))
                threading.Thread(target=watchdog, daemon=True).start()

    def copy() -> None:
        if state["url"]:
            root.clipboard_clear()
            root.clipboard_append(state["url"])
            status_var.set("Link copied")

    upload_btn.configure(command=start)
    stop_btn.configure(command=do_stop)
    copy_btn.configure(command=copy)


def build_mega(parent) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = parent.winfo_toplevel()
    path_file = (APP_DIR / ".mega_path.txt")
    saved = path_file.read_text(encoding="utf-8").strip() if path_file.exists() else ""
    url_var = tk.StringVar(value="https://mega.nz/folder/")
    path_var = tk.StringVar(value=saved)
    status_var = tk.StringVar(value="Paste a public mega.nz link. No account.")
    speed_var = tk.StringVar(value="Speed: idle")
    state = {"cancel": None, "thread": None, "progress": None, "files": []}
    uiq: queue.Queue = queue.Queue()

    frm = ttk.Frame(parent, padding=14)
    frm.pack(fill="both", expand=True)
    frm.columnconfigure(1, weight=1)

    ttk.Label(frm, text="Link").grid(row=0, column=0, sticky="w", pady=4)
    ttk.Entry(frm, textvariable=url_var).grid(row=0, column=1, columnspan=2, sticky="ew", pady=4)
    ttk.Label(frm, text="Save to").grid(row=1, column=0, sticky="w", pady=4)
    ttk.Entry(frm, textvariable=path_var).grid(row=1, column=1, sticky="ew", pady=4)

    def choose() -> None:
        start = path_var.get().strip() or str(Path.home())
        chosen = filedialog.askdirectory(
            title="Folder for mega.nz downloads",
            initialdir=start if Path(start).is_dir() else str(Path.home()),
            parent=root,
        )
        if chosen:
            path_var.set(chosen)
            path_file.write_text(chosen, encoding="utf-8")

    ttk.Button(frm, text="Choose folder", command=choose).grid(row=1, column=2, padx=(8, 0), sticky="ew")

    buttons = ttk.Frame(frm)
    buttons.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(6, 2))

    log_host = ttk.Frame(frm)
    log = tk.Text(log_host, height=6, bg=T("log"), fg=T("log_fg"), insertbackground=T("fg"),
                  font=("Consolas", 10), relief="flat", wrap="word")
    log_host.grid(row=3, column=0, columnspan=3, sticky="nsew", pady=8)
    log_host.rowconfigure(0, weight=1)
    log_host.columnconfigure(0, weight=1)
    log.grid(row=0, column=0, sticky="nsew")
    frm.rowconfigure(3, weight=1)
    make_block_resizable(log_host)
    bar = ttk.Progressbar(frm, mode="determinate", maximum=100)
    _vista_bar(bar)
    bar.grid(row=4, column=0, columnspan=3, sticky="ew")
    ttk.Label(frm, textvariable=speed_var, font=("Segoe UI", 12)).grid(row=5, column=0, columnspan=3, sticky="w")
    ttk.Label(frm, textvariable=status_var).grid(row=6, column=0, columnspan=3, sticky="w")

    def write(text: str) -> None:
        log.insert("end", text + "\n")
        log.see("end")

    def pump() -> None:
        try:
            while True:
                kind, payload = uiq.get_nowait()
                if kind == "write":
                    write(payload)
                elif kind == "status":
                    status_var.set(payload)
                elif kind == "error":
                    write(payload)
                    status_var.set("Failed")
                    messagebox.showerror("mega.nz", payload[-800:])
        except queue.Empty:
            pass
        root.after(200, pump)

    root.after(200, pump)

    def run_list() -> None:
        url = url_var.get().strip()
        if "#" not in url:
            messagebox.showinfo("Link", "Paste the full link, including the #key.")
            return
        status_var.set("Listing...")
        log.delete("1.0", "end")

        def work() -> None:
            try:
                _node, files = mega_public_files(url)
                total = sum(f["size"] for f in files)
                add_link(url, "download", "mega", expiry_days=90, note="first seen", size=total)
                state["files"] = files
                total = sum(f["size"] for f in files)
                uiq.put(("write", f"{len(files)} files, {_fmt(total)}"))
                for f in files[:200]:
                    uiq.put(("write", f"{f['rel']}  {_fmt(f['size'])}"))
                if len(files) > 200:
                    uiq.put(("write", f"... {len(files) - 200} more"))
                uiq.put(("status", "Listed. Choose a folder, then Download."))
            except Exception as exc:  # noqa: BLE001
                uiq.put(("error", str(exc)))

        mk_thread(work).start()

    def run_download() -> None:
        folder = path_var.get().strip()
        if not folder:
            messagebox.showinfo("Folder", "Choose a folder first.")
            choose()
            return
        url = url_var.get().strip()
        out = Path(folder)
        out.mkdir(parents=True, exist_ok=True)
        path_file.write_text(str(out), encoding="utf-8")
        cancel = threading.Event()
        state["cancel"] = cancel
        set_tab_status("Mega", "busy")
        job_start("Mega", "mega.nz download")
        log.delete("1.0", "end")

        def work() -> None:
            try:
                _node, files = mega_public_files(url)
                total = sum(f["size"] for f in files)
                add_link(url, "download", "mega", expiry_days=90, note="downloaded", size=total, downloaded=True)
                jobs = [(f, out / f["rel"]) for f in files]
                total = sum(f["size"] for f, _d in jobs)
                uiq.put(("write", f"{len(jobs)} files, {_fmt(total)}"))
                progress = Progress(total)
                state["progress"] = progress
                failed = []

                def job(pair) -> None:
                    item, dest = pair
                    if cancel.is_set():
                        return
                    try:
                        status = download_one("", item, dest, 1, 1024 * 1024, progress, cancel)
                        session_note(status == "ok", item.get("size", 0) if status == "ok" else 0)
                        uiq.put(("write", f"[{status}] {dest.name}"))
                    except Cancelled:
                        return
                    except Exception as exc:  # noqa: BLE001
                        failed.append(str(exc))
                        uiq.put(("write", f"[fail] {item['name']}: {exc}"))

                with ThreadPoolExecutor(max_workers=1) as pool:
                    list(pool.map(job, jobs))
                set_tab_status("Mega", "idle" if cancel.is_set() else ("fail" if failed else "ok"))
                if not cancel.is_set():
                    toast("Mega download complete" if not failed else f"Mega done with {len(failed)} failure(s)", "fail" if failed else "ok")
                uiq.put(("status", "Stopped." if cancel.is_set() else progress.line("done")))
                if failed:
                    uiq.put(("write", f"{len(failed)} failed"))
            except Exception as exc:  # noqa: BLE001
                set_tab_status("Mega", "fail")
                uiq.put(("error", str(exc)))

        state["thread"] = mk_thread(work)
        state["thread"].start()

        def tick() -> None:
            progress = state.get("progress")
            if progress is not None:
                pct, avg, current = progress.sample()
                bar["value"] = pct
                rate = current or avg
                left = max(0, progress.total - progress.done)
                eta = _fmt_eta(left / rate) if rate > 1 else "--"
                speed_var.set(f"Speed: {_fmt(current)}/s    average {_fmt(avg)}/s    ETA {eta}")
                status_var.set(progress.line())
                set_mini(status_var.get(), pct)
            if state["thread"] is not None and state["thread"].is_alive():
                root.after(500, tick)

        root.after(500, tick)

    def stop() -> None:
        if state["cancel"] is not None:
            state["cancel"].set()
            status_var.set("Stopping...")

    ttk.Button(buttons, text="List files", command=run_list).pack(side="left")
    ttk.Button(buttons, text="Download", style="Accent.TButton", command=run_download).pack(side="left", padx=8)
    ttk.Button(buttons, text="Stop", command=stop).pack(side="left")
    ttk.Button(buttons, text="Open folder", command=lambda: open_path(path_var.get().strip())).pack(side="right")
    write("Public links only. No account. The link must include the #key.")


def build_archive(parent) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = parent.winfo_toplevel()
    path_file = (APP_DIR / ".archive_path.txt")
    saved = path_file.read_text(encoding="utf-8").strip() if path_file.exists() else ""
    url_var = tk.StringVar(value="https://archive.org/details/")
    path_var = tk.StringVar(value=saved)
    only_var = tk.StringVar()
    status_var = tk.StringVar(value="Paste an archive.org item link. No account.")
    speed_var = tk.StringVar(value="Speed: idle")
    state = {"cancel": None, "thread": None, "progress": None, "files": [], "picked": None}
    uiq: queue.Queue = queue.Queue()

    frm = ttk.Frame(parent, padding=14)
    frm.pack(fill="both", expand=True)
    frm.columnconfigure(1, weight=1)

    ttk.Label(frm, text="Link").grid(row=0, column=0, sticky="w", pady=4)
    ttk.Entry(frm, textvariable=url_var).grid(row=0, column=1, columnspan=2, sticky="ew", pady=4)
    ttk.Label(frm, text="Save to").grid(row=1, column=0, sticky="w", pady=4)
    ttk.Entry(frm, textvariable=path_var).grid(row=1, column=1, sticky="ew", pady=4)

    def choose() -> None:
        start = path_var.get().strip() or str(Path.home())
        chosen = filedialog.askdirectory(
            title="Folder for archive.org downloads",
            initialdir=start if Path(start).is_dir() else str(Path.home()),
            parent=root,
        )
        if chosen:
            path_var.set(chosen)
            path_file.write_text(chosen, encoding="utf-8")

    ttk.Button(frm, text="Choose folder", command=choose).grid(row=1, column=2, padx=(8, 0), sticky="ew")
    ttk.Label(frm, text="Only (optional)").grid(row=2, column=0, sticky="w", pady=4)
    ttk.Entry(frm, textvariable=only_var).grid(row=2, column=1, columnspan=2, sticky="ew", pady=4)

    buttons = ttk.Frame(frm)
    buttons.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(6, 2))

    log_host = ttk.Frame(frm)
    log = tk.Text(log_host, height=6, bg=T("log"), fg=T("log_fg"), insertbackground=T("fg"),
                  font=("Consolas", 10), relief="flat", wrap="word")
    log_host.grid(row=4, column=0, columnspan=3, sticky="nsew", pady=8)
    log_host.rowconfigure(0, weight=1)
    log_host.columnconfigure(0, weight=1)
    log.grid(row=0, column=0, sticky="nsew")
    frm.rowconfigure(4, weight=1)
    make_block_resizable(log_host)
    bar = ttk.Progressbar(frm, mode="determinate", maximum=100)
    _vista_bar(bar)
    bar.grid(row=5, column=0, columnspan=3, sticky="ew")
    ttk.Label(frm, textvariable=speed_var, font=("Segoe UI", 12)).grid(row=6, column=0, columnspan=3, sticky="w")
    ttk.Label(frm, textvariable=status_var).grid(row=7, column=0, columnspan=3, sticky="w")

    def write(text: str) -> None:
        log.insert("end", text + "\n")
        log.see("end")

    def pump() -> None:
        try:
            while True:
                kind, payload = uiq.get_nowait()
                if kind == "write":
                    write(payload)
                elif kind == "status":
                    status_var.set(payload)
                elif kind == "error":
                    write(payload)
                    status_var.set("Failed")
                    messagebox.showerror("archive.org", payload[-800:])
        except queue.Empty:
            pass
        root.after(200, pump)

    root.after(200, pump)

    def item_id(url: str) -> str:
        text = url.strip().rstrip("/")
        for mark in ("/details/", "/download/"):
            if mark in text:
                text = text.split(mark, 1)[1]
                break
        text = text.split("?", 1)[0].split("#", 1)[0].split("/", 1)[0]
        if not text or text in ("archive.org", "www.archive.org"):
            raise ValueError("paste an archive.org/details/ or /download/ link")
        return text

    def list_item(ident: str) -> tuple[str, list[dict]]:
        req = urllib.request.Request(
            f"https://archive.org/metadata/{ident}",
            headers={"User-Agent": UA, "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode())
        meta = data.get("metadata") or {}
        title = meta.get("title") or ident
        if isinstance(title, list):
            title = title[0]
        files = []
        for f in data.get("files") or []:
            name = f.get("name") or ""
            if not name or name.startswith("_") or "/" in name.replace("\\", "/").split("/", 1)[0] and name.endswith((".xml", ".sqlite", ".torrent")):
                continue
            size = int(f.get("size") or 0)
            files.append({
                "name": name,
                "size": size,
                "format": f.get("format") or "",
                "url": f"https://archive.org/download/{ident}/{urllib.parse.quote(name)}",
            })
        files.sort(key=lambda x: x["name"].lower())
        return str(title), files

    def run_list() -> None:
        try:
            ident = item_id(url_var.get())
        except ValueError as exc:
            messagebox.showinfo("Link", str(exc))
            return
        status_var.set("Listing...")
        log.delete("1.0", "end")

        def work() -> None:
            try:
                title, files = list_item(ident)
                total = sum(f["size"] for f in files)
                add_link(url_var.get().strip(), "download", "archive.org", title=title, expiry_days=0, note="archive item", size=total)
                state["files"] = files
                total = sum(f["size"] for f in files)
                uiq.put(("write", f"{title}"))
                uiq.put(("write", f"{len(files)} files, {_fmt(total)}"))
                for f in files[:300]:
                    uiq.put(("write", f"{f['name']}  {_fmt(f['size'])}  {f['format']}"))
                if len(files) > 300:
                    uiq.put(("write", f"... {len(files) - 300} more"))
                uiq.put(("status", "Listed. Untick files you do not want, then Download."))
            except Exception as exc:  # noqa: BLE001
                uiq.put(("error", str(exc)))

        mk_thread(work).start()

    def pick_files() -> None:
        files = state.get("files") or []
        if not files:
            messagebox.showinfo("Files", "List files first.")
            return
        win = tk.Toplevel(root)
        win.title("Pick files")
        win.geometry("760x520")
        win.configure(bg=T("bg"))
        box = ttk.Frame(win, padding=10)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text="Untick anything you do not want.").pack(anchor="w")
        cv = tk.Canvas(box, bg=T("bg"), highlightthickness=0)
        sb = ttk.Scrollbar(box, orient="vertical", command=cv.yview)
        inner = ttk.Frame(cv)
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.create_window((0, 0), window=inner, anchor="nw")
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True, pady=8)
        sb.pack(side="right", fill="y", pady=8)

        chosen = state.get("picked")
        if chosen is None:
            chosen = {f["name"] for f in files}
        vars_by_name: dict[str, tk.BooleanVar] = {}
        for i, f in enumerate(files):
            var = tk.BooleanVar(value=f["name"] in chosen)
            vars_by_name[f["name"]] = var
            ttk.Checkbutton(inner, variable=var).grid(row=i, column=0, sticky="w")
            ttk.Label(inner, text=f"{f['name']}   {_fmt(f['size'])}   {f['format']}").grid(row=i, column=1, sticky="w")

        def all_on() -> None:
            for var in vars_by_name.values():
                var.set(True)

        def all_off() -> None:
            for var in vars_by_name.values():
                var.set(False)

        def save() -> None:
            selected = {name for name, var in vars_by_name.items() if var.get()}
            state["picked"] = None if len(selected) == len(files) else selected
            label = "all files" if state["picked"] is None else f"{len(selected)} files"
            pick_btn.configure(text=f"Pick files ({label})")
            win.destroy()

        btns = ttk.Frame(box)
        btns.pack(anchor="w", pady=(8, 0))
        ttk.Button(btns, text="All", command=all_on).pack(side="left")
        ttk.Button(btns, text="None", command=all_off).pack(side="left", padx=6)
        ttk.Button(btns, text="Use these", command=save).pack(side="left", padx=6)

    def run_download() -> None:
        folder = path_var.get().strip()
        if not folder:
            messagebox.showinfo("Folder", "Choose a folder first.")
            choose()
            return
        try:
            ident = item_id(url_var.get())
        except ValueError as exc:
            messagebox.showinfo("Link", str(exc))
            return
        only = only_var.get().strip().lower()
        out = Path(folder) / ident
        out.mkdir(parents=True, exist_ok=True)
        path_file.write_text(folder, encoding="utf-8")
        cancel = threading.Event()
        state["cancel"] = cancel
        set_tab_status("Archive.org", "busy")
        job_start("Archive.org", "item download")
        log.delete("1.0", "end")

        def work() -> None:
            try:
                title, files = list_item(ident)
                total = sum(f["size"] for f in files)
                add_link(url_var.get().strip(), "download", "archive.org", title=title, expiry_days=0, note="downloaded", size=total, downloaded=True)
                if only:
                    files = [f for f in files if only in f["name"].lower() or only in f["format"].lower()]
                picked = state.get("picked")
                if picked is not None:
                    files = [f for f in files if f["name"] in picked]
                jobs = [(f, out / f["name"]) for f in files]
                total = sum(f["size"] for f, _d in jobs)
                uiq.put(("write", f"{title}: {len(jobs)} files, {_fmt(total)}"))
                progress = Progress(total)
                state["progress"] = progress
                failed = []

                def job(pair) -> None:
                    item, dest = pair
                    if cancel.is_set():
                        return
                    try:
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        if dest.exists() and item["size"] and dest.stat().st_size == item["size"]:
                            progress.add(item["size"])
                            uiq.put(("write", f"[skip] {item['name']}"))
                            return
                        part = dest.with_suffix(dest.suffix + ".part")
                        req = urllib.request.Request(item["url"], headers={"User-Agent": UA})
                        with urllib.request.urlopen(req, timeout=120) as resp:
                            with open(part, "wb") as fh:
                                while True:
                                    if cancel.is_set():
                                        return
                                    chunk = resp.read(1024 * 1024)
                                    if not chunk:
                                        break
                                    fh.write(chunk)
                                    progress.add(len(chunk))
                        os.replace(part, dest)
                        uiq.put(("write", f"[ok] {item['name']}"))
                    except Exception as exc:  # noqa: BLE001
                        failed.append(f"{item['name']}: {exc}")
                        uiq.put(("write", f"[fail] {item['name']}: {exc}"))

                with ThreadPoolExecutor(max_workers=2) as pool:
                    futs = [pool.submit(job, pair) for pair in jobs]
                    for fut in as_completed(futs):
                        if cancel.is_set():
                            break
                        fut.result()
                set_tab_status("Archive.org", "idle" if cancel.is_set() else ("fail" if failed else "ok"))
                if not cancel.is_set():
                    toast("Archive.org download complete" if not failed else f"Archive.org done with {len(failed)} failure(s)", "fail" if failed else "ok")
                uiq.put(("status", "Stopped" if cancel.is_set() else f"Done. {out}"))
                if failed:
                    uiq.put(("write", f"{len(failed)} failed"))
            except Exception as exc:  # noqa: BLE001
                set_tab_status("Archive.org", "fail")
                uiq.put(("error", str(exc)))

        state["thread"] = mk_thread(work)
        state["thread"].start()

        def tick() -> None:
            progress = state.get("progress")
            if progress is not None:
                pct, avg, current = progress.sample()
                bar["value"] = pct
                rate = current or avg
                left = max(0, progress.total - progress.done)
                eta = _fmt_eta(left / rate) if rate > 1 else "--"
                speed_var.set(f"Speed: {_fmt(current)}/s    average {_fmt(avg)}/s    ETA {eta}")
            if state["thread"] is not None and state["thread"].is_alive():
                root.after(500, tick)

        root.after(500, tick)

    def stop() -> None:
        if state["cancel"] is not None:
            state["cancel"].set()
            status_var.set("Stopping...")
            write("Stopping...")

    ttk.Button(buttons, text="List files", command=run_list).pack(side="left")
    pick_btn = ttk.Button(buttons, text="Pick files (all)", command=pick_files)
    pick_btn.pack(side="left", padx=8)
    ttk.Button(buttons, text="Download", style="Accent.TButton", command=run_download).pack(side="left")
    ttk.Button(buttons, text="Stop", command=stop).pack(side="left", padx=8)
    ttk.Button(buttons, text="Open folder", command=lambda: open_path(path_var.get().strip())).pack(side="right")
    write("Public items only. No account. Paste a details or download link. List, then Pick files to untick what you do not want.")


# --- Gofile tab (batch downloads) ---------------------------------------------
# GoFile's store servers only serve raw bytes when the request carries the
# accountToken cookie. Without it the old "link" from /contents answers with an
# HTML download page (it redirects to gofile.io/d/<id>). Verified live 2026-12.
# The tab keeps its own helpers so nothing in the existing code changes.

GF_TAB_TOKEN_FILE = (APP_DIR / ".gofile_token.txt")


def gf_tab_headers(token: str) -> dict:
    return {
        "User-Agent": GF_UA,
        "Accept": "*/*",
        "Cookie": "accountToken=" + token,
        "Referer": "https://gofile.io/",
    }


def gf_tab_refresh_token() -> str:
    """Drop the cached guest token and create a fresh one."""
    try:
        GF_TAB_TOKEN_FILE.unlink(missing_ok=True)
    except OSError:
        pass
    return gf_guest_token()


def gf_tab_list(token: str, cid: str, password: str = "") -> tuple[str, list[dict]]:
    """List a share. Handles folder shares and single-file shares."""
    root = gf_fetch(token, cid, password)
    status = root.get("passwordStatus") or "passwordOk"
    if status == "passwordRequired":
        raise ValueError("this share is password-protected - type the password in the Password field")
    if status != "passwordOk":
        raise ValueError(f"gofile says: {status}")
    if (root.get("type") or "folder") != "folder":
        link = root.get("link") or ""
        if not link:
            raise ValueError("gofile returned no download link for this file")
        name = gf_safe(root.get("name") or cid)
        return gf_safe(cid), [{
            "name": name,
            "rel": Path(name),
            "size": int(root.get("size") or 0),
            "link": link,
        }]
    return gf_list_files(token, cid, password)


def gf_tab_download_one(item: dict, dest: Path, token: str, progress, cancel, retries: int = 3) -> str:
    """Download one gofile file. Cookie-authenticated, HTML-guarded, resumable."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    size = int(item.get("size") or 0)
    if dest.exists() and size and dest.stat().st_size == size:
        progress.add(size, real=False)
        return "skip"
    part = dest.with_name(dest.name + ".part")
    counted = 0
    last: Exception | None = None
    for attempt in range(max(1, retries)):
        if cancel.is_set():
            raise Cancelled()
        try:
            have = part.stat().st_size if part.exists() else 0
            if size and have > size:
                have = 0
            headers = gf_tab_headers(token)
            if have:
                headers["Range"] = f"bytes={have}-"
            req = urllib.request.Request(item["link"], headers=headers)
            with urllib.request.urlopen(req, timeout=120) as resp:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if "text/html" in ctype:
                    raise OSError("gofile returned a web page instead of the file - link may be dead, private, or blocked")
                resume = bool(have) and getattr(resp, "status", 200) == 206
                if resume and counted < have:
                    progress.add(have - counted, real=False)
                    counted = have
                with open(part, "ab" if resume else "wb") as fh:
                    while True:
                        if cancel.is_set():
                            raise Cancelled()
                        chunk = resp.read(1024 * 1024)
                        if not chunk:
                            break
                        fh.write(chunk)
                        progress.add(len(chunk))
                got = part.stat().st_size
                if size and got != size:
                    raise OSError(f"short file {got} != {size}")
            os.replace(part, dest)
            return "ok"
        except Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            last = exc
            try:
                counted = part.stat().st_size if part.exists() else 0
            except OSError:
                counted = 0
            if attempt + 1 < max(1, retries):
                time.sleep(min(15, 2 ** attempt))
    raise last if last is not None else OSError("download failed")


def build_gofile(parent) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = parent.winfo_toplevel()
    path_file = (APP_DIR / ".gofile_path.txt")
    saved = path_file.read_text(encoding="utf-8").strip() if path_file.exists() else ""
    path_var = tk.StringVar(value=saved)
    pass_var = tk.StringVar()
    files_var = tk.IntVar(value=3)
    status_var = tk.StringVar(value="Paste one or more gofile.io/d/ links, one per line.")
    speed_var = tk.StringVar(value="Speed: idle")
    state = {"cancel": None, "thread": None, "progress": None}
    uiq: queue.Queue = queue.Queue()

    frm = ttk.Frame(parent, padding=14)
    frm.pack(fill="both", expand=True)
    frm.columnconfigure(1, weight=1)

    ttk.Label(frm, text="Links (one per line)").grid(row=0, column=0, sticky="nw", pady=4)
    links_wrap = ttk.Frame(frm)
    links_wrap.grid(row=0, column=1, columnspan=2, sticky="nsew", pady=4)
    links_wrap.columnconfigure(0, weight=1)
    make_block_resizable(links_wrap)
    box = tk.Text(
        links_wrap, height=4, bg=T("entry"), fg=T("fg"), insertbackground=T("fg"),
        font=("Consolas", 10), relief="flat", wrap="none",
        highlightthickness=1, highlightbackground=T("hilite"),
    )
    box.grid(row=0, column=0, sticky="nsew")
    box_sb = ttk.Scrollbar(links_wrap, orient="vertical", command=box.yview)
    box.configure(yscrollcommand=box_sb.set)
    box_sb.grid(row=0, column=1, sticky="ns")

    ttk.Label(frm, text="Password (optional)").grid(row=1, column=0, sticky="w", pady=4)
    ttk.Entry(frm, textvariable=pass_var, show="*").grid(row=1, column=1, sticky="ew", pady=4)

    def load_list() -> None:
        name = filedialog.askopenfilename(
            parent=root, title="Pick a .txt file with one link per line",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if not name:
            return
        try:
            text = Path(name).read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            messagebox.showerror("Load list", f"Could not read {name}: {exc}")
            return
        box.delete("1.0", "end")
        box.insert("1.0", text.strip() + ("\n" if text.strip() else ""))
        n = len([ln for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")])
        status_var.set(f"Loaded {n} links from {Path(name).name}")

    ttk.Button(frm, text="Load list...", command=load_list).grid(row=1, column=2, padx=(8, 0), pady=4)

    ttk.Label(frm, text="Save to").grid(row=2, column=0, sticky="w", pady=4)
    ttk.Entry(frm, textvariable=path_var).grid(row=2, column=1, sticky="ew", pady=4)

    def choose() -> None:
        start = path_var.get().strip() or str(Path.home())
        chosen = filedialog.askdirectory(
            title="Folder for Gofile downloads",
            initialdir=start if Path(start).is_dir() else str(Path.home()),
            parent=root,
        )
        if chosen:
            path_var.set(chosen)
            try:
                path_file.write_text(chosen, encoding="utf-8")
            except OSError:
                pass

    ttk.Button(frm, text="Choose folder", command=choose).grid(row=2, column=2, padx=(8, 0), pady=4)

    opt = ttk.Frame(frm)
    opt.grid(row=3, column=0, columnspan=3, sticky="w", pady=6)
    ttk.Label(opt, text="Files at once").pack(side="left")
    ttk.Spinbox(opt, from_=1, to=16, textvariable=files_var, width=4).pack(side="left", padx=(6, 16))
    ttk.Label(opt, text="Every link lands in its own subfolder. Guest account, no login.").pack(side="left")

    buttons = ttk.Frame(frm)
    buttons.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(6, 2))

    log_host = ttk.Frame(frm)
    log = tk.Text(log_host, height=6, bg=T("log"), fg=T("log_fg"), insertbackground=T("fg"),
                  font=("Consolas", 10), relief="flat", wrap="word")
    log_host.grid(row=5, column=0, columnspan=3, sticky="nsew", pady=8)
    log_host.rowconfigure(0, weight=1)
    log_host.columnconfigure(0, weight=1)
    log.grid(row=0, column=0, sticky="nsew")
    frm.rowconfigure(5, weight=1)
    make_block_resizable(log_host)
    bar = ttk.Progressbar(frm, mode="determinate", maximum=100)
    _vista_bar(bar)
    bar.grid(row=6, column=0, columnspan=3, sticky="ew")
    ttk.Label(frm, textvariable=speed_var, font=("Segoe UI", 12)).grid(row=7, column=0, columnspan=3, sticky="w")
    ttk.Label(frm, textvariable=status_var).grid(row=8, column=0, columnspan=3, sticky="w")

    def write(text: str) -> None:
        log.insert("end", text + "\n")
        log.see("end")

    def set_busy(busy: bool) -> None:
        list_btn.configure(state="disabled" if busy else "normal")
        dl_btn.configure(state="disabled" if busy else "normal")
        stop_btn.configure(state="normal" if busy else "disabled")

    def get_links() -> list[str]:
        out: list[str] = []
        for line in box.get("1.0", "end").splitlines():
            u = line.strip()
            if u and not u.startswith("#") and u not in out:
                out.append(u)
        return out

    def list_one(url: str, password: str):
        cid = gf_content_id(url)
        token = gf_guest_token()
        pws = ["", password] if password else [""]
        last = None
        for pw in pws:
            try:
                return gf_tab_list(token, cid, pw)
            except Exception as exc:  # noqa: BLE001
                last = exc
                low = str(exc).lower()
                if any(k in low for k in ("notpremium", "unauthor", "401", "token", "auth")):
                    try:
                        token = gf_tab_refresh_token()
                    except Exception:  # noqa: BLE001
                        pass
        raise last

    def pump() -> None:
        try:
            while True:
                kind, payload = uiq.get_nowait()
                if kind == "write":
                    write(payload)
                elif kind == "status":
                    status_var.set(payload)
                elif kind == "finish":
                    done_line, failed_n, stopped = payload
                    bar["value"] = 0 if stopped else 100
                    status_var.set(done_line)
                    if failed_n:
                        write(f"{failed_n} failed (logged to gofile_errors.log next to this script).")
                    elif not stopped:
                        write("Done.")
                    set_busy(False)
                elif kind == "error":
                    write(f"error: {payload}")
                    set_busy(False)
                    messagebox.showerror("Gofile", str(payload))
        except queue.Empty:
            pass
        root.after(200, pump)

    root.after(200, pump)

    def run(download_after: bool) -> None:
        urls = get_links()
        if not urls:
            messagebox.showinfo("Links", "Paste at least one gofile.io/d/ link, one per line.")
            return
        folder = path_var.get().strip()
        if download_after and not folder:
            choose()
            folder = path_var.get().strip()
            if not folder:
                return
        password = pass_var.get().strip()
        try:
            nfiles = max(1, int(files_var.get()))
        except (tk.TclError, ValueError):
            nfiles = 3
        set_busy(True)
        set_tab_status("Gofile", "busy")
        job_start("Gofile", "gofile.io share download")
        log.delete("1.0", "end")
        status_var.set(f"Listing {len(urls)} links...")
        cancel = threading.Event()
        state["cancel"] = cancel
        state["progress"] = None
        speed_var.set("Speed: idle")
        bar["value"] = 0

        def work() -> None:
            bad: list[tuple[str, str, str]] = []
            lock = threading.Lock()
            try:
                listings = []
                for i, u in enumerate(urls, 1):
                    if cancel.is_set():
                        break
                    uiq.put(("status", f"Listing {i}/{len(urls)}..."))
                    try:
                        title, files = list_one(u, password)
                    except Exception as exc:  # noqa: BLE001
                        with lock:
                            bad.append((u, "-", str(exc)))
                        uiq.put(("write", f"[fail] {u}: {exc}"))
                        continue
                    listings.append((u, title, files))
                    add_link(u, "download", "gofile", title=title, expiry_days=0, note="gofile tab", downloaded=download_after)
                    uiq.put(("write", f"[ok] {title}  ({len(files)} files, {_fmt(sum(f['size'] for f in files))})"))

                if download_after:
                    out = Path(folder)
                    out.mkdir(parents=True, exist_ok=True)
                    try:
                        path_file.write_text(str(out), encoding="utf-8")
                    except OSError:
                        pass
                    used: dict[str, str] = {}
                    jobs = []
                    for u, title, files in listings:
                        base = title
                        n = 1
                        while base in used and used[base] != u:
                            base = f"{title}_{n}"
                            n += 1
                        used[base] = u
                        for it in files:
                            jobs.append((it, out / base / it["rel"], u))
                    total = sum(int(it.get("size") or 0) for it, _d, _u in jobs)
                    uiq.put(("write", f"Downloading {len(jobs)} files, {_fmt(total)}"))
                    progress = Progress(total)
                    state["progress"] = progress
                    token = gf_guest_token()

                    def job(trip) -> None:
                        it, dest, u = trip
                        if cancel.is_set():
                            return
                        try:
                            st = gf_tab_download_one(it, dest, token, progress, cancel)
                            session_note(st == "ok", it.get("size", 0) if st == "ok" else 0)
                            uiq.put(("write", f"[{st}] {dest}"))
                        except Cancelled:
                            return
                        except Exception as exc:  # noqa: BLE001
                            with lock:
                                bad.append((u, str(dest), str(exc)))
                            uiq.put(("write", f"[fail] {dest}: {exc}"))

                    with ThreadPoolExecutor(max_workers=nfiles) as pool:
                        futs = [pool.submit(job, t) for t in jobs]
                        for f in as_completed(futs):
                            if cancel.is_set():
                                break
                            f.result()
                    stopped = cancel.is_set()
                    uiq.put(("finish", ("Stopped. Partial file discarded (no resume support)." if stopped else progress.line("done"), len(bad), stopped)))
                else:
                    uiq.put(("finish", (f"Listed {len(listings)} of {len(urls)} links.", len(bad), cancel.is_set())))
                if download_after:
                    set_tab_status("Gofile", "fail" if bad else "ok")
                    toast("Gofile downloads complete" if not bad else f"Gofile done with {len(bad)} failure(s)", "fail" if bad else "ok")
                else:
                    set_tab_status("Gofile", "idle")
                if bad:
                    try:
                        with (APP_DIR / "gofile_errors.log").open("a", encoding="utf-8") as fh:
                            fh.write(f"# {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
                            for u, name, err in bad:
                                fh.write(f"{u}\t{name}\t{err}\n")
                    except OSError:
                        pass
            except Exception as exc:  # noqa: BLE001
                import traceback
                set_tab_status("Gofile", "fail")
                try:
                    (APP_DIR / "gofile_errors.log").write_text(traceback.format_exc(), encoding="utf-8")
                except OSError:
                    pass
                uiq.put(("error", str(exc)))

        state["thread"] = mk_thread(work)
        state["thread"].start()

        def tick() -> None:
            progress = state.get("progress")
            if progress is not None:
                pct, avg, current = progress.sample()
                bar["value"] = pct
                rate = current or avg
                left = max(0, progress.total - progress.done)
                eta = _fmt_eta(left / rate) if rate > 1 else "--"
                speed_var.set(f"Speed: {_fmt(current)}/s    average {_fmt(avg)}/s    ETA {eta}")
                status_var.set(progress.line())
                set_mini(status_var.get(), pct)
            if state["thread"] is not None and state["thread"].is_alive():
                root.after(500, tick)

        root.after(500, tick)

    def stop() -> None:
        if state["cancel"] is not None:
            state["cancel"].set()
            status_var.set("Stopping after the current chunk...")
            write("Stopping...")

    def open_folder() -> None:
        folder = path_var.get().strip()
        if folder and Path(folder).is_dir():
            open_path(folder)

    list_btn = ttk.Button(buttons, text="List files", command=lambda: run(False))
    list_btn.pack(side="left")
    dl_btn = ttk.Button(buttons, text="Download all", style="Accent.TButton", command=lambda: run(True))
    dl_btn.pack(side="left", padx=8)
    stop_btn = ttk.Button(buttons, text="Stop", command=stop, state="disabled")
    stop_btn.pack(side="left")
    ttk.Button(buttons, text="Open folder", command=open_folder).pack(side="right")
    write("Paste gofile.io/d/ links, one per line (# lines are ignored). Download all = batch over every link.")


def tools_dir() -> Path:
    d = (APP_DIR / "tools")
    d.mkdir(exist_ok=True)
    return d


def find_ytdlp() -> str | None:
    exe = "yt-dlp.exe" if os.name == "nt" else "yt-dlp"
    local = tools_dir() / exe
    if local.exists():
        return str(local)
    import shutil
    return shutil.which("yt-dlp") or shutil.which("yt-dlp.exe")


def find_ffmpeg() -> str | None:
    exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    local = tools_dir() / exe
    if local.exists():
        return str(local)
    import shutil
    found = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")
    if found:
        return found
    if os.name == "nt":
        candidates = [
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "ffmpeg" / "bin" / "ffmpeg.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "ffmpeg" / "bin" / "ffmpeg.exe",
            Path(r"C:\ffmpeg\bin\ffmpeg.exe"),
            Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe",
            Path(os.environ.get("USERPROFILE", "")) / "scoop" / "shims" / "ffmpeg.exe",
            Path(r"C:\ProgramData\chocolatey\bin\ffmpeg.exe"),
        ]
        # winget packages folder
        winget = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        if winget.is_dir():
            for p in winget.rglob("ffmpeg.exe"):
                candidates.append(p)
                break
        for c in candidates:
            if c and c.exists():
                return str(c)
    return None


def find_ffprobe() -> str | None:
    """Locate ffprobe next to ffmpeg, on PATH, or in the usual install spots."""
    ff = find_ffmpeg()
    if ff:
        sib = Path(ff).parent / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
        if sib.exists():
            return str(sib)
    import shutil
    found = shutil.which("ffprobe") or shutil.which("ffprobe.exe")
    if found:
        return found
    if ff:
        p = Path(ff)
        for cand in (p.parent / "ffprobe.exe", p.parent / "ffprobe"):
            if cand.exists():
                return str(cand)
    return None


def ffprobe_duration(path: Path) -> float:
    """Media duration in seconds via ffprobe, or 0.0 if it can't be read."""
    probe = find_ffprobe()
    if not probe:
        return 0.0
    import subprocess
    try:
        r = subprocess.run(
            [probe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, timeout=30)
        return float((r.stdout or "").strip() or 0)
    except Exception:  # noqa: BLE001
        return 0.0


# --- Plex-friendly renaming ------------------------------------------------

VIDEO_EXTS = {".mkv", ".mp4", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".ts", ".mpg", ".mpeg"}

# junk that Plex matchers choke on, or that just clutters a library name
_PLEX_JUNK = re.compile(
    r"\s*[\[\(]\s*(?:"
    r"\d{3,4}p|\d+[kK]|60fps|\d+fps|hd|fhd|uhd|hq|vq|"
    r"official(?:\s*(?:video|music video|audio|full))?|"
    r"music video|lyric[s]?\s*video|audio|visual|mv|m\.?v|"
    r"remaster(?:ed)?|extended|uncensored|explicit|"
    r"web(?:-|\s)?(?:rip|dl|cap|src)|webrip|bluray|brrip|dvd(?:rip)?|hdrip|dvdscr|hdtv|"
    r"x264|x265|h ?264|h ?265|hevc|avc|av1|vp9|"
    r"aac|mp3|opus|flac|\d{3}\s?kbps|"
    r"subbed?|subs?|eng(?:lish)?|multi|dual audio|"
    r"(?:the\s)?movie|full\s?(?:movie|episode|video)|"
    r"trailer|teaser|clip|short|shorts|preview|reaction|review"
    r")[\)\]]",
    re.IGNORECASE,
)

# bare (unbracketed) scene-release tokens: "720p WEB-DL x264 AAC", "HDTV x264-ROTG"
_PLEX_BARE_JUNK = re.compile(
    r"(?:\s|^)(?:"
    r"\d{3,4}p|\d+[kK](?:\s?fps)?|\d+fps|10bit|8bit|"
    r"web-?dl(?:rip)?|webrip|web-?cap|hdrip|bluray|brrip|hdtv|dvdscr(?:eener)?|dvdrip|"
    r"x264|x265|h\.?264|h\.?265|hevc|avc|av1|vp9|"
    r"aac2?0?|mp3|opus|flac|ddp?5\.?1|atmos|"
    r"proper|repack(?:ed)?|internal|remux|UNRATED|extended|subbed"
    r")(?:-[A-Za-z0-9]+)*(?=\s|$)",
    re.IGNORECASE,
)

_PLEX_SEASON_EP = re.compile(r"\bs(\d{1,2})\s*e(\d{1,3})\b", re.IGNORECASE)
_PLEX_SEASON_EP_ALT = re.compile(r"\b(\d{1,2})x(\d{2,3})\b")  # 1x02 style
_PLEX_YEAR = re.compile(r"\b(19\d{2}|20\d{2})\b")
_PLEX_BAD_CHARS = re.compile(r'[<>:"/\\|?*]+')


def plex_clean_name(stem: str) -> str:
    """Turn a messy download name into something Plex's matchers like.

    Strips resolution/codec/source/quality tags in brackets, collapses
    separators, removes characters illegal on Windows, and tidies spacing.
    """
    name = stem
    name = _PLEX_BAD_CHARS.sub(" ", name)
    name = name.replace("_", " ")
    # dot-separated release names first, so the junk passes below can see the tokens:
    # "The.Matrix.1999.1080p" -> "The Matrix 1999 1080p"
    name = re.sub(r"(?<=\w)\.(?=\w)", " ", name)
    # drop trailing release-group tags like "-[YTS.AM]" or " [RarBG]" FIRST,
    # before the junk passes (their trailing "-" would otherwise block matches)
    name = re.sub(r"\s*[-\u2013\u2014]?\s*\[[A-Za-z0-9 .&'-]{1,30}\]\s*$", "", name)
    # drop bracketed junk tags (repeat: some names stack several)
    for _ in range(4):
        new = _PLEX_JUNK.sub(" ", name)
        if new == name:
            break
        name = new
    # drop bare scene-release junk (repeat: tags can chain, e.g. "720p WEB-DL x264 AAC")
    for _ in range(6):
        new = _PLEX_BARE_JUNK.sub(" ", name)
        if new == name:
            break
        name = new
    # drop leading channel-style prefixes like "[Channel] - "
    name = re.sub(r"^\s*[\[\(][^\)\]]{1,40}[\)\]]\s*[-:]?\s*", " ", name)
    name = re.sub(r"\s*[\-\u2013\u2014]\s*$", "", name)          # trailing dash
    name = re.sub(r"^\s*[-\u2013\u2014]\s*", "", name)           # leading dash
    name = re.sub(r"\s{2,}", " ", name).strip(" .-")
    return name or stem


def _plex_movie_folder_name(stem: str) -> str:
    """Plex movie-folder name: cleaned title with a trailing bare year
    becoming "(Year)" - "Movie.Name.2024.1080p.x264" -> "Movie Name (2024)"."""
    clean = plex_clean_name(stem)
    if _PLEX_SEASON_EP.search(clean) or _PLEX_SEASON_EP_ALT.search(clean):
        return clean  # episode-ish folder name: just clean it, no year logic
    ym = _PLEX_YEAR.search(clean)
    if ym:
        y = ym.group(1)
        before = clean[:ym.start()].strip(" -.")
        after = clean[ym.end():].strip(" -.")
        if before and not after:
            return f"{before} ({y})"
    return clean


def plex_plan(folder: Path, recursive: bool = False,
              rename_folders: bool = True) -> tuple[list[tuple[Path, Path]], list[tuple[Path, Path]]]:
    """Scan folder for video files and return (file_pairs, folder_pairs).

    Plex conventions applied:
    - junk tags removed, illegal characters stripped
    - SxxExx kept and normalised so episodes group into the right season
    - a bare 4-digit year near the end becomes "(Year)" for movie matching
    - names that already match are skipped
    - rename_folders: a subfolder holding exactly ONE video and no episode
      token is treated as a movie folder and renamed too
      ("Movie.Name.2024.1080p" -> "Movie Name (2024)"). File pairs are
      remapped so apply() can rename the folder first, then the files.
    With recursive=True, subfolders are scanned too.
    """
    files_plan: list[tuple[Path, Path]] = []
    folders_plan: list[tuple[Path, Path]] = []
    if not folder.is_dir():
        return files_plan, folders_plan
    # --- movie folder pass (deepest folders first) ---
    folder_renames: dict[Path, Path] = {}
    if rename_folders:
        dirs = sorted((p for p in folder.rglob("*") if p.is_dir()),
                      key=lambda d: len(d.parts), reverse=True)
        taken_names: set[str] = set()
        for d in dirs:
            if d == folder:
                continue
            try:
                kids = [c for c in d.iterdir()]
            except OSError:
                continue
            videos = [c for c in kids if c.is_file() and c.suffix.lower() in VIDEO_EXTS]
            subdirs = [c for c in kids if c.is_dir()]
            if len(videos) != 1 or subdirs:
                continue  # not a single-movie folder (protects Show/Season layouts)
            if _PLEX_SEASON_EP.search(d.name) or _PLEX_SEASON_EP_ALT.search(d.name):
                continue  # episode folder: Plex matches on files, leave alone
            clean = _plex_movie_folder_name(d.name)
            if not clean or clean == d.name:
                continue
            new_d = d.with_name(clean)
            if new_d.exists() or clean.lower() in taken_names:
                continue
            taken_names.add(clean.lower())
            folder_renames[d] = new_d
            folders_plan.append((d, new_d))

    def _remap(p: Path) -> Path:
        """Map a path through the pending folder renames (longest prefix wins)."""
        for old_d, new_d in sorted(folder_renames.items(), key=lambda kv: len(kv[0].parts), reverse=True):
            try:
                rel = p.relative_to(old_d)
                return new_d / rel if str(rel) != "." else new_d
            except ValueError:
                continue
        return p

    taken: set[str] = set()
    files = sorted(folder.rglob("*")) if recursive else sorted(folder.iterdir())
    for p in files:
        if not p.is_file() or p.suffix.lower() not in VIDEO_EXTS:
            continue
        stem = p.stem
        clean = plex_clean_name(stem)
        # normalise season/episode tokens: "s1e2" -> "S01E02"
        m = _PLEX_SEASON_EP.search(clean)
        if m:
            clean = _PLEX_SEASON_EP.sub(
                lambda mm: f"S{int(mm.group(1)):02d}E{int(mm.group(2)):02d}", clean)
        else:
            m2 = _PLEX_SEASON_EP_ALT.search(clean)
            if m2:
                clean = _PLEX_SEASON_EP_ALT.sub(
                    lambda mm: f"S{int(mm.group(1)):02d}E{int(mm.group(2)):02d}", clean)
        # movie year: "Movie 2024" or "Movie 2024 1080p" -> "Movie (2024)"
        if not _PLEX_SEASON_EP.search(clean):
            ym = _PLEX_YEAR.search(clean)
            if ym and (ym.end() >= len(clean) - 1 or clean[ym.end():ym.end() + 2].strip().startswith(" ")):
                y = ym.group(1)
                before = clean[:ym.start()].strip(" -.")
                after = clean[ym.end():].strip(" -.")
                if before and not after:
                    clean = f"{before} ({y})"
        new_name = clean + p.suffix.lower()
        # collision guard (per folder, so recursive scans stay safe)
        parent = _remap(p.parent)
        base, n = clean, 1
        while (new_name.lower() in taken or
               ((parent / new_name).exists() and (parent / new_name) != p)):
            n += 1
            new_name = f"{base} ({n}){p.suffix.lower()}"
        taken.add(new_name.lower())
        if new_name != p.name:
            files_plan.append((_remap(p), parent / new_name))
    # folder renames deepest-first so parents exist when children move
    folders_plan.sort(key=lambda kv: len(kv[0].parts), reverse=True)
    return files_plan, folders_plan


_EP_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])S(\d{1,2})\s*E\s*(\d{1,3})(?!\d)", re.I)
_EP_TOKEN_ALT_RE = re.compile(r"(?<![A-Za-z0-9])(\d{1,2})\s*[xX]\s*(\d{1,3})(?!\d)")


def _episode_tail_title(stem: str) -> str:
    """The episode title text that sits after the SxxExx token, if any:
    'Art - S02E12 - Science Fun' -> 'Science Fun'. Quality/codec junk and
    [group] tags are stripped."""
    s = re.sub(r"\s+", " ", stem.replace(".", " ").replace("_", " ")).strip()
    m = _EP_TOKEN_RE.search(s) or _EP_TOKEN_ALT_RE.search(s)
    if not m:
        return ""
    tail = s[m.end():]
    tail = re.sub(r"\b(1080|720|2160|480)p?\b", "", tail, flags=re.I)
    tail = re.sub(r"\b(web(-| )?dl|webrip|hdtv|dvdrip|bluray|bdrip|x26[45]|h26[45]|hevc|aac|repack|proper|internal)\b",
                  "", tail, flags=re.I)
    tail = re.sub(r"\[[^\]]*\]", " ", tail)
    tail = re.sub(r"^[\s\u2013\u2014:-]+", "", tail)
    return tail.strip(" \u2013\u2014.,-")


def show_episode_plan(src_dir: Path, show: str, season: int, titles: list[str],
                      first_ep: int = 1, recursive: bool = False) -> list[tuple[Path, Path]]:
    """Plan a Plex TV-library layout for a pile of episode files.

    FILE NAMES WIN: a file that already carries an episode code
    (S02E12 / 2x12) keeps that season and episode - it is never renumbered
    by list order. Its title text after the code ('... - Science Fun') is
    kept too. Only files with NO code fall back to sequential numbering
    from ``first_ep`` using the pasted ``titles`` list (titles[i] is the
    i-th untagged file). Files already in the exact target layout are
    skipped entirely.

    Layout: src_dir/<Show>/Season XX/<Show> - SXXEXX[ - Episode title].ext
    """
    show_clean = plex_clean_name(show.strip()).strip() or "Show"
    files = (sorted(src_dir.rglob("*")) if recursive else sorted(src_dir.iterdir()))
    files = [p for p in files if p.is_file() and p.suffix.lower() in VIDEO_EXTS]
    plan: list[tuple[Path, Path]] = []
    taken: set[str] = set()
    seq = first_ep
    ti = 0  # index into the pasted titles list (untagged files only)
    for p in files:
        parsed = plex_parse_episode(p.stem)
        if parsed:
            s, ep = parsed[1], parsed[2]
            title = _episode_tail_title(p.stem)
        else:
            s, ep = season, seq
            seq += 1
            title = plex_clean_name(titles[ti].strip()) if ti < len(titles) and titles[ti].strip() else ""
            ti += 1
        season_dir = src_dir / show_clean / f"Season {s:02d}"
        name = f"{show_clean} - S{s:02d}E{ep:02d}"
        if title:
            name += f" - {title}"
        new_name = name + p.suffix.lower()
        n = 1
        while new_name.lower() in taken:
            n += 1
            new_name = f"{name} ({n}){p.suffix.lower()}"
        taken.add(new_name.lower())
        new = season_dir / new_name
        if new == p:
            continue  # already exactly where it belongs
        plan.append((p, new))
    return plan


# --- a.111477.xyz indexer ----------------------------------------------------

IDX_BASE = "https://a.111477.xyz"
# only these two sections are indexed (movies + shows)
IDX_SECTIONS = (("movies", "Movies"), ("tvs", "Shows"))

_ROW_RE = re.compile(r'<tr[^>]*data-entry="true"[^>]*>.*?</tr>', re.S)
_ATTR_RE = re.compile(r'data-(name|url|sort)="([^"]*)"')


def _unescape(s: str) -> str:
    """HTML-unescape an attribute value (names contain &#39;, &amp;, etc.)."""
    import html as _html
    return _html.unescape(s)


# one persistent HTTPS connection per thread: the TLS handshake to Cloudflare
# costs 300-800ms, and doing it fresh for every folder listing dominated the
# fetch time. Reusing the connection cuts that entirely - same request rate,
# less waiting. Thread-local so the parallel workers each get their own.
_idx_conn_local = threading.local()


def _idx_conn():
    """Get (or open) this thread's keep-alive connection to the index."""
    import http.client
    conn = getattr(_idx_conn_local, "conn", None)
    if conn is None:
        conn = http.client.HTTPSConnection("a.111477.xyz", timeout=60)
        _idx_conn_local.conn = conn
    return conn


def _idx_conn_reset():
    """Drop this thread's connection (after an error) so the next fetch
    opens a fresh one."""
    conn = getattr(_idx_conn_local, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass
        _idx_conn_local.conn = None


def idx_fetch(url: str, retries: int = 4) -> str:
    """Fetch one index page with retries, over a reused keep-alive connection
    and gzip compression (the Movies listing is 11.5 MB raw; gzip cuts it to
    ~1.5 MB). The site is Cloudflare-fronted and rate-limits hard (429) when
    pushed; we back off patiently so a search survives the limit."""
    import gzip as _gzip
    import http.client as _hc
    from urllib.parse import urlsplit
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            parts = urlsplit(url)
            conn = _idx_conn()
            conn.request("GET", parts.path + ("?" + parts.query if parts.query else ""),
                         headers={
                "User-Agent": UA,
                "Host": parts.netloc,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "en-US,en;q=0.9",
                "Accept-Encoding": "gzip",
                "Connection": "keep-alive",
            })
            resp = conn.getresponse()
            body = resp.read()
            if resp.getheader("Content-Encoding", "") == "gzip":
                body = _gzip.decompress(body)
            if resp.status in (429, 500, 502, 503):
                last_exc = OSError(f"HTTP {resp.status}")
                _idx_conn_reset()  # fresh connection after a limit
                time.sleep(3 + attempt * 5)
                continue
            if resp.status >= 400:
                raise OSError(f"HTTP {resp.status} for {url}")
            return body.decode("utf-8", errors="replace")
        except (OSError, _hc.HTTPException) as exc:
            last_exc = exc
            _idx_conn_reset()
            if isinstance(exc, OSError) and "429" in str(exc):
                time.sleep(3 + attempt * 5)
            else:
                time.sleep(1 + attempt * 2)
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            _idx_conn_reset()
            time.sleep(1 + attempt * 2)
    raise OSError(f"index fetch failed after {retries} tries: {last_exc}")


# small parallel burst for fetching missing folder listings: fast enough that
# a cold search feels instant, small enough that the site's rate limiter
# (which fires around ~6 concurrent requests) never sees a storm.
IDX_WORKERS = 3


def idx_parse(html: str) -> list[dict]:
    """Parse a directory-listing page into entries:
    {name, url, is_dir, size} where size is bytes or None for folders."""
    entries: list[dict] = []
    for row in _ROW_RE.findall(html):
        attrs = dict(_ATTR_RE.findall(row))
        name = _unescape(attrs.get("name", "").strip())
        href = _unescape(attrs.get("url", "").strip())
        if not name or not href:
            continue
        is_dir = "Directory" in row or href.endswith("/")
        size = None
        try:
            s = int(attrs.get("sort", "-1"))
            if s >= 0:
                size = s
        except ValueError:
            pass
        entries.append({"name": name, "url": href, "is_dir": is_dir, "size": size})
    return entries


def idx_browse(path: str = "") -> list[dict]:
    """List one directory (path like '/tvs/' or '/tvs/Breaking Bad/')."""
    if not path.startswith("/"):
        path = "/" + path
    html = idx_fetch(IDX_BASE + urllib.parse.quote(path, safe="/%"))
    return idx_parse(html)


# ---- on-disk cache (gzip-compressed, atomic writes) ------------------------

def _load_cache(cache_path) -> dict:
    """Load the folder cache. Supports the gzip format used since 1.5.12 and
    the plain-JSON files older versions wrote. Empty listings are dropped on
    load: an empty entry means a fetch that hit a Cloudflare challenge page
    (1.5.14 bug), not a genuinely empty folder - keeping them would poison
    every later search with "0 results"."""
    if not cache_path or not Path(cache_path).exists():
        return {}
    cache: dict = {}
    try:
        import gzip
        with gzip.open(cache_path, "rt", encoding="utf-8") as f:
            cache = json.loads(f.read())
    except Exception:  # noqa: BLE001 - not gzip (or corrupt): try plain
        try:
            cache = json.loads(Path(cache_path).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}
    # purge poisoned empty listings
    for sec in list(cache):
        cache[sec] = {k: v for k, v in cache[sec].items() if v}
        if not cache[sec]:
            del cache[sec]
    return cache


def _save_cache(cache: dict, cache_path) -> None:
    """Save the folder cache gzipped + atomically (write tmp, then replace),
    so a crash mid-write can't corrupt the mirror."""
    if not cache_path:
        return
    try:
        import gzip
        cache_path = Path(cache_path)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache_path.with_suffix(".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=6) as f:
            f.write(json.dumps(cache, separators=(",", ":")))
        os.replace(tmp, cache_path)
    except Exception:  # noqa: BLE001
        pass


def idx_deep_sync(sections: tuple = IDX_SECTIONS, cache_path=None,
                  progress=None, cancel=None,
                  workers: int = IDX_WORKERS) -> int:
    """Walk the whole index and cache EVERY folder listing on disk, so all
    later searches are fully local: instant and offline. Resumable - folders
    already cached cost nothing, so an interrupted sync picks up where it
    stopped. Saves periodically so progress survives cancel/crash.

    Returns (fetched, failed): failed counts folders we could not retrieve
    (site unreachable / rate-limited / challenge page), so the caller can
    report an honest result instead of claiming success after doing nothing.
    An empty top-level listing is NEVER cached - that means the parse hit a
    Cloudflare challenge, not an empty section (the 1.5.14 bug)."""
    cache = _load_cache(cache_path)
    fetched = 0
    failed = 0
    since_save = 0
    t0 = time.time()
    last_report = 0.0
    for sec, label in sections:
        top = cache.get(sec, {}).get(f"/{sec}/")
        if not top:
            if progress:
                progress(f"Deep sync: listing {label}...", 0, 0)
            try:
                top = idx_browse(f"/{sec}/")
            except OSError:
                failed += 1
                continue
            if not top:  # challenge page / unparseable - do not cache empty
                failed += 1
                continue
            cache.setdefault(sec, {})[f"/{sec}/"] = top
        # BFS over every folder: fetch missing listings, queue their subdirs
        queue = [e["url"] for e in top if e["is_dir"]]
        queued: set[str] = set(queue)
        while queue:
            if cancel and cancel():
                _save_cache(cache, cache_path)
                return fetched, failed
            batch = queue[: workers * 4]
            del queue[: workers * 4]
            batch = [u for u in batch if u not in cache.get(sec, {})]
            if not batch:
                continue
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futs = {pool.submit(idx_browse, u): u for u in batch}
                for fut in as_completed(futs):
                    u = futs[fut]
                    queued.discard(u)
                    try:
                        sub = fut.result()
                    except Exception:  # noqa: BLE001
                        failed += 1
                        continue
                    if not sub:  # unparseable page - don't poison the cache
                        failed += 1
                        continue
                    cache.setdefault(sec, {})[u] = sub
                    fetched += 1
                    since_save += 1
                    for e in sub:
                        if e["is_dir"] and e["url"] not in cache.get(sec, {}) \
                                and e["url"] not in queued:
                            queue.append(e["url"])
                            queued.add(e["url"])
                    # live progress: report often, with rate and an honest
                    # total (done vs done+queued; the total grows as new
                    # folders are discovered, so the bar climbs and settles)
                    now = time.time()
                    if progress and (fetched % 5 == 0 or now - last_report >= 10):
                        last_report = now
                        total = fetched + len(queue) + len(batch)
                        elapsed = max(now - t0, 1)
                        rate = fetched / elapsed
                        msg = (f"Deep sync: {fetched} folder(s) this run "
                               f"({sum(len(d) for d in cache.values()):,} cached total, "
                               f"{rate:.1f}/s)")
                        progress(msg, fetched, total)
            if since_save >= 200:
                _save_cache(cache, cache_path)
                since_save = 0
    _save_cache(cache, cache_path)
    return fetched, failed


def idx_search(query: str, sections: tuple = IDX_SECTIONS,
               max_dirs: int = 250, progress=None, cache_path: Path | None = None,
               cancel=None) -> list[dict]:
    """Search movies + shows. Fast and cache-first:

    1. Folder phase: the section's top-level listing (cached after the first
       scan) is matched against the query - zero network on repeat searches.
    2. File phase: matched folders are searched from cache instantly; only
       folders with no cached listing are fetched, in a small parallel burst
       (IDX_WORKERS) with patient 429 backoff, so a cold search takes
       seconds instead of minutes and never trips the site's rate limiter.
    3. A cached-only pass over every other folder lets episode-name queries
       find things the user already browsed, with no network at all.

    ``progress(msg, done, total)`` and ``cancel()`` are optional.
    """
    q = query.strip().lower()
    if not q:
        return []
    found: list[dict] = []
    seen: set[str] = set()

    # ---- load folder cache ----
    cache: dict[str, dict[str, list[dict]]] = _load_cache(cache_path)

    def _fetch(path: str) -> list[dict] | None:
        """One folder listing: cache first, network only if missing."""
        for d in cache.values():
            if path in d:
                return d[path]
        try:
            return idx_browse(path)
        except OSError:
            return None

    for sec, label in sections:
        if cancel and cancel():
            break
        # phase 1: top-level listing (cached under "/<sec>/" by _browse,
        # so a search right after browsing costs zero network)
        top = cache.get(sec, {}).get(f"/{sec}/") or cache.get(sec, {}).get("__top__")
        if not top:
            if progress:
                progress(f"Listing {label}...", 0, 1)
            top = _fetch(f"/{sec}/")
            if not top:  # None = failed, [] = unparseable - never cache empty
                continue
            cache.setdefault(sec, {})[f"/{sec}/"] = top
        dirs = [e for e in top if e["is_dir"]]
        # top-level file matches (flat files, e.g. /movies/x.mkv)
        for e in top:
            if not e["is_dir"] and q in e["name"].lower() and e["url"] not in seen:
                seen.add(e["url"])
                found.append(e)
        # matched folders = names contain the query
        matched = [d for d in dirs if q in d["name"].lower()]
        matched_urls = {d["url"] for d in matched}

        # phase 2: collect every folder we might need (matched shows AND
        # their season folders, since episode files live one level deeper),
        # fetch all the missing ones in ONE parallel burst, then match
        # everything in memory. Cache hits cost zero network; the burst is
        # small (IDX_WORKERS) so the site's rate limiter never sees a storm.
        need: list[str] = []
        need_seen: set[str] = set()
        for d in matched:
            sub = cache.get(sec, {}).get(d["url"])
            if sub is None:
                if d["url"] not in need_seen:
                    need.append(d["url"]); need_seen.add(d["url"])
                continue
            for e in sub:
                # season folders inside a matched show: their listings are
                # needed too (episodes live there), fetched in the same burst
                if e["is_dir"] and e["url"] not in matched_urls:
                    if cache.get(sec, {}).get(e["url"]) is None and e["url"] not in need_seen:
                        need.append(e["url"]); need_seen.add(e["url"])

        if need:
            if progress:
                progress(f"{label}: fetching {len(need)} folder(s)...", 0, len(need))
            done = 0
            with ThreadPoolExecutor(max_workers=IDX_WORKERS) as pool:
                futs = {pool.submit(_fetch, u): u for u in need}
                for fut in as_completed(futs):
                    if cancel and cancel():
                        for f in futs:
                            f.cancel()
                        break
                    done += 1
                    u = futs[fut]
                    if progress:
                        progress(f"{label}: {u} ({done}/{len(need)})", done, len(need))
                    try:
                        sub = fut.result()
                    except Exception:  # noqa: BLE001
                        sub = None
                    if not sub:  # None = fetch failed, [] = unparseable page
                        continue
                    cache.setdefault(sec, {})[u] = sub

        # now match everything from cache (matched folders + their seasons)
        for d in matched:
            sub = cache.get(sec, {}).get(d["url"], [])
            for e in sub:
                if q in e["name"].lower() and e["url"] not in seen:
                    seen.add(e["url"])
                    e["section"] = d["name"]
                    found.append(e)
                if e["is_dir"] and e["url"] not in matched_urls:
                    for e2 in cache.get(sec, {}).get(e["url"], []):
                        if q in e2["name"].lower() and e2["url"] not in seen:
                            seen.add(e2["url"])
                            e2["section"] = f"{d['name']}/{e['name']}"
                            found.append(e2)

        # phase 2b: cached-only pass over ALL other folders (no network):
        # lets episode-name queries find things in folders the user already
        # browsed, even when the folder name itself doesn't match
        for d in dirs:
            if d["url"] in matched_urls:
                continue
            for e in cache.get(sec, {}).get(d["url"], []):
                if q in e["name"].lower() and e["url"] not in seen:
                    seen.add(e["url"])
                    e["section"] = d["name"]
                    found.append(e)
                if e["is_dir"]:
                    for e2 in cache.get(sec, {}).get(e["url"], []):
                        if q in e2["name"].lower() and e2["url"] not in seen:
                            seen.add(e2["url"])
                            e2["section"] = f"{d['name']}/{e['name']}"
                            found.append(e2)

    # ---- save cache (merged with old, so nothing fetched is lost) ----
    _save_cache(cache, cache_path)
    if progress:
        progress("Search done", 1, 1)
    return found


def idx_cache_folder(sec: str, path: str, entries: list[dict],
                     cache_path: Path | None) -> None:
    """Store one folder listing in the on-disk cache (used after browsing).
    Empty listings are never stored - an empty result means the page could
    not be parsed (Cloudflare challenge), not an empty folder."""
    if not cache_path or not entries:
        return
    cache = _load_cache(cache_path)
    cache.setdefault(sec, {})[path] = entries
    _save_cache(cache, cache_path)


# --- ffmpeg target-size compression ----------------------------------------


def ffmpeg_target_cmd(ffmpeg: str, src: Path, dst: Path, target_mb: float,
                      duration_s: float, resolution: int | None = None,
                      preset: str = "medium") -> list[str] | None:
    """Build an ffmpeg command that forces the output under target_mb.

    Splits the budget: audio gets 128k AAC, the rest goes to video at a
    computed bitrate. Optional resolution cap scales the video down first,
    which is the single biggest size lever. Returns None when the duration
    is unknown (can't compute a bitrate then).
    """
    if duration_s <= 0:
        return None
    audio_kbps = 128
    total_kbps = (target_mb * 1024 * 1024 * 8) / duration_s / 1000  # kilobits/sec
    video_kbps = total_kbps - audio_kbps
    if video_kbps < 100:
        video_kbps = 100  # floor: below this the picture is unwatchable anyway
    cmd = [ffmpeg, "-y", "-i", str(src)]
    if resolution:
        cmd += ["-vf", f"scale=-2:'min({resolution},ih)'"]
    cmd += [
        "-c:v", "libx264", "-preset", preset,
        "-b:v", f"{int(video_kbps)}k", "-maxrate", f"{int(video_kbps * 1.06)}k",
        "-bufsize", f"{int(video_kbps * 2)}k",
        "-c:a", "aac", "-b:a", f"{audio_kbps}k",
        "-movflags", "+faststart",
        str(dst),
    ]
    return cmd


def ffmpeg_progress_pct(line: str, duration_s: float) -> float | None:
    """Parse ffmpeg's progress line (time=00:01:23.45) into a percent."""
    if duration_s <= 0:
        return None
    m = re.search(r"time=(\d+):(\d{2}):(\d{2}\.?\d*)", line)
    if not m:
        return None
    secs = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return max(0.0, min(100.0, secs / duration_s * 100))


def _dl(url: str, dest: Path, log) -> None:
    """Download url to dest. Tries the default TLS context, then certifi,
    then (broken/missing CA stores only) an unverified context, then
    curl.exe / PowerShell. One of these works on Windows."""
    import shutil as _sh

    def _urlopen(ctx):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, context=ctx, timeout=120) as r, open(dest, "wb") as fh:
            _sh.copyfileobj(r, fh)

    # 1) default context; on TLS failure, log and continue to alternatives
    try:
        _urlopen(None)
        return
    except Exception as exc:  # noqa: BLE001
        if "SSL" not in str(exc).upper() and "CERTIFICATE" not in str(exc).upper():
            raise
        log("  TLS certificate problem, trying alternatives...")

    # 2) certifi's CA bundle (bundled with the frozen exe)
    try:
        import certifi
        import ssl
        _urlopen(ssl.create_default_context(cafile=certifi.where()))
        return
    except Exception:  # noqa: BLE001
        pass

    # 3) last resort: skip verification (downloads come from github.com;
    #    only used when the machine has no/broken CA store)
    try:
        import ssl
        _urlopen(ssl._create_unverified_context())  # noqa: SLF001
        log("  note: downloaded without certificate verification")
        return
    except Exception:  # noqa: BLE001
        pass

    # 4) hand it to curl.exe (ships with Windows 10+) or PowerShell
    curl = _sh.which("curl.exe")
    if curl:
        import subprocess
        if subprocess.run([curl, "-L", "--fail", "-o", str(dest), url]).returncode == 0:
            log("  downloaded with curl.exe")
            return
    ps = _sh.which("powershell.exe")
    if ps:
        import subprocess
        cmd = [ps, "-NoProfile", "-Command",
               f"$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri '{url}' -OutFile '{dest}'"]
        if subprocess.run(cmd).returncode == 0 and dest.exists():
            log("  downloaded with PowerShell")
            return
    raise OSError(f"could not download {url} (TLS and curl/PowerShell all failed)")


def install_ytdlp_ffmpeg(log_fn=None) -> tuple[bool, str]:
    """Download yt-dlp and ffmpeg into tools/ next to this script. Windows only for the binaries."""
    def log(msg: str) -> None:
        if log_fn:
            log_fn(msg)

    d = tools_dir()
    if os.name != "nt":
        log("On Linux/Mac install with: sudo apt install ffmpeg  and  pip install -U yt-dlp")
        return False, "Use system package manager on this OS"

    try:
        log("Downloading yt-dlp.exe...")
        _dl("https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe",
            d / "yt-dlp.exe", log)
        log("yt-dlp.exe ready")

        log("Downloading ffmpeg (this can take a minute)...")
        zip_path = d / "ffmpeg.zip"
        _dl("https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
            zip_path, log)
        import zipfile
        with zipfile.ZipFile(zip_path) as zf:
            for name in zf.namelist():
                if name.endswith("/bin/ffmpeg.exe") or name.endswith("/bin/ffprobe.exe"):
                    data = zf.read(name)
                    (d / Path(name).name).write_bytes(data)
                    log(f"  {Path(name).name}")
        zip_path.unlink(missing_ok=True)
        log("ffmpeg ready in tools/")
        return True, str(d)
    except Exception as exc:  # noqa: BLE001
        log(f"Install failed: {exc}")
        return False, str(exc)


def ytdlp_is_playlist(url: str) -> bool:
    u = (url or "").lower()
    return ("list=" in u or "/playlist" in u or "@" in u
            or "/channel/" in u or "/c/" in u or "/user/" in u
            or "/branches" in u)


def ytdlp_list_titles(ytdlp: str, url: str) -> list[str]:
    """Titles of every entry in a playlist/channel, or [] for a single video."""
    import subprocess

    cmd = [ytdlp, "--flat-playlist", "--print", "%(title)s", url]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except Exception:  # noqa: BLE001
        return []
    if proc.returncode != 0:
        return []
    return [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]


def ytdlp_download(ytdlp: str, ffmpeg: str | None, out: Path, fmt: str, subs: bool, template: str, url: str,
                   container: str = "mkv") -> list[str]:
    """Build and return the yt-dlp command for one download."""
    cmd = [ytdlp, "--newline", "--no-mtime", "-o", str(out / f"{template}.%(ext)s")]
    if ffmpeg:
        cmd += ["--ffmpeg-location", str(Path(ffmpeg).parent)]
    if fmt == "Audio only (mp3)":
        cmd += ["-x", "--audio-format", "mp3"]
    else:
        if subs:
            cmd += ["--write-subs", "--sub-langs", "en", "--convert-subs", "srt"]
        heights = {"4K (2160p)": 2160, "1440p": 1440, "1080p": 1080, "720p": 720, "480p": 480}
        h = heights.get(fmt)
        if h:
            fmt_sel = f"bestvideo[height<={h}]+bestaudio/best[height<={h}]"
        else:
            fmt_sel = "bestvideo+bestaudio/best"
        cmd += ["-f", fmt_sel]
        if ffmpeg:
            # Export as the chosen container (mkv by default, mp4 on request).
            cmd += ["--merge-output-format", "mp4" if container.lower() == "mp4" else "mkv"]
    cmd.append(url)
    return cmd


def build_ytdlp(parent) -> None:
    import subprocess
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = parent.winfo_toplevel()
    path_file = (APP_DIR / ".ytdlp_path.txt")
    saved = path_file.read_text(encoding="utf-8").strip() if path_file.exists() else ""
    url_var = tk.StringVar()
    path_var = tk.StringVar(value=saved)
    _cfg = load_settings()
    fmt_var = tk.StringVar(value=_cfg.get("ytdlp_fmt") or "Best video")
    status_var = tk.StringVar(value="Paste a YouTube, X, or Facebook link.")
    state = {"proc": None, "cancel": False, "entries": []}

    frm = ttk.Frame(parent, padding=14)
    frm.pack(fill="both", expand=True)
    frm.columnconfigure(1, weight=1)

    ttk.Label(frm, text="Link").grid(row=0, column=0, sticky="w", pady=4)
    ttk.Entry(frm, textvariable=url_var).grid(row=0, column=1, columnspan=2, sticky="ew", pady=4)

    ttk.Label(frm, text="Save to").grid(row=1, column=0, sticky="w", pady=4)
    ttk.Entry(frm, textvariable=path_var).grid(row=1, column=1, sticky="ew", pady=4)

    def choose() -> None:
        start = path_var.get().strip() or str(Path.home())
        chosen = filedialog.askdirectory(title="Download folder", initialdir=start if Path(start).is_dir() else str(Path.home()), parent=root)
        if chosen:
            path_var.set(chosen)
            path_file.write_text(chosen, encoding="utf-8")

    ttk.Button(frm, text="Choose folder", command=choose).grid(row=1, column=2, padx=(8, 0), sticky="ew")

    opt = ttk.Frame(frm)
    opt.grid(row=2, column=0, columnspan=3, sticky="w", pady=8)
    ttk.Label(opt, text="Format").pack(side="left")
    fmt_box = ttk.Combobox(
        opt, textvariable=fmt_var,
        values=["Best video", "4K (2160p)", "1440p", "1080p", "720p", "480p", "Audio only (mp3)"],
        width=18, state="readonly",
    )
    fmt_box.pack(side="left", padx=(8, 16))
    fmt_box.bind("<<ComboboxSelected>>", lambda e: save_setting("ytdlp_fmt", fmt_var.get()))

    ttk.Label(opt, text="Save as").pack(side="left")
    container_var = tk.StringVar(value=_cfg.get("ytdlp_container") or "MKV")
    cont_box = ttk.Combobox(opt, textvariable=container_var,
                            values=["MKV", "MP4"], width=7, state="readonly")
    cont_box.pack(side="left", padx=(8, 16))

    def on_container(*_a) -> None:
        save_setting("ytdlp_container", container_var.get())

    cont_box.bind("<<ComboboxSelected>>", on_container)

    subs_var = tk.BooleanVar(value=bool(_cfg.get("ytdlp_subs")))

    def on_subs() -> None:
        save_setting("ytdlp_subs", subs_var.get())

    ttk.Checkbutton(opt, text="Subtitles", variable=subs_var, command=on_subs).pack(side="left", padx=(0, 16))

    ytdlp_ok = find_ytdlp() is not None
    ffmpeg_ok = find_ffmpeg() is not None
    tools_var = tk.StringVar(value=f"yt-dlp: {'ok' if ytdlp_ok else 'missing'}   ffmpeg: {'ok' if ffmpeg_ok else 'missing'}")
    ttk.Label(opt, textvariable=tools_var).pack(side="left")

    tmpl_row = ttk.Frame(frm)
    tmpl_row.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(0, 4))
    ttk.Label(tmpl_row, text="Folder template").pack(side="left")
    tmpl_var = tk.StringVar(value=_cfg.get("ytdlp_template") or "")
    tmpl_entry = ttk.Entry(tmpl_row, textvariable=tmpl_var)
    tmpl_entry.pack(side="left", fill="x", expand=True, padx=(8, 0))
    ttk.Label(tmpl_row, text="e.g. %(uploader)s / leave empty for flat",
              foreground=T("disabled"), font=("Segoe UI", 9)).pack(side="left", padx=(8, 0))

    def on_template(*_args) -> None:
        save_setting("ytdlp_template", tmpl_var.get().strip())

    tmpl_var.trace_add("write", on_template)

    buttons = ttk.Frame(frm)
    buttons.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(6, 2))

    log_host = ttk.Frame(frm)
    log = tk.Text(log_host, height=7, bg=T("log"), fg=T("log_fg"), insertbackground=T("fg"),
                  font=("Consolas", 10), relief="flat", wrap="word")
    log_host.grid(row=5, column=0, columnspan=3, sticky="nsew", pady=8)
    log_host.rowconfigure(0, weight=1)
    log_host.columnconfigure(0, weight=1)
    log.grid(row=0, column=0, sticky="nsew")
    frm.rowconfigure(5, weight=1)
    make_block_resizable(log_host)
    bar = ttk.Progressbar(frm, mode="determinate", maximum=100)
    _vista_bar(bar)
    bar.grid(row=6, column=0, columnspan=3, sticky="ew")
    ttk.Label(frm, textvariable=status_var).grid(row=7, column=0, columnspan=3, sticky="w")

    def write(text: str) -> None:
        log.insert("end", text + "\n")
        log.see("end")

    def install_tools() -> None:
        status_var.set("Installing yt-dlp and ffmpeg...")
        log.delete("1.0", "end")

        def work() -> None:
            ok, msg = install_ytdlp_ffmpeg(lambda m: root.after(0, lambda m=m: write(m)))
            def done() -> None:
                status_var.set("Tools ready" if ok else f"Install failed: {msg}")
                y = "ok" if find_ytdlp() else "missing"
                f = "ok" if find_ffmpeg() else "missing"
                tools_var.set(f"yt-dlp: {y}   ffmpeg: {f}")
            root.after(0, done)

        mk_thread(work).start()

    def _run_cmds(cmds: list[list[str]], label: str) -> None:
        """Run one or more yt-dlp commands in order, streaming output to the log."""
        log.delete("1.0", "end")
        for c in cmds:
            write(" ".join(c))
        status_var.set("Downloading...")
        state["cancel"] = False
        set_tab_status("yt-dlp", "busy")
        job_start("yt-dlp", "video download")
        bar.configure(mode="indeterminate")
        bar.start(12)

        def bar_stop() -> None:
            try:
                bar.stop()
            except Exception:  # noqa: BLE001
                pass
            bar.configure(mode="determinate", value=0)

        def work() -> None:
            try:
                for cmd in cmds:
                    if state["cancel"]:
                        break
                    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
                    state["proc"] = proc
                    for line in proc.stdout or []:
                        if state["cancel"]:
                            proc.terminate()
                            break
                        root.after(0, lambda l=line.rstrip(): write(l))
                    proc.wait()
                    state["proc"] = None
                if state["cancel"]:
                    set_tab_status("yt-dlp", "idle")
                    root.after(0, lambda: (status_var.set("Stopped"), bar_stop()))
                else:
                    set_tab_status("yt-dlp", "ok")
                    toast(f"{label} complete", "ok")
                    session_note(True)
                    root.after(0, lambda: (status_var.set("Done"), bar_stop()))
            except Exception as exc:  # noqa: BLE001
                set_tab_status("yt-dlp", "fail")
                root.after(0, lambda: (write(str(exc)), status_var.set("Failed"), bar_stop()))

        mk_thread(work).start()

    def _cmd_for(url: str) -> list[str]:
        fmt = fmt_var.get()
        save_setting("ytdlp_fmt", fmt)
        save_setting("ytdlp_container", container_var.get())
        template = tmpl_var.get().strip() or "%(title).80s"
        return ytdlp_download(ytdlp, find_ffmpeg(), out, fmt, subs_var.get(), template, url,
                              container=container_var.get())

    def run_download() -> None:
        url = url_var.get().strip()
        if not url:
            messagebox.showinfo("Link", "Paste a YouTube, X, or Facebook link.")
            return
        folder = path_var.get().strip()
        if not folder:
            messagebox.showinfo("Folder", "Choose a folder first.")
            choose()
            return
        ytdlp = find_ytdlp()
        if not ytdlp:
            messagebox.showinfo("Missing", "yt-dlp not found. Click Install tools first.")
            return
        out = Path(folder)
        out.mkdir(parents=True, exist_ok=True)
        path_file.write_text(str(out), encoding="utf-8")
        nonlocal _last_ctx
        _last_ctx = (ytdlp, out)
        add_link(url, "download", "youtube", expiry_days=0, note="yt-dlp")

        if ytdlp_is_playlist(url):
            status_var.set("Listing playlist...")
            log.delete("1.0", "end")

            def list_work() -> None:
                titles = ytdlp_list_titles(ytdlp, url)
                if titles:
                    root.after(0, lambda: pick_entries(titles, url))
                else:
                    root.after(0, lambda: _run_cmds([_cmd_for(url)], "Download"))

            mk_thread(list_work).start()
            return
        _run_cmds([_cmd_for(url)], "Download")

    _last_ctx: tuple | None = None

    def pick_entries(titles: list[str], url: str) -> None:
        """Playlist picker: tick the videos you want, download the rest."""
        ytdlp, out = _last_ctx or (find_ytdlp(), Path(path_var.get().strip() or "."))
        if not ytdlp:
            messagebox.showinfo("Missing", "yt-dlp not found. Click Install tools first.")
            return
        win = tk.Toplevel(root)
        win.title("Pick videos")
        win.geometry("720x520")
        win.configure(bg=T("bg"))
        box = ttk.Frame(win, padding=10)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text=f"{len(titles)} videos. Untick anything you do not want.").pack(anchor="w")
        cv = tk.Canvas(box, bg=T("bg"), highlightthickness=0)
        sb = ttk.Scrollbar(box, orient="vertical", command=cv.yview)
        inner = ttk.Frame(cv)
        inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.create_window((0, 0), window=inner, anchor="nw")
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True, pady=8)
        sb.pack(side="right", fill="y", pady=8)
        vars_by_idx: dict[int, tk.BooleanVar] = {}
        for i, title in enumerate(titles):
            var = tk.BooleanVar(value=True)
            vars_by_idx[i] = var
            ttk.Checkbutton(inner, variable=var).grid(row=i, column=0, sticky="w")
            ttk.Label(inner, text=f"{i + 1}. {title}").grid(row=i, column=1, sticky="w")

        def all_on() -> None:
            for var in vars_by_idx.values():
                var.set(True)

        def all_off() -> None:
            for var in vars_by_idx.values():
                var.set(False)

        def invert() -> None:
            for var in vars_by_idx.values():
                var.set(not var.get())

        def go() -> None:
            idxs = sorted(i for i, var in vars_by_idx.items() if var.get())
            win.destroy()
            if not idxs:
                messagebox.showinfo("Nothing selected", "No videos were ticked.")
                return
            # --download-archive keeps re-runs from re-downloading what is already there
            archive = out / ".yt-dlp_archive.txt"
            cmds = []
            for i in idxs:
                cmd = ytdlp_download(ytdlp, find_ffmpeg(), out, fmt_var.get(), subs_var.get(),
                                     tmpl_var.get().strip() or "%(title).80s", url,
                                     container=container_var.get())
                cmd += ["--download-archive", str(archive), "--playlist-items", str(i + 1)]
                cmds.append(cmd)
            _run_cmds(cmds, f"{len(idxs)} video(s)")

        btns = ttk.Frame(box)
        btns.pack(anchor="w", pady=(8, 0))
        ttk.Button(btns, text="All", command=all_on).pack(side="left")
        ttk.Button(btns, text="None", command=all_off).pack(side="left", padx=6)
        ttk.Button(btns, text="Invert", command=invert).pack(side="left", padx=6)
        ttk.Button(btns, text="Download selected", command=go).pack(side="left", padx=(16, 0))

    def stop() -> None:
        state["cancel"] = True
        if state["proc"]:
            try:
                state["proc"].terminate()
            except Exception:
                pass
        status_var.set("Stopping...")

    def list_formats() -> None:
        """Show the formats yt-dlp offers for the pasted link (-F)."""
        url = url_var.get().strip()
        if not url:
            messagebox.showinfo("Link", "Paste a link first.")
            return
        ytdlp = find_ytdlp()
        if not ytdlp:
            messagebox.showinfo("Missing", "yt-dlp not found. Click Install tools first.")
            return
        log.delete("1.0", "end")
        status_var.set("Listing formats...")
        ffmpeg = find_ffmpeg()
        cmd = [ytdlp, "-F", url]
        if ffmpeg:
            cmd += ["--ffmpeg-location", str(Path(ffmpeg).parent)]

        def work() -> None:
            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
                state["proc"] = proc
                for line in proc.stdout or []:
                    root.after(0, lambda l=line.rstrip(): write(l))
                proc.wait()
                root.after(0, lambda: status_var.set("Formats listed" if proc.returncode == 0 else "Failed"))
            except Exception as exc:  # noqa: BLE001
                root.after(0, lambda: (write(str(exc)), status_var.set("Failed")))

        mk_thread(work).start()

    ttk.Button(buttons, text="Download", style="Accent.TButton", command=run_download).pack(side="left")
    ttk.Button(buttons, text="List formats", command=list_formats).pack(side="left", padx=8)
    ttk.Button(buttons, text="Stop", command=stop).pack(side="left", padx=8)
    ttk.Button(buttons, text="Install tools", command=install_tools).pack(side="left", padx=8)
    ttk.Button(buttons, text="Open folder", command=lambda: open_path(path_var.get().strip())).pack(side="right")
    write("YouTube, X, and Facebook. Video exports as .mkv. Install tools once, then paste a link.")
    def recheck() -> None:
        y = "ok" if find_ytdlp() else "missing"
        f = "ok" if find_ffmpeg() else "missing"
        tools_var.set(f"yt-dlp: {y}   ffmpeg: {f}")
        if y == "missing" or f == "missing":
            write("yt-dlp or ffmpeg is missing. Click Install tools.")
    root.after(500, recheck)


# --- resume scan (#3): find interrupted downloads anywhere on disk -------------

def _find_part_states(root: Path, cap: int = 3000) -> list[Path]:
    found: list[Path] = []
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            if f.endswith(".part.json"):
                found.append(Path(dirpath) / f)
                if len(found) >= cap:
                    return found
    return found


def _part_done_pct(meta: dict) -> float:
    """Rough completion from the per-segment position list (min = bottleneck)."""
    size = int(meta.get("size") or 0)
    pos = meta.get("pos") or []
    if size <= 0 or not isinstance(pos, list) or not pos:
        return 0.0
    try:
        return max(0.0, min(1.0, min(int(p) for p in pos) / size))
    except (TypeError, ValueError):
        return 0.0


def resume_scan_dialog(parent) -> None:
    """Scan a folder tree for .part.json state files and offer to resume them."""
    import tkinter as tk
    from tkinter import ttk, filedialog

    start = str(load_settings().get("ti_folder") or APP_DIR)
    folder = filedialog.askdirectory(
        title="Scan for interrupted downloads (.part.json files)",
        initialdir=start if Path(start).is_dir() else str(APP_DIR),
        parent=parent,
    )
    if not folder:
        return

    jobs = []  # dicts: state, dest, size, pct, resumable, note
    for sp in _find_part_states(Path(folder)):
        dest = sp.with_name(sp.name[: -len(".part.json")])
        try:
            meta = json.loads(sp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            jobs.append({"state": sp, "dest": dest, "size": 0, "pct": 0.0,
                         "resumable": False, "note": "unreadable state file"})
            continue
        resumable = bool(meta.get("handle")) and (meta.get("xh") or meta.get("mega"))
        jobs.append({"state": sp, "dest": dest, "size": int(meta.get("size") or 0),
                     "pct": _part_done_pct(meta), "resumable": resumable,
                     "note": "" if resumable else "old format - no source info"})

    win = tk.Toplevel(parent)
    win.title("Resume scan")
    win.geometry("860x460")
    win.configure(bg=T("bg"))
    box = ttk.Frame(win, padding=10)
    box.pack(fill="both", expand=True)
    n_ok = sum(1 for j in jobs if j["resumable"])
    ttk.Label(
        box,
        text=f"Found {len(jobs)} interrupted download(s) under {folder} - "
             f"{n_ok} resumable. Resume continues each file from where it stopped.",
    ).pack(anchor="w", pady=(0, 8))

    cols = ("file", "size", "done", "status")
    tree = ttk.Treeview(box, columns=cols, show="headings", height=14)
    for c, w, txt in (("file", 420, "File"), ("size", 90, "Size"),
                      ("done", 70, "Done"), ("status", 200, "Status")):
        tree.heading(c, text=txt)
        tree.column(c, width=w, anchor="w")
    configure_tree_tags(tree)
    tree.pack(fill="both", expand=True)
    for i, j in enumerate(jobs):
        tree.insert("", "end", iid=str(i), values=(
            str(j["dest"]), _fmt(j["size"]), f"{j['pct'] * 100:.0f}%", j["note"] or "resumable",
        ), tags=("even" if i % 2 else "odd",))
    configure_tree_tags(tree)

    log = tk.Text(box, height=6, background=T("log"), foreground=T("log_fg"),
                  relief="flat", font=("Consolas", 9))
    log.pack(fill="x", pady=(8, 0))

    state = {"cancel": threading.Event(), "thread": None}

    def write(line: str) -> None:
        log.insert("end", line + "\n")
        log.see("end")

    bar = ttk.Progressbar(box, mode="determinate")
    _vista_bar(bar)
    bar.pack(fill="x", pady=(8, 0))

    def run() -> None:
        resumable = [j for j in jobs if j["resumable"]]
        total = sum(j["size"] for j in resumable) or 1
        prog = Progress(total)
        done_bytes = 0
        fails = 0
        for j in resumable:
            if state["cancel"].is_set():
                break
            sp, dest = j["state"], j["dest"]
            try:
                meta = json.loads(sp.read_text(encoding="utf-8"))
                item = {
                    "h": meta["handle"], "name": meta.get("name") or dest.name,
                    "size": int(meta.get("size") or 0), "key": meta["key"],
                    "mega": bool(meta.get("mega")), "rel": Path(meta.get("rel") or dest.name),
                }
                write(f"[resume] {dest.name} ({_fmt(j['size'])})")
                status = download_one(meta.get("xh", "") or "", item, dest, 2,
                                      1024 * 1024, prog, state["cancel"])
                if status == "ok":
                    done_bytes += int(meta.get("size") or 0)
                    session_note(True, item["size"])
                    write(f"[ok] {dest}")
                else:
                    write(f"[skip] {dest} (already complete)")
            except Cancelled:
                break
            except Exception as exc:  # noqa: BLE001
                fails += 1
                session_note(False)
                write(f"[fail] {dest}: {exc}")
            bar["value"] = 100.0 * min(total, done_bytes + j["size"] * 0) / total
        toast(f"Resume scan done: {len(resumable) - fails} resumed, {fails} failed"
              if fails else "Resume scan done - all interrupted files completed",
              "fail" if fails else "ok")
        write("Done.")

    def start_resume() -> None:
        if not any(j["resumable"] for j in jobs):
            return
        state["cancel"] = threading.Event()
        state["thread"] = threading.Thread(target=guarded(run), daemon=True)
        state["thread"].start()

    def delete_states() -> None:
        n = 0
        for j in jobs:
            try:
                j["state"].unlink(missing_ok=True)
                part = j["dest"].with_name(j["dest"].name + ".part")
                part.unlink(missing_ok=True)
                n += 1
            except OSError:
                pass
        write(f"Deleted {n} state file(s) and their .part files.")

    btns = ttk.Frame(box)
    btns.pack(fill="x", pady=(8, 0))
    ttk.Button(btns, text="Resume all found", command=start_resume).pack(side="left")
    ttk.Button(btns, text="Delete state files", command=delete_states).pack(side="left", padx=8)
    ttk.Button(btns, text="Close", command=win.destroy).pack(side="right")


# --- batch rename (#12): pattern + find/replace with live preview ---------------

_RE_BAD = re.compile(r'[\\/:*?"<>|]')


def _safe_filename(name: str) -> str:
    return _RE_BAD.sub("_", name).strip().rstrip(".") or "file"


def batch_rename_dialog(parent) -> None:
    import tkinter as tk
    from tkinter import ttk, filedialog

    start = str(load_settings().get("ti_folder") or APP_DIR)
    folder = filedialog.askdirectory(title="Folder to rename files in",
                                     initialdir=start if Path(start).is_dir() else str(APP_DIR),
                                     parent=parent)
    if not folder:
        return
    root_dir = Path(folder)

    win = tk.Toplevel(parent)
    win.title("Batch rename")
    win.geometry("900x520")
    win.configure(bg=T("bg"))
    box = ttk.Frame(win, padding=10)
    box.pack(fill="both", expand=True)

    sub_var = tk.BooleanVar(value=False)
    ttk.Checkbutton(box, text="include subfolders", variable=sub_var).grid(row=0, column=4, sticky="w")

    ttk.Label(box, text="Pattern").grid(row=1, column=0, sticky="w")
    pat_var = tk.StringVar(value="{name}")
    ttk.Entry(box, textvariable=pat_var, width=34).grid(row=1, column=1, columnspan=2, sticky="ew", padx=4)
    ttk.Label(box, text="Find").grid(row=1, column=3, sticky="e")
    find_var = tk.StringVar(value="")
    ttk.Entry(box, textvariable=find_var, width=18).grid(row=1, column=4, sticky="w", padx=4)
    ttk.Label(box, text="Replace with").grid(row=2, column=3, sticky="e")
    repl_var = tk.StringVar(value="")
    ttk.Entry(box, textvariable=repl_var, width=18).grid(row=2, column=4, sticky="w", padx=4)
    ttk.Label(
        box, foreground=T("disabled"), font=("Segoe UI", 9),
        text="Tokens: {name} {ext} {n} {show} {date}   -   {show} = its folder name, {date} = file date",
    ).grid(row=3, column=0, columnspan=5, sticky="w", pady=(2, 6))

    cols = ("old", "new")
    tree = ttk.Treeview(box, columns=cols, show="headings", height=16)
    tree.heading("old", text="Current name")
    tree.heading("new", text="New name")
    tree.column("old", width=420, anchor="w")
    tree.column("new", width=420, anchor="w")
    tree.grid(row=4, column=0, columnspan=5, sticky="nsew")
    box.rowconfigure(4, weight=1)
    box.columnconfigure(1, weight=1)
    sb = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    sb.grid(row=4, column=5, sticky="ns")

    status_var = tk.StringVar(value="")
    ttk.Label(box, textvariable=status_var, foreground=T("disabled")).grid(
        row=5, column=0, columnspan=5, sticky="w", pady=(6, 0))

    files: list[Path] = []

    def scan() -> None:
        files.clear()
        if sub_var.get():
            files.extend(sorted(p for p in root_dir.rglob("*") if p.is_file()))
        else:
            files.extend(sorted(p for p in root_dir.iterdir() if p.is_file()))

    def preview(*_args) -> None:
        scan()
        tree.delete(*tree.get_children())
        pat, find, repl = pat_var.get(), find_var.get(), repl_var.get()
        n = 0
        for i, f in enumerate(files, 1):
            n += 1
            new = pat
            new = new.replace("{name}", f.stem).replace("{ext}", f.suffix)
            new = new.replace("{n}", str(n)).replace("{show}", f.parent.name)
            try:
                new = new.replace("{date}", time.strftime("%Y-%m-%d", time.localtime(f.stat().st_mtime)))
            except OSError:
                new = new.replace("{date}", "")
            if find:
                new = new.replace(find, repl)
            new = _safe_filename(new)
            if not new.lower().endswith(f.suffix.lower()) and f.suffix:
                new += f.suffix
            tree.insert("", "end", iid=str(i - 1), values=(f.name, new),
                        tags=("even" if i % 2 else "odd",))
        status_var.set(f"{len(files)} file(s). Nothing is renamed until you press Apply.")

    def apply() -> None:
        renamed = skipped = 0
        for i, f in enumerate(files):
            item = tree.item(str(i))
            if not item.get("values"):
                continue
            new = str(item["values"][1])
            if new == f.name:
                skipped += 1
                continue
            target = f.with_name(new)
            k = 2
            while target.exists():
                target = f.with_name(f"{f.stem} ({k}){f.suffix}")
                k += 1
            try:
                f.rename(target)
                renamed += 1
            except OSError as exc:
                status_var.set(f"Stop: {f}: {exc}")
                return
        status_var.set(f"Renamed {renamed} file(s), {skipped} unchanged.")
        preview()

    for var in (pat_var, find_var, repl_var):
        var.trace_add("write", preview)
    sub_var.trace_add("write", preview)
    ttk.Button(box, text="Apply renames", command=apply).grid(row=5, column=4, sticky="e", pady=(6, 0))
    ttk.Button(box, text="Close", command=win.destroy).grid(row=0, column=5, sticky="e")
    preview()


# --- .suqp link packs (#8): portable bundles of selected links -----------------

def _suqp_payload(links: list[dict], note: str) -> dict:
    return {
        "type": "suqp",
        "version": 1,
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "note": note,
        "count": len(links),
        "links": [
            {k: it.get(k, "") for k in
             ("url", "kind", "service", "title", "size", "created",
              "expiry_days", "note", "downloaded")}
            for it in links
        ],
    }


def export_suqp(parent, urls: list[str]) -> str:
    """Pack the given links (matched by URL) into a .suqp zip. Returns path or ''."""
    import zipfile
    from tkinter import filedialog, simpledialog

    by_url = {it.get("url"): it for it in load_links()}
    links = [by_url[u] for u in urls if u in by_url]
    if not links:
        toast("Nothing selected to pack", "fail")
        return ""
    default = re.sub(r'[^\w-]', "_", (links[0].get("title") or "suq_pack"))[:40]
    path = filedialog.asksaveasfilename(
        title="Save link pack (.suqp)",
        defaultextension=".suqp",
        filetypes=[("SuQ packs", "*.suqp"), ("All files", "*.*")],
        initialfile=default or "suq_pack",
        parent=parent,
    )
    if not path:
        return ""
    note = simpledialog.askstring(
        "Pack note", "Note for this pack (optional):", parent=parent) or ""
    payload = _suqp_payload(links, note)
    try:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("pack.json", json.dumps(payload, indent=2))
    except OSError as exc:
        toast(f"Could not save pack: {exc}", "fail")
        return ""
    toast(f"Packed {len(links)} link(s) into {Path(path).name}", "ok")
    return path


def read_suqp(path: str) -> dict | None:
    """Parse a .suqp file. Returns the payload dict, or None if invalid."""
    import zipfile
    try:
        with zipfile.ZipFile(path) as zf:
            data = json.loads(zf.read("pack.json").decode("utf-8"))
        if data.get("type") == "suqp" and isinstance(data.get("links"), list):
            return data
    except Exception:
        pass
    return None


def import_suqp(parent) -> None:
    """Pick a .suqp pack, preview it, then merge into the index (duplicates skipped)."""
    import tkinter as tk
    from tkinter import ttk, filedialog

    path = filedialog.askopenfilename(
        title="Open link pack (.suqp)",
        filetypes=[("SuQ packs", "*.suqp"), ("All files", "*.*")],
        parent=parent,
    )
    if not path:
        return
    data = read_suqp(path)
    if data is None:
        toast("That file is not a valid .suqp pack", "fail")
        return

    links = data.get("links") or []
    existing = {it.get("url") for it in load_links()}
    fresh = [it for it in links if it.get("url") not in existing]

    win = tk.Toplevel(parent)
    win.title("Import pack")
    win.geometry("720x480")
    win.configure(bg=T("bg"))
    box = ttk.Frame(win, padding=10)
    box.pack(fill="both", expand=True)
    note = (data.get("note") or "").strip()
    head = (f"{Path(path).name} - {len(links)} link(s), created {str(data.get('created', ''))[:10]}"
            + (f"\nnote: {note}" if note else "")
            + f"\n{len(fresh)} new, {len(links) - len(fresh)} already in the index (will be skipped)")
    ttk.Label(box, text=head).pack(anchor="w", pady=(0, 8))

    cols = ("kind", "service", "title", "size")
    tree = ttk.Treeview(box, columns=cols, show="headings", height=14)
    for c, w, txt in (("kind", 70, "Kind"), ("service", 90, "Service"),
                      ("title", 300, "Title"), ("size", 90, "Size")):
        tree.heading(c, text=txt)
        tree.column(c, width=w, anchor="w")
    configure_tree_tags(tree)
    tree.pack(fill="both", expand=True)
    for i, it in enumerate(fresh):
        size = it.get("size") or 0
        tree.insert("", "end", values=(
            it.get("kind", ""), it.get("service", ""),
            (it.get("title") or it.get("url", ""))[:60],
            _fmt(size) if size else "",
        ), tags=("even" if i % 2 else "odd",))
    configure_tree_tags(tree)

    status_var = tk.StringVar(value=f"{len(fresh)} link(s) ready to import.")

    def do_import() -> None:
        for it in fresh:
            add_link(
                it.get("url", ""), it.get("kind", "download"),
                it.get("service", ""), created=it.get("created") or None,
                expiry_days=int(it.get("expiry_days") or 90),
                title=it.get("title", ""), note=it.get("note", ""),
                size=int(it.get("size") or 0),
                downloaded=bool(it.get("downloaded")),
            )
        skipped = len(links) - len(fresh)
        toast(f"Imported {len(fresh)} link(s)" + (f", {skipped} duplicate(s) skipped" if skipped else ""), "ok")
        win.destroy()
        # tell the Links tab to redraw
        try:
            parent.event_generate("<<LinksChanged>>")
        except Exception:
            pass

    row = ttk.Frame(box)
    row.pack(fill="x", pady=(8, 0))
    ttk.Label(row, textvariable=status_var, foreground=T("disabled")).pack(side="left")
    ttk.Button(row, text="Import", command=do_import).pack(side="right")
    ttk.Button(row, text="Cancel", command=win.destroy).pack(side="right", padx=8)


# --- plex metadata writer (Rename tab: show builder + cleanup) -----------------

# MKVToolNix lookup: mkvpropedit edits metadata in place without re-encoding.
def find_mkvpropedit() -> str | None:
    import shutil
    exe = "mkvpropedit.exe" if os.name == "nt" else "mkvpropedit"
    memo = APP_DIR / ".mkvtoolnix_path.txt"
    if memo.exists():
        d = Path(memo.read_text(encoding="utf-8").strip())
        if (d / exe).exists():
            return str(d / exe)
    for env in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        v = os.environ.get(env)
        if not v:
            continue
        d = Path(v) / "MKVToolNix"
        if (d / exe).exists():
            try:
                memo.write_text(str(d), encoding="utf-8")
            except OSError:
                pass
            return str(d / exe)
    td = tools_dir()
    if (td / exe).exists():
        return str(td / exe)
    found = shutil.which("mkvpropedit")
    return found


# compact language map for track-name guessing:
# keyword -> (ietf code, display name)
PLEX_LANGS = [
    (("english", "eng", "dub"), "en", "English"),
    (("japanese", "jpn"), "ja", "Japanese"),
    (("spanish", "esp", "latino"), "es", "Spanish"),
    (("french", "vfq", "vostfr"), "fr", "French"),
    (("german", "dee"), "de", "German"),
    (("italian", "ita"), "it", "Italian"),
    (("portuguese", "por"), "pt", "Portuguese"),
    (("russian", "rus"), "ru", "Russian"),
    (("chinese", "mandarin", "zh"), "zh", "Chinese"),
    (("korean", "kor"), "ko", "Korean"),
    (("hindi", "hin"), "hi", "Hindi"),
    (("arabic", "ara"), "ar", "Arabic"),
    (("polish", "lektor", "pol"), "pl", "Polish"),
    (("dutch", "dut"), "nl", "Dutch"),
    (("turkish", "tur"), "tr", "Turkish"),
    (("thai", "tha"), "th", "Thai"),
    (("vietnamese", "vie"), "vi", "Vietnamese"),
    (("ukrainian", "ukr"), "uk", "Ukrainian"),
    (("swedish", "swe"), "sv", "Swedish"),
    (("norwegian", "nor"), "nb", "Norwegian"),
    (("danish", "dan"), "da", "Danish"),
    (("finnish", "fin"), "fi", "Finnish"),
    (("czech", "cze", "ces"), "cs", "Czech"),
    (("hebrew", "heb"), "he", "Hebrew"),
    (("greek", "gre", "ell"), "el", "Greek"),
]
PLEX_LANG_TYPOS = {"englsih": "english", "engish": "english", "enlgish": "english",
                   "engilsh": "english", "englsh": "english", "englishh": "english",
                   "japnese": "japanese", "japaneese": "japanese", "japenese": "japanese",
                   "japansese": "japanese", "japanse": "japanese"}


def plex_guess_lang(name: str, ietf: str, lang: str) -> str:
    """Best-guess IETF language code for a track, or "" when unclear.
    Typo-tolerant name check first, then the existing tags."""
    import re as _re
    n = (name or "").lower()
    for bad, good in PLEX_LANG_TYPOS.items():
        n = _re.sub(rf"(?i)\b{bad}\b", good, n)
    for keys, code, _disp in PLEX_LANGS:
        if any(_re.search(rf"\b{key}\b", n) for key in keys):
            return code
    for raw in (ietf, lang):
        part = (raw or "").lower().split("-")[0]
        if part in ("", "und", "unk", "none", "mul"):
            continue
        for keys, code, _disp in PLEX_LANGS:
            if part == code or part in keys:
                return code
    return ""


def plex_write_mkv_metadata(path: Path, title: str, fix_langs: bool) -> tuple[bool, str]:
    """Write the internal MKV title (and optionally fill missing language
    tags) with mkvpropedit. In-place, no re-encode. Returns (ok, message)."""
    import json as _json
    import subprocess
    edit = find_mkvpropedit()
    if not edit:
        return False, "MKVToolNix not found"
    args = [edit, str(path)]
    if title:
        args += ["--edit", "info", "--set", f"title={title}"]
    if fix_langs:
        merge = Path(edit).parent / ("mkvmerge.exe" if os.name == "nt" else "mkvmerge")
        if merge.exists():
            try:
                proc = subprocess.run([str(merge), "-J", str(path)],
                                      capture_output=True, text=True, timeout=120,
                                      encoding="utf-8", errors="replace")
                if proc.returncode == 0:
                    data = _json.loads(proc.stdout)
                    counts: dict[str, int] = {}
                    for row in data.get("tracks", []):
                        typ = row.get("type", "")
                        if typ not in ("audio", "subtitles"):
                            continue
                        props = row.get("properties", {}) or {}
                        counts[typ] = counts.get(typ, 0) + 1
                        key = typ[0].upper() + str(counts[typ])
                        cur = (props.get("language_ietf") or props.get("language") or "").lower()
                        if cur and not cur.startswith(("und", "unk", "none")):
                            continue  # already tagged - leave it alone
                        guess = plex_guess_lang(props.get("track_name", "") or "",
                                                props.get("language_ietf", "") or "",
                                                props.get("language", "") or "")
                        if guess:
                            args += ["--edit", f"track:{key}", "--set", f"language={guess}"]
            except Exception:  # noqa: BLE001 - language pass is best-effort
                pass
    if len(args) == 2:
        return True, "nothing to write"
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=120,
                              encoding="utf-8", errors="replace")
        if proc.returncode == 0:
            return True, "ok"
        return False, (proc.stderr or proc.stdout or "").strip()[-200:]
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:200]


# --- TMDB episode metadata (Rename tab: show builder) --------------------------
#
# Free TMDB account + API key: https://www.themoviedb.org/settings/api
# The key is stored in settings.json next to this tool and only ever sent to
# api.themoviedb.org.
#
# Plex (as a Jellyfin-style "personal media" setup) reads embedded tags from
# the files themselves when the library agent is set to NFO or when tags are
# embedded. The tags written here (show title, episode name, SxxExx, TMDB
# ids, overview) are what Jellyfin/Plex pick up for metadata refresh.

TMDB_API = "https://api.themoviedb.org/3"


def tmdb_get(path: str, params: dict, timeout: int = 15) -> dict:
    """One GET against the TMDB API. Accepts BOTH credential formats:
    - v3 API key (32-char hex): sent as the api_key query parameter
    - v4 read access token (JWT, starts with 'eyJ'): sent as a Bearer header
    Returns the parsed JSON dict; raises on transport/HTTP errors."""
    import urllib.parse
    key = params.pop("api_key", "") or ""
    qs = urllib.parse.urlencode(params)
    url = f"{TMDB_API}{path}"
    if qs:
        url += f"?{qs}"
    headers = {
        "User-Agent": UA,
        "Accept": "application/json",
    }
    if key.startswith("eyJ"):
        # v4 read access token -> Bearer auth
        headers["Authorization"] = f"Bearer {key}"
    elif key:
        sep = "&" if "?" in url else "?"
        url += f"{sep}api_key={urllib.parse.quote(key)}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def tmdb_search_show(api_key: str, name: str, year: int | None = None) -> list[dict]:
    """Search TV shows by name (optional first-air-year hint)."""
    params = {"query": name, "include_adult": "false", "language": "en-US"}
    if year:
        params["first_air_date_year"] = str(year)
    data = tmdb_get("/search/tv", params | {"api_key": api_key})
    return data.get("results") or []


def tmdb_season_episodes(api_key: str, tv_id: int, season: int) -> list[dict]:
    """All episode entries for one season, in air order."""
    data = tmdb_get(f"/tv/{tv_id}/season/{season}", {}, {"api_key": api_key})
    return data.get("episodes") or []


def tmdb_show_info(api_key: str, tv_id: int) -> dict:
    data = tmdb_get(f"/tv/{tv_id}", {}, {"api_key": api_key})
    return data or {}


def _tmdb_match_by_title(by_num: dict[int, dict], stem: str) -> dict | None:
    """Last-resort episode match: when the parsed episode number has no entry
    (file numbering can differ from TMDB), try matching the episode title text
    found in the stem against season episode names."""
    s = re.sub(r"\s+", " ", stem.replace(".", " ").replace("_", " ")).lower()
    # title text usually sits after the SxxExx token: "Show - S01E02 - Title"
    tail = re.split(r"(?<![A-Za-z0-9])S\d{1,2}\s*E\s*\d{1,3}(?!\d)", s)
    title = (tail[-1] if len(tail) > 1 else s).strip(" -\u2013\u2014.,")
    title = re.sub(r"\b(1080|720|2160)p?\b|\bweb(-| )?dl\b|\bx26[45]\b|\baac\b",
                   "", title).strip(" -\u2013\u2014.,")
    if len(title) < 3:
        return None
    for entry in by_num.values():
        name = (entry.get("name") or "").lower().strip()
        if name and (name == title or name in title or title in name):
            return entry
    return None


def plex_parse_episode(stem: str) -> tuple[str, int, int, int | None] | None:
    """Extract (show, season, episode, optional year) from a file or folder
    name. Handles the shapes downloads and this tool's own output use:
      'Kill.Tony.S01E02.1080p.WEB'        -> ('Kill Tony', 1, 2, None)
      'Show - S01E02 - Ep Title'          -> ('Show', 1, 2, None)
      'Show 1x02'                         -> ('Show', 1, 2, None)
      'Show Name 2023 S02E05'             -> ('Show Name', 2, 5, 2023)
    Returns None when no episode token is present."""
    s = re.sub(r"\s+", " ", stem.replace(".", " ").replace("_", " ")).strip()
    m = (re.search(r"(?<![A-Za-z0-9])S(\d{1,2})\s*E\s*(\d{1,3})(?!\d)", s, re.I)
         or re.search(r"(?<![A-Za-z0-9])(\d{1,2})\s*[xX]\s*(\d{1,3})(?!\d)", s))
    if not m:
        return None
    season = int(m.group(1))
    episode = int(m.group(2))
    # season 0 is valid: specials are numbered S00Exx
    if not (0 <= season <= 99 and 1 <= episode <= 999):
        return None
    before = s[:m.start()].strip(" -\u2013\u2014.,")
    year = None
    ym = re.search(r"\b((?:19|20)\d{2})\b\s*$", before)
    if ym:
        year = int(ym.group(1))
        before = before[:ym.start()].strip(" -\u2013\u2014.,")
    show = plex_clean_name(before)
    if not show or show.lower() == stem.lower():
        return None
    return show, season, episode, year


def _tmdb_pick_show(parent, hits: list[dict]):
    """Ask the user which TMDB result is the right show. Returns the chosen
    result dict, or None if cancelled. Multiple matches are common (remakes,
    foreign versions), so this beats guessing."""
    import tkinter as tk
    from tkinter import ttk
    if len(hits) == 1:
        return hits[0]
    win = tk.Toplevel(parent)
    win.title("Which show?")
    win.configure(bg=T("bg"))
    win.transient(parent)
    win.grab_set()
    win.geometry("520x360")
    ttk.Label(win, text="TMDB found several shows. Pick the right one:").pack(padx=12, pady=(12, 6), anchor="w")
    labels = []
    for h in hits[:40]:
        yr = (h.get("first_air_date") or "")[:4]
        orig = h.get("original_name") or ""
        label = f"{h.get('name')}" + (f" ({yr})" if yr else "")
        if orig and orig != h.get("name"):
            label += f"  -  {orig}"
        ov = (h.get("overview") or "").strip().replace("\n", " ")
        if ov:
            label += f"\n      {ov[:110]}{'...' if len(ov) > 110 else ''}"
        labels.append(label)
    var = tk.StringVar(value=labels[0])
    box = tk.Listbox(win, activestyle="none", height=8)
    for lb in labels:
        box.insert("end", lb.splitlines()[0])
    box.pack(fill="both", expand=True, padx=12, pady=6)
    box.selection_set(0)
    detail = tk.Text(win, height=4, wrap="word", bg=T("log"), fg=T("log_fg"),
                     relief="flat", font=("Segoe UI", 9))
    detail.pack(fill="x", padx=12, pady=(0, 8))

    def show_detail(_e=None) -> None:
        sel = box.curselection()
        detail.configure(state="normal")
        detail.delete("1.0", "end")
        if sel:
            detail.insert("end", labels[sel[0]])
        detail.configure(state="disabled")

    box.bind("<<ListboxSelect>>", show_detail)
    show_detail()
    result: dict | None = {"pick": None}

    def ok() -> None:
        sel = box.curselection()
        result["pick"] = hits[sel[0]] if sel else None
        win.destroy()

    btns = ttk.Frame(win)
    btns.pack(fill="x", padx=12, pady=(0, 12))
    ttk.Button(btns, text="Use this show", style="Accent.TButton", command=ok).pack(side="left")
    ttk.Button(btns, text="Cancel", command=win.destroy).pack(side="left", padx=8)
    parent.wait_window(win)
    return result["pick"]


def _tmdb_first_air_year(info: dict) -> int | None:
    d = (info or {}).get("first_air_date") or ""
    return int(d[:4]) if len(d) >= 4 and d[:4].isdigit() else None


def tmdb_episode_nfo_xml(payload: dict) -> str:
    """Build a Jellyfin/Plex <episode> NFO document from TMDB data."""
    from xml.sax.saxutils import escape

    def tag(name: str, value) -> str:
        value = "" if value is None else str(value).strip()
        return f"  <{name}>{escape(value)}</{name}>\n" if value else ""

    parts = ["<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>\n<episode>\n"]
    parts.append(tag("title", payload.get("name")))
    parts.append(tag("originaltitle", payload.get("original_name")))
    parts.append(tag("showtitle", payload.get("show_name")))
    parts.append(tag("season", payload.get("season")))
    parts.append(tag("episode", payload.get("episode")))
    parts.append(tag("plot", payload.get("overview")))
    parts.append(tag("premiered", payload.get("premiered")))
    parts.append(tag("runtime", payload.get("runtime")))
    rating = payload.get("rating")
    if rating:
        parts.append(f"  <rating>{rating}</rating>\n")
        parts.append("  <votes>" + str(payload.get("votes") or 0) + "</votes>\n")
    ep_id = payload.get("episode_id")
    if ep_id:
        parts.append(f'  <uniqueid type="tmdb" default="true">{ep_id}</uniqueid>\n')
        parts.append(f"  <id>tmdb-{ep_id}</id>\n")
    if payload.get("show_tvdb_id"):
        parts.append(f'  <tvdbid>{payload["show_tvdb_id"]}</tvdbid>\n')
    if payload.get("show_id"):
        parts.append(f'  <tmdbid>{payload["show_id"]}</tmdbid>\n')
    parts.append("</episode>\n")
    return "".join(parts)


def tmdb_show_nfo_xml(info: dict) -> str:
    """Build a <tvshow> NFO for the show folder (helps matchers lock on)."""
    from xml.sax.saxutils import escape

    def tag(name: str, value) -> str:
        value = "" if value is None else str(value).strip()
        return f"  <{name}>{escape(value)}</{name}>\n" if value else ""

    parts = ["<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>\n<tvshow>\n"]
    parts.append(tag("title", info.get("name")))
    parts.append(tag("originaltitle", info.get("original_name")))
    parts.append(tag("plot", info.get("overview")))
    parts.append(tag("premiered", info.get("first_air_date")))
    ids = info.get("external_ids") or {}
    if ids.get("tvdb_id"):
        parts.append(f'  <tvdbid>{ids["tvdb_id"]}</tvdbid>\n')
    if ids.get("imdb_id"):
        parts.append(f'  <imdbid>{ids["imdb_id"]}</imdbid>\n')
    if info.get("id"):
        parts.append(f'  <id>tmdb-{info["id"]}</id>\n')
        parts.append(f'  <tmdbid>{info["id"]}</tmdbid>\n')
    parts.append("</tvshow>\n")
    return "".join(parts)


def tmdb_write_episode_nfo(video: Path, payload: dict) -> tuple[bool, str]:
    """Write <video>.nfo beside the episode - the sidecar Plex/Jellyfin read
    for episode title, plot, air date and TMDB ids."""
    try:
        video.with_suffix(".nfo").write_text(tmdb_episode_nfo_xml(payload),
                                             encoding="utf-8")
        return True, "ok"
    except OSError as exc:
        return False, str(exc)[:200]


def tmdb_write_show_nfo(show_dir: Path, info: dict) -> tuple[bool, str]:
    """Write tvshow.nfo once per show folder."""
    target = show_dir / "tvshow.nfo"
    try:
        if target.exists():
            return True, "exists"
        target.write_text(tmdb_show_nfo_xml(info), encoding="utf-8")
        return True, "ok"
    except OSError as exc:
        return False, str(exc)[:200]


def build_rename(parent) -> None:
    """Dedicated Plex file-naming tab with two modes:
    - Clean up: scan a folder and rename files to Plex-friendly names.
    - Show builder: sort loose episode files into Show/Season XX/ layouts."""
    import tkinter as tk
    from tkinter import ttk

    nb = ttk.Notebook(parent)
    nb.pack(fill="both", expand=True, padx=6, pady=6)
    clean_fr = ttk.Frame(nb, padding=8)
    show_fr = ttk.Frame(nb, padding=8)
    nb.add(clean_fr, text="Clean up")
    nb.add(show_fr, text="Show builder")

    def _clean_ui():
        """Dedicated Plex file-naming tab: scan a folder (optionally recursive),
        preview the Plex-friendly renames, apply them, and undo a batch."""
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk

        root = parent.winfo_toplevel()
        path_file = (APP_DIR / ".rename_path.txt")
        saved = path_file.read_text(encoding="utf-8").strip() if path_file.exists() else ""
        path_var = tk.StringVar(value=saved)
        recursive_var = tk.BooleanVar(value=bool(load_settings().get("rename_recursive")))
        status_var = tk.StringVar(value="Pick a folder, scan it, review the preview, then apply.")
        state = {"plan": [], "folders": [], "history": []}  # history: (file, folder) batches for undo

        frm = ttk.Frame(parent, padding=14)
        frm.pack(fill="both", expand=True)
        frm.columnconfigure(1, weight=1)
        frm.rowconfigure(2, weight=1)

        # --- folder row ---
        ttk.Label(frm, text="Folder").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(frm, textvariable=path_var).grid(row=0, column=1, sticky="ew", pady=4)

        def choose() -> None:
            start = path_var.get().strip() or str(Path.home())
            chosen = filedialog.askdirectory(title="Folder to rename", parent=root,
                                             initialdir=start if Path(start).is_dir() else str(Path.home()))
            if chosen:
                path_var.set(chosen)
                path_file.write_text(chosen, encoding="utf-8")

        ttk.Button(frm, text="Choose folder", command=choose).grid(row=0, column=2, padx=(8, 0), pady=4, sticky="ew")

        opt = ttk.Frame(frm)
        opt.grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 8))
        ttk.Checkbutton(opt, text="Include subfolders", variable=recursive_var,
                        command=lambda: save_setting("rename_recursive", recursive_var.get())).pack(side="left")
        ttk.Label(opt, text="Plex naming: junk tags stripped, SxxExx fixed, (Year) added for movies",
                  foreground=T("disabled"), font=("Segoe UI", 9)).pack(side="left", padx=(16, 0))

        # --- preview ---
        prev_host = ttk.Frame(frm)
        prev_host.grid(row=2, column=0, columnspan=3, sticky="nsew", pady=(0, 8))
        prev_host.columnconfigure(0, weight=1)
        prev_host.rowconfigure(0, weight=1)
        make_block_resizable(prev_host)
        preview = tk.Text(prev_host, height=10, bg=T("log"), fg=T("log_fg"),
                          insertbackground=T("fg"), font=("Consolas", 10),
                          relief="flat", wrap="none", state="disabled")
        p_sb = ttk.Scrollbar(prev_host, orient="vertical", command=preview.yview)
        p_x = ttk.Scrollbar(prev_host, orient="horizontal", command=preview.xview)
        preview.configure(yscrollcommand=p_sb.set, xscrollcommand=p_x.set)
        preview.grid(row=0, column=0, sticky="nsew")
        p_sb.grid(row=0, column=1, sticky="ns")
        p_x.grid(row=1, column=0, sticky="ew")
        preview.tag_configure("old", foreground=T("fg"))
        preview.tag_configure("arrow", foreground=T("disabled"))
        preview.tag_configure("new", foreground=T("accent"))

        bar = ttk.Progressbar(frm, mode="determinate", maximum=100)
        _vista_bar(bar)
        bar.grid(row=3, column=0, columnspan=3, sticky="ew")
        ttk.Label(frm, textvariable=status_var).grid(row=4, column=0, columnspan=3, sticky="w")

        def _fill_preview() -> None:
            preview.configure(state="normal")
            preview.delete("1.0", "end")
            plan, folders = state["plan"], state.get("folders", [])
            if not plan and not folders:
                preview.insert("end", "Nothing to rename - every file is already Plex-friendly.\n")
            else:
                for old, new in folders:
                    preview.insert("end", "[folder] " + old.name + "\n", "old")
                    preview.insert("end", "    ->  " + new.name + "/\n", "new")
                for old, new in plan:
                    rel = str(old.parent.relative_to(_scan_folder())) if old.parent != _scan_folder() else ""
                    prefix = (rel + os.sep) if rel and rel != "." else ""
                    preview.insert("end", prefix, "old")
                    preview.insert("end", old.name + "\n", "old")
                    preview.insert("end", "    ->  " + new.name + "\n", "new")
            preview.configure(state="disabled")
            bar.configure(value=100 if (plan or folders) else 0)

        def _scan_folder() -> Path:
            return state.get("folder") or Path(".")

        def scan() -> None:
            folder = Path(path_var.get().strip() or ".")
            if not folder.is_dir():
                messagebox.showinfo("Rename", "Choose a valid folder first.")
                return
            path_file.write_text(str(folder), encoding="utf-8")
            plan, folders = plex_plan(folder, recursive=recursive_var.get())
            state["plan"] = plan
            state["folders"] = folders
            state["folder"] = folder
            _fill_preview()
            n = len(plan) + len(folders)
            status_var.set(f"{n} rename(s) ready" + (f" ({len(folders)} folder(s))" if folders else "")
                           if n else "Nothing to rename - all files are already Plex-friendly")

        def apply_renames() -> None:
            plan, folders = state["plan"], state.get("folders", [])
            if not plan and not folders:
                status_var.set("Scan first - no rename plan yet.")
                return
            msg = f"Rename {len(plan)} file(s)"
            if folders:
                msg += f" and {len(folders)} movie folder(s)"
            msg += " now?\nYou can undo afterwards."
            if not messagebox.askyesno("Apply renames", msg):
                return
            done = 0
            fbatch: list[tuple[Path, Path]] = []
            dbatch: list[tuple[Path, Path]] = []
            # folders first (deepest-first already from plex_plan), then files
            for old, new in folders:
                try:
                    if old.exists() and not new.exists():
                        old.rename(new)
                        dbatch.append((new, old))  # undo = back to old name
                        done += 1
                except OSError as exc:
                    toast(f"Failed folder {old.name} - {exc}", "fail")
            for old, new in plan:
                try:
                    if old.exists() and not new.exists():
                        old.rename(new)
                        fbatch.append((new, old))
                        done += 1
                except OSError as exc:
                    toast(f"Failed: {old.name} - {exc}", "fail")
            if fbatch or dbatch:
                state["history"].append((fbatch, dbatch))
                session_note(True)
            toast(f"Renamed {done} item(s)", "ok" if done else "info")
            status_var.set(f"Renamed {done} item(s)" + (f" - {len(plan) + len(folders) - done} skipped"
                           if done < len(plan) + len(folders) else ""))
            scan()

        def undo_last() -> None:
            if not state["history"]:
                status_var.set("Nothing to undo.")
                return
            fbatch, dbatch = state["history"].pop()
            done = 0
            # files back first, then folders
            for new, old in fbatch:
                try:
                    if new.exists() and not old.exists():
                        new.rename(old)
                        done += 1
                except OSError:
                    pass
            for new, old in dbatch:
                try:
                    if new.exists() and not old.exists():
                        new.rename(old)
                        done += 1
                except OSError:
                    pass
            toast(f"Undid {done} rename(s)", "ok" if done else "info")
            status_var.set(f"Undid {done} rename(s)")
            scan()

        buttons = ttk.Frame(frm)
        buttons.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        ttk.Button(buttons, text="Scan folder", command=scan).pack(side="left")
        ttk.Button(buttons, text="Apply renames", style="Accent.TButton", command=apply_renames).pack(side="left", padx=8)
        ttk.Button(buttons, text="Undo last", command=undo_last).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Open folder", command=lambda: open_path(path_var.get().strip())).pack(side="right")

    def _show_ui():
        """Plex TV-library builder: drop a pile of episode files (e.g. all of
        Kill Tony) in a folder, list the episodes, and the tab moves + renames
        everything into Show/Season XX/Show - SxxExx - Title.mkv layout."""
        import shutil as _shutil
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk

        root = parent.winfo_toplevel()
        path_file = (APP_DIR / ".shows_path.txt")
        saved = path_file.read_text(encoding="utf-8").strip() if path_file.exists() else ""
        path_var = tk.StringVar(value=saved)
        show_var = tk.StringVar(value=load_settings().get("shows_name") or "")
        season_var = tk.IntVar(value=int(load_settings().get("shows_season") or 1))
        first_ep_var = tk.IntVar(value=int(load_settings().get("shows_first_ep") or 1))
        status_var = tk.StringVar(value="Pick the folder with the episode files, set show + season, list the episodes, scan.")
        state = {"plan": [], "history": []}

        frm = ttk.Frame(parent, padding=14)
        frm.pack(fill="both", expand=True)
        frm.columnconfigure(1, weight=1)
        frm.rowconfigure(3, weight=1)

        # --- folder row ---
        ttk.Label(frm, text="Episode folder").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(frm, textvariable=path_var).grid(row=0, column=1, sticky="ew", pady=4)

        def choose() -> None:
            start = path_var.get().strip() or str(Path.home())
            chosen = filedialog.askdirectory(title="Folder with episode files", parent=root,
                                             initialdir=start if Path(start).is_dir() else str(Path.home()))
            if chosen:
                path_var.set(chosen)
                path_file.write_text(chosen, encoding="utf-8")

        ttk.Button(frm, text="Choose folder", command=choose).grid(row=0, column=2, padx=(8, 0), pady=4, sticky="ew")

        # --- show / season / first ep row ---
        opts = ttk.Frame(frm)
        opts.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(4, 8))
        ttk.Label(opts, text="Show name").pack(side="left")
        show_entry = ttk.Entry(opts, textvariable=show_var, width=24)
        show_entry.pack(side="left", padx=(8, 16))
        ttk.Label(opts, text="Season").pack(side="left")
        ttk.Spinbox(opts, from_=1, to=99, textvariable=season_var, width=4).pack(side="left", padx=(8, 16))
        ttk.Label(opts, text="First episode #").pack(side="left")
        ttk.Spinbox(opts, from_=1, to=9999, textvariable=first_ep_var, width=5).pack(side="left", padx=(8, 0))
        meta_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(opts, text="Write Plex metadata (MKV title + language tags)",
                        variable=meta_var).pack(side="left", padx=(20, 0))
        tmdb_var = tk.BooleanVar(value=bool(load_settings().get("shows_tmdb")))
        ttk.Checkbutton(opts, text="Fetch episode metadata from TMDB",
                        variable=tmdb_var).pack(side="left", padx=(12, 0))
        scan_sub_var = tk.BooleanVar(value=bool(load_settings().get("shows_recursive")))
        ttk.Checkbutton(opts, text="Include subfolders (e.g. Specials)",
                        variable=scan_sub_var).pack(side="left", padx=(12, 0))

        def persist(*_a) -> None:
            save_setting("shows_name", show_var.get().strip())
            save_setting("shows_season", season_var.get())
            save_setting("shows_first_ep", first_ep_var.get())
            save_setting("shows_tmdb", tmdb_var.get())
            save_setting("shows_recursive", scan_sub_var.get())

        show_var.trace_add("write", persist)
        tmdb_var.trace_add("write", persist)
        scan_sub_var.trace_add("write", persist)

        # --- episode title list ---
        ttk.Label(frm, text="Episode list  (titles for files WITHOUT an SxxExx code, in order — coded files keep their own name)").grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(0, 4))
        titles_host = ttk.Frame(frm)
        titles_host.grid(row=3, column=0, columnspan=3, sticky="nsew", pady=(0, 8))
        titles_host.columnconfigure(0, weight=1)
        titles_host.rowconfigure(0, weight=1)
        make_block_resizable(titles_host)
        titles_box = tk.Text(titles_host, height=6, bg=T("log"), fg=T("log_fg"),
                             insertbackground=T("fg"), font=("Consolas", 10),
                             relief="flat", wrap="none", undo=True)
        t_sb = ttk.Scrollbar(titles_host, orient="vertical", command=titles_box.yview)
        titles_box.configure(yscrollcommand=t_sb.set)
        titles_box.grid(row=0, column=0, sticky="nsew")
        t_sb.grid(row=0, column=1, sticky="ns")

        # --- preview ---
        ttk.Label(frm, text="Preview").grid(row=4, column=0, columnspan=3, sticky="w", pady=(4, 4))
        prev_host = ttk.Frame(frm)
        prev_host.grid(row=5, column=0, columnspan=3, sticky="nsew", pady=(0, 8))
        prev_host.columnconfigure(0, weight=1)
        prev_host.rowconfigure(0, weight=1)
        make_block_resizable(prev_host)
        preview = tk.Text(prev_host, height=7, bg=T("log"), fg=T("log_fg"),
                          insertbackground=T("fg"), font=("Consolas", 10),
                          relief="flat", wrap="none", state="disabled")
        p_sb = ttk.Scrollbar(prev_host, orient="vertical", command=preview.yview)
        p_x = ttk.Scrollbar(prev_host, orient="horizontal", command=preview.xview)
        preview.configure(yscrollcommand=p_sb.set, xscrollcommand=p_x.set)
        preview.grid(row=0, column=0, sticky="nsew")
        p_sb.grid(row=0, column=1, sticky="ns")
        p_x.grid(row=1, column=0, sticky="ew")
        preview.tag_configure("new", foreground=T("accent"))

        bar = ttk.Progressbar(frm, mode="determinate", maximum=100)
        _vista_bar(bar)
        bar.grid(row=6, column=0, columnspan=3, sticky="ew")
        ttk.Label(frm, textvariable=status_var).grid(row=7, column=0, columnspan=3, sticky="w")

        def _titles() -> list[str]:
            return [l.strip() for l in titles_box.get("1.0", "end").splitlines()]

        def scan() -> None:
            folder = Path(path_var.get().strip() or ".")
            if not folder.is_dir():
                messagebox.showinfo("Shows", "Choose a valid episode folder first.")
                return
            if not show_var.get().strip():
                messagebox.showinfo("Shows", "Enter the show name (e.g. Kill Tony).")
                return
            path_file.write_text(str(folder), encoding="utf-8")
            persist()
            plan = show_episode_plan(folder, show_var.get(), season_var.get(), _titles(),
                                     max(1, first_ep_var.get()), recursive=scan_sub_var.get())
            state["plan"] = plan
            preview.configure(state="normal")
            preview.delete("1.0", "end")
            if not plan:
                preview.insert("end", "No video files found in that folder.\n")
                status_var.set("Nothing to do - no videos in the folder")
            else:
                show_dir = show_var.get().strip()
                for old, new in plan:
                    preview.insert("end", old.name + "\n", "old")
                    preview.insert("end", "    ->  " + str(new.parent.parent.name) + "/" +
                                   str(new.parent.name) + "/" + new.name + "\n", "new")
                status_var.set(f"{len(plan)} episode(s) ready -> {show_dir}/Season {season_var.get():02d}/")
            preview.configure(state="disabled")
            bar.configure(value=100 if plan else 0)

        def apply() -> None:
            plan = state["plan"]
            if not plan:
                status_var.set("Scan first - no plan yet.")
                return
            write_meta = meta_var.get() or tmdb_var.get()
            if write_meta and not find_mkvpropedit():
                if not messagebox.askyesno(
                        "Build library",
                        "MKVToolNix not found - the metadata pass needs its mkvpropedit.\n\n"
                        "Build the folder structure only? (Or install MKVToolNix from "
                        "mkvtoolnix.de and rerun for full metadata.)"):
                    return
                write_meta = False
            if not messagebox.askyesno("Build library",
                                       f"Move + rename {len(plan)} file(s) into the show folder?\n"
                                       + ("MKV files also get the Plex metadata written "
                                          "(internal title + language tags).\n" if meta_var.get() else "")
                                       + ("Episode metadata from TMDB will be fetched and "
                                          "embedded.\n" if tmdb_var.get() else "")
                                       + "\nYou can undo the moves afterwards."):
                return
            done = 0
            batch: list[tuple[Path, Path]] = []
            created_dirs: set[Path] = set()
            meta_queue: list[tuple[Path, str]] = []  # (new path, internal title)
            skipped_meta = 0
            for old, new in plan:
                try:
                    if not old.exists():
                        continue
                    new.parent.mkdir(parents=True, exist_ok=True)
                    created_dirs.add(new.parent)
                    if new.exists():
                        toast(f"Skipped {old.name}: destination exists", "info")
                        continue
                    _shutil.move(str(old), str(new))
                    batch.append((new, old))
                    done += 1
                    if write_meta:
                        if new.suffix.lower() in (".mkv", ".mka", ".webm"):
                            # the new stem IS the Plex name: "Show - S01E02 - Title"
                            meta_queue.append((new, new.stem))
                        else:
                            skipped_meta += 1
                except OSError as exc:
                    toast(f"Failed: {old.name} - {exc}", "fail")
            # TMDB pass runs on the moved files. The file name is the
            # reference: its parsed SxxExx drives the lookup and episode
            # number. The show name field (when filled) overrides the
            # per-file parsed show so "Art - S02E12" looks up the real
            # show instead of "Art".
            tmdb_plan: list[tuple] = []  # (path, show_for_search, season, episode)
            tmdb_unparsed = 0
            show_field = show_var.get().strip()
            if tmdb_var.get() and meta_queue:
                fallback = max(1, first_ep_var.get())
                for p, _t in meta_queue:
                    parsed = plex_parse_episode(p.stem)
                    if parsed:
                        tmdb_plan.append((p, show_field or parsed[0], parsed[1], parsed[2]))
                    elif show_field:
                        tmdb_plan.append((p, show_field, season_var.get(), fallback))
                        fallback += 1
                        tmdb_unparsed += 1
            if batch:
                state["history"].append((batch, created_dirs))
                session_note(True, done)

            def meta_work() -> None:
                ok = fail = 0
                for i, (p, title) in enumerate(meta_queue, 1):
                    if state.get("cancel"):
                        break
                    root.after(0, lambda i=i: status_var.set(f"Writing metadata {i}/{len(meta_queue)}: {p.name}"))
                    good, _msg = plex_write_mkv_metadata(p, title, True)
                    ok += good
                    fail += (not good)
                def finish() -> None:
                    msg = f"Built library: {done} episode(s)"
                    if meta_queue:
                        msg += f" - metadata written on {ok} file(s)" + (f", {fail} failed" if fail else "")
                    if skipped_meta:
                        msg += f" ({skipped_meta} non-MKV moved without metadata)"
                    toast(msg, "ok" if not fail else "warn", seconds=8)
                    status_var.set(msg)
                    set_tab_status("Rename", "ok" if not fail else "warn")
                root.after(0, finish)

            def tmdb_work(api_key: str) -> None:
                """Fetch TMDB metadata and write NFO sidecars for each moved
                episode. The file name is the reference: its parsed SxxExx
                drives both the TMDB lookup and the episode number, so a
                file tagged S02E12 is never matched to a different episode.
                Files are grouped per (show, season) so mixed folders work
                in one pass, and each show is only looked up once."""
                ok = fail = skipped = 0
                notes: list[str] = []
                cache: dict[str, tuple | None] = {}

                def resolve(gshow: str):
                    if gshow in cache:
                        return cache[gshow]
                    res = None
                    try:
                        hits = tmdb_search_show(api_key, gshow)
                        if hits:
                            picked = hits[0] if len(hits) == 1 else _tmdb_pick_show(root, hits)
                            if picked:
                                info = tmdb_show_info(api_key, int(picked["id"]))
                                res = (int(picked["id"]), info, picked)
                    except Exception as exc:  # noqa: BLE001 - report, don't crash
                        notes.append(f"{gshow}: {exc}")
                    cache[gshow] = res
                    return res

                groups: dict[tuple, list] = {}
                for p, gshow, gseason, ep in tmdb_plan:
                    groups.setdefault((gshow, gseason), []).append((p, ep))

                for gi, ((gshow, gseason), items) in enumerate(groups.items(), 1):
                    if state.get("cancel"):
                        break
                    root.after(0, lambda g=gshow, gs=gseason, gi=gi: status_var.set(
                        f"TMDB: [{gi}/{len(groups)}] '{g}' season {gs}..."))
                    res = resolve(gshow)
                    if not res:
                        if not any(n.startswith(gshow) for n in notes):
                            notes.append(f"no TMDB match for '{gshow}'")
                        skipped += len(items)
                        continue
                    tv_id, info, picked = res
                    if items:  # one tvshow.nfo per show folder
                        tmdb_write_show_nfo(items[0][0].parent.parent, info)
                    try:
                        eps = tmdb_season_episodes(api_key, tv_id, gseason)
                    except Exception:  # noqa: BLE001 - season missing on TMDB
                        eps = []
                    by_num = {int(e.get("episode_number") or 0): e for e in eps if e}
                    for p, ep in items:
                        if state.get("cancel"):
                            break
                        root.after(0, lambda p=p: status_var.set(f"TMDB: {p.name}"))
                        # exact episode number first; only when that number
                        # has no entry, fall back to matching the episode
                        # title text from the file name
                        entry = by_num.get(ep) or _tmdb_match_by_title(by_num, p.stem)
                        if not entry:
                            skipped += 1
                            continue
                        payload = {
                            "name": entry.get("name") or "",
                            "original_name": entry.get("name") or "",
                            "overview": entry.get("overview") or "",
                            "episode_id": entry.get("id") or 0,
                            "show_name": info.get("name") or picked.get("name") or "",
                            "show_id": tv_id,
                            "show_tvdb_id": (info.get("external_ids") or {}).get("tvdb_id") or "",
                            "season": gseason,
                            "episode": int(entry.get("episode_number") or ep),
                            "premiered": entry.get("air_date") or "",
                            "runtime": entry.get("runtime") or "",
                            "rating": entry.get("vote_average") or "",
                            "votes": entry.get("vote_count") or 0,
                        }
                        good, _msg = tmdb_write_episode_nfo(p, payload)
                        ok += good
                        fail += (not good)

                def finish() -> None:
                    msg = f"Built library: {done} episode(s)"
                    if meta_queue:
                        msg += f" - Plex metadata on {len(meta_queue)} file(s)"
                    if tmdb_plan:
                        msg += f" - TMDB NFOs on {ok} episode(s)"
                        if fail:
                            msg += f", {fail} failed"
                        if skipped:
                            msg += f", {skipped} skipped"
                    if tmdb_unparsed:
                        msg += f" ({tmdb_unparsed} file(s) had no SxxExx - numbered in order)"
                    if skipped_meta:
                        msg += f" ({skipped_meta} non-MKV moved without metadata)"
                    note = " | " + "; ".join(notes[:3]) if notes else ""
                    toast(msg + note, "warn" if (fail or notes) else "ok", seconds=9)
                    status_var.set(msg + note)
                    set_tab_status("Rename", "warn" if (fail or notes) else "ok")
                root.after(0, finish)

            def start_tmdb() -> None:
                api_key = (load_settings().get("tmdb_api_key") or "").strip()
                if not api_key:
                    from tkinter import simpledialog
                    api_key = (simpledialog.askstring(
                        "TMDB API key",
                        "Episode metadata comes from TheMovieDatabase.\n\n"
                        "Sign in at themoviedb.org, then open:\n"
                        "https://www.themoviedb.org/settings/api\n\n"
                        "Either works - paste whichever you have:\n"
                        "  - the long 'API Read Access Token' (starts with eyJ...)\n"
                        "  - or the 32-character 'API Key (v3 auth)'\n\n"
                        "Saved in settings.json, only sent to themoviedb.org.",
                        parent=root) or "").strip()
                    if not api_key:
                        status_var.set("TMDB skipped - no API key entered.")
                        return
                    save_setting("tmdb_api_key", api_key)
                set_tab_status("Rename", "busy")
                job_start("Rename", "TMDB episode metadata")
                mk_thread(lambda: tmdb_work(api_key)).start()

            if tmdb_plan:
                start_tmdb()
            elif meta_queue:
                set_tab_status("Rename", "busy")
                job_start("Rename", f"writing metadata for {len(meta_queue)} file(s)")
                mk_thread(meta_work).start()
            else:
                msg = f"Built library: {done} episode(s)"
                if skipped_meta:
                    msg += f" ({skipped_meta} non-MKV moved without metadata)"
                toast(msg, "ok" if done else "info")
                status_var.set(f"Moved {done} file(s) into {plan[0][1].parent.parent.name}/")
                scan()

        def undo_last() -> None:
            if not state["history"]:
                status_var.set("Nothing to undo.")
                return
            batch, created_dirs = state["history"].pop()
            done = 0
            for new, old in batch:
                try:
                    if new.exists() and not old.exists():
                        _shutil.move(str(new), str(old))
                        done += 1
                except OSError:
                    pass
            # remove show folders we created if they ended up empty
            for d in sorted(created_dirs, key=lambda p: len(p.parts), reverse=True):
                try:
                    d.rmdir()
                except OSError:
                    pass
            toast(f"Undid {done} move(s)", "ok" if done else "info")
            status_var.set(f"Undid {done} move(s) - files are back")
            scan()

        buttons = ttk.Frame(frm)
        buttons.grid(row=8, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        ttk.Button(buttons, text="Scan", command=scan).pack(side="left")
        ttk.Button(buttons, text="Build library", style="Accent.TButton", command=apply).pack(side="left", padx=8)
        ttk.Button(buttons, text="Undo last", command=undo_last).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Open folder", command=lambda: open_path(path_var.get().strip())).pack(side="right")
        ttk.Label(buttons, text="e.g. Kill Tony: drop the downloads here, list episodes, Build library",
                  foreground=T("disabled"), font=("Segoe UI", 9)).pack(side="left", padx=(8, 0))

    _clean_ui()
    _show_ui()

def build_idx(parent) -> None:
    """Index browser for a.111477.xyz (movies + shows): search, browse,
    sizes, and a download button that opens the site's own proxy link."""
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = parent.winfo_toplevel()
    state = {"results": [], "busy": False, "history": [], "hist_idx": -1,
             "cancel": False, "scope": "all"}
    scope_btns: dict = {}  # sec -> button, for the scope highlight
    cache_file = APP_DIR / ".idx111_cache.json"
    search_var = tk.StringVar()
    status_var = tk.StringVar(value="Search for a movie or show, or browse from Movies / Shows.")

    frm = ttk.Frame(parent, padding=14)
    frm.pack(fill="both", expand=True)
    frm.columnconfigure(0, weight=1)
    frm.rowconfigure(3, weight=1)

    # --- search bar ---
    bar = ttk.Frame(frm)
    bar.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 8))
    bar.columnconfigure(1, weight=1)
    ttk.Label(bar, text="Search").pack(side="left")
    ent = ttk.Entry(bar, textvariable=search_var)
    ent.pack(side="left", fill="x", expand=True, padx=(8, 8))

    def do_search(*_a) -> None:
        q = search_var.get().strip()
        if not q:
            messagebox.showinfo("111477", "Type something to search for.")
            return
        if state["busy"]:
            toast("111477 is busy loading - wait for it to finish, then search again.", "warn", seconds=4)
            return
        state["busy"] = True
        state["cancel"] = False
        status_var.set("Searching...")
        set_tab_status("111477", "busy")

        # scope: "all" scans both sections, otherwise just the chosen one
        sections = IDX_SECTIONS if state["scope"] == "all" else tuple(
            (s, lbl) for s, lbl in IDX_SECTIONS if s == state["scope"])
        scope_label = {"all": "All", "movies": "Movies", "tvs": "Shows"}[state["scope"]]

        def work() -> None:
            try:
                results = idx_search(q, sections=sections, cache_path=cache_file,
                                     progress=lambda m, d, t: root.after(0, lambda: status_var.set(m)),
                                     cancel=lambda: state["cancel"])
                state["results"] = results
                root.after(0, lambda: _show(results, f"Search \"{q}\" in {scope_label}: {len(results)} match(es)"))
            except Exception as exc:  # noqa: BLE001
                root.after(0, lambda: (status_var.set(f"Search failed: {exc}"),
                                       toast(f"111477 search failed: {exc}", "fail", seconds=8)))
            finally:
                state["busy"] = False
                root.after(0, lambda: set_tab_status("111477", "ok"))

        mk_thread(work).start()

    ttk.Button(bar, text="Search", style="Accent.TButton", command=do_search).pack(side="left")
    ttk.Button(bar, text="Stop", command=lambda: state.__setitem__("cancel", True)).pack(side="left", padx=(6, 0))
    ent.bind("<Return>", do_search)

    # --- browse row ---
    def _show(entries: list[dict], status: str) -> None:
        tree.delete(*tree.get_children())
        for e in entries:
            size = _fmt(e["size"]) if e["size"] is not None else "-"
            tag = "dir" if e["is_dir"] else ""
            tree.insert("", "end", iid=e["url"], values=(e["name"], size), tags=(tag,))
        status_var.set(status)

    def _browse(path: str, remember: bool = True) -> None:
        if state["busy"]:
            return
        state["busy"] = True
        status_var.set(f"Loading {path} ...")

        def work() -> None:
            try:
                entries = idx_browse(path)
                entries.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))
                state["results"] = entries
                # cache the listing so searches can reuse it without network
                sec = path.strip("/").split("/")[0]
                if sec in ("movies", "tvs"):
                    mk_thread(lambda: idx_cache_folder(sec, path, entries, cache_file)).start()
                if remember:
                    if state["hist_idx"] < len(state["history"]) - 1:
                        del state["history"][state["hist_idx"] + 1:]
                    state["history"].append(path)
                    state["hist_idx"] = len(state["history"]) - 1
                root.after(0, lambda: (_show(entries, f"{path} - {len(entries)} item(s)"),
                                       path_var.set(path)))
            except Exception as exc:  # noqa: BLE001
                root.after(0, lambda: (status_var.set(f"Load failed: {exc}"),
                                       toast(f"Could not load {path}: {exc}", "fail", seconds=8)))
            finally:
                state["busy"] = False

        mk_thread(work).start()

    def _up() -> None:
        p = path_var.get().strip()
        if p in ("/", ""):
            return
        parts = [x for x in p.split("/") if x]
        parts.pop()
        _browse("/" + "/".join(parts) + "/" if parts else "/")

    def _back() -> None:
        if state["hist_idx"] > 0:
            state["hist_idx"] -= 1
            _browse(state["history"][state["hist_idx"]], remember=False)

    def _forward() -> None:
        if state["hist_idx"] < len(state["history"]) - 1:
            state["hist_idx"] += 1
            _browse(state["history"][state["hist_idx"]], remember=False)

    def _refresh_scope() -> None:
        # the active scope button gets the accent style so it's obvious
        # whether Search will look in Movies, Shows, or both
        for sec, b in scope_btns.items():
            b.configure(style="Accent.TButton" if state["scope"] == sec else "TButton")

    def _set_scope(sec: str, path) -> None:
        """Movies/Shows buttons: set the search scope AND browse there.
        path=None (the All button) just clears the scope."""
        state["scope"] = sec
        _refresh_scope()
        if path:
            _browse(path)
        else:
            status_var.set("Search scope: All (movies + shows).")

    def _selected() -> list[dict]:
        by_url = {e["url"]: e for e in state["results"]}
        return [by_url[i] for i in tree.selection() if i in by_url]

    def _on_double(_e) -> None:
        for e in _selected():
            if e["is_dir"]:
                _browse(e["url"])
                return

    def _on_right_click(e) -> None:
        if tree.identify_row(e.y):
            tree.selection_set(tree.identify_row(e.y))
            menu.tk_popup(e.x_root, e.y_root)

    def _proxy_urls(entries: list[dict]) -> list[str]:
        # Build the proxy link EXACTLY like the site's own downloadViaProxy
        # JS does: origin + the (already percent-encoded) href, with NO extra
        # quoting. Re-quoting turned %20 into %2520 and the proxy served a
        # page instead of the file - the "opens browser, downloads nothing"
        # bug. hrefs from idx_parse are already URL-encoded.
        return ["https://p.111477.xyz/bulk?u=" + IDX_BASE + e["url"]
                for e in entries if not e["is_dir"]]

    def _download_selected() -> None:
        entries = _selected()
        if not entries:
            status_var.set("Select something first.")
            return
        dirs = [e for e in entries if e["is_dir"]]
        if dirs:
            messagebox.showinfo("111477",
                                "Folders can't be downloaded directly - open one and "
                                "select the files inside.")
            return
        urls = _proxy_urls(entries)
        if not urls:
            return
        # The download proxy (p.111477.xyz) has a hard quota: ~2 files at a
        # time, ~30 downloads per IP, and Cloudflare starts answering 429/503
        # the moment it's exceeded. So: never open more than 3 tabs per click,
        # stagger them 5s apart, and enforce a cooldown between batches.
        now = time.time()
        last = state.get("last_open", 0.0)
        if now - last < 90:
            wait = int(90 - (now - last))
            if not messagebox.askyesno(
                    "111477 - rate limit",
                    f"A download was opened {int(now - last)}s ago. The site allows "
                    f"~2 files at a time and starts blocking (503) when pushed.\n\n"
                    f"Wait {wait}s and try again? Click No to open anyway."):
                pass
            else:
                state["last_open"] = now
                return
        state["last_open"] = now
        import webbrowser
        n = min(len(urls), 3)
        for i, u in enumerate(urls[:n]):
            root.after(i * 5000, lambda uu=u: webbrowser.open(uu))
        toast(f"Opened {n} download link(s) in your browser. If a 'Verify you are "
              f"human' check appears, tick it once. If you see a 503/429 error, "
              f"the site is rate-limiting - wait a few minutes and open fewer files."
              + (f" {len(urls) - n} more selected: use Copy URLs and wait between them." if len(urls) > n else ""),
              "ok", seconds=12)
        status_var.set(f"Opened {n} proxy link(s)" +
                       (f" (+{len(urls) - n} more - use Copy URLs for big batches)" if len(urls) > n else ""))

    def _copy_url() -> None:
        entries = _selected()
        if not entries:
            return
        urls = _proxy_urls(entries)
        if not urls:
            urls = [IDX_BASE + e["url"] for e in entries]
        root.clipboard_clear()
        root.clipboard_append("\n".join(urls))
        toast(f"Copied {len(urls)} link(s)", "ok")

    def _open_browser() -> None:
        entries = _selected()
        if not entries:
            return
        import webbrowser
        webbrowser.open(IDX_BASE + entries[0]["url"])

    write_note = ("Sync = quick refresh of new titles (seconds). Deep sync = mirror the whole "
                  "index locally once, then searches are instant and offline. Downloads use the "
                  "site's proxy: 1 connection per file, ~2 files at a time, ~30 downloads/IP quota.")
    status_var.set(write_note)
    brow = ttk.Frame(frm)
    brow.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(0, 8))
    # path_var must exist BEFORE any button/lambda references it, or Python
    # treats it as a local of build_idx and _up()/_browse() hit
    # UnboundLocalError when they run (the 1.5.6 crash).
    path_var = tk.StringVar(value="/")
    for _lbl, _sec, _p in (("All", "all", None), ("Movies", "movies", "/movies/"),
                           ("Shows", "tvs", "/tvs/")):
        _b = ttk.Button(brow, text=_lbl, command=lambda s=_sec, p=_p: _set_scope(s, p))
        _b.pack(side="left", padx=(0, 6))
        scope_btns[_sec] = _b
    _refresh_scope()
    ttk.Button(brow, text="Up", command=_up).pack(side="left", padx=(6, 0))
    ttk.Button(brow, text="Back", command=_back).pack(side="left", padx=6)
    ttk.Button(brow, text="Forward", command=_forward).pack(side="left", padx=6)
    ttk.Label(brow, textvariable=path_var, foreground=T("disabled"),
              font=("Consolas", 9)).pack(side="left", padx=(12, 0))

    def _quick_sync() -> None:
        """Fast refresh: re-download just the two top-level Movies/Shows
        listings so brand-new titles show up in searches. Seconds, not
        hours - Deep sync is for the full local mirror."""
        if state["busy"]:
            toast("111477 is busy - wait for it to finish, then sync.", "warn", seconds=4)
            return
        state["busy"] = True
        state["cancel"] = False
        status_var.set("Sync: refreshing top-level listings...")
        set_tab_status("111477", "busy")

        def work() -> None:
            n_new = 0
            try:
                cache = _load_cache(cache_file)
                for sec, label in IDX_SECTIONS:
                    if state["cancel"]:
                        break
                    try:
                        top = idx_browse(f"/{sec}/")
                    except OSError as exc:
                        root.after(0, lambda e=exc: toast(f"Sync failed: {e}", "fail", seconds=8))
                        continue
                    if not top:  # challenge page - keep the good cached copy
                        root.after(0, lambda l=label: toast(
                            f"Sync: could not read the {l} listing (site may be "
                            f"rate-limiting) - kept the previous copy.", "warn", seconds=8))
                        continue
                    old_urls = {e["url"] for e in cache.get(sec, {}).get(f"/{sec}/", [])}
                    n_new += sum(1 for e in top if e["url"] not in old_urls)
                    cache.setdefault(sec, {})[f"/{sec}/"] = top
                _save_cache(cache, cache_file)
                root.after(0, lambda: (
                    status_var.set(f"Sync done - {n_new} new top-level title(s). "
                                   + ("Deep sync to pull in their folders." if n_new else "Index up to date.")),
                    toast(f"Index synced: {n_new} new title(s) at the top level.", "ok", seconds=6)))
            except Exception as exc:  # noqa: BLE001
                root.after(0, lambda: (
                    status_var.set(f"Sync failed: {exc}"),
                    toast(f"Sync failed: {exc}", "fail", seconds=8)))
            finally:
                state["busy"] = False
                root.after(0, lambda: set_tab_status("111477", "ok"))

        mk_thread(work).start()

    def _deep_sync() -> None:
        """Download a local copy of the whole index so every search is
        instant and works offline. Resumable, cancellable, polite."""
        if state["busy"]:
            toast("111477 is busy - wait for it to finish, then sync.", "warn", seconds=4)
            return
        if not messagebox.askyesno(
                "111477 - deep sync",
                "Download a local copy of the whole site index (every folder\n"
                "listing) so searches become instant and work offline.\n\n"
                "It walks the catalog politely in the background - first run\n"
                "takes a while (hours), but you can cancel any time and it\n"
                "resumes where it left off. Later runs only fetch new folders."):
            return
        state["busy"] = True
        state["cancel"] = False
        status_var.set("Deep sync: starting...")
        set_tab_status("111477", "busy")

        def work() -> None:
            try:
                n, failed = idx_deep_sync(cache_path=cache_file,
                                          progress=lambda m, d, t: root.after(0, lambda: _sync_progress(m, d, t)),
                                          cancel=lambda: state["cancel"])
                # honest reporting: "done" only when we actually fetched
                # something or genuinely had nothing left to do
                if n == 0 and failed > 0:
                    root.after(0, lambda: (
                        status_var.set(f"Deep sync could not fetch anything "
                                       f"({failed} fetch(es) failed) - try again later."),
                        toast(f"Deep sync failed: the site could not be reached "
                              f"({failed} fetch(es)). It may be down or rate-limiting.",
                              "fail", seconds=10)))
                elif n == 0:
                    root.after(0, lambda: (
                        status_var.set("Deep sync: already up to date - nothing new to fetch."),
                        toast("Index already up to date.", "ok", seconds=5)))
                else:
                    extra = f" ({failed} folder(s) failed, will retry next run)" if failed else ""
                    root.after(0, lambda e=extra: (
                        status_var.set(f"Deep sync done - {n} new folder(s) cached{e}. "
                                       f"Searches are now instant and offline."),
                        toast(f"Deep sync: {n} folder(s) cached locally.{e}",
                              "ok" if not failed else "warn", seconds=8)))
            except Exception as exc:  # noqa: BLE001
                root.after(0, lambda: (
                    status_var.set(f"Deep sync stopped: {exc}"),
                    toast(f"Deep sync stopped: {exc}", "fail", seconds=8)))
            finally:
                state["busy"] = False
                root.after(0, _sync_bar_off)
                root.after(0, lambda: set_tab_status("111477", "ok"))

        # show the bar while syncing (row 5, under the buttons)
        sync_bar.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        frm.rowconfigure(5, weight=0)
        mk_thread(work).start()

    ttk.Button(brow, text="Sync", command=_quick_sync).pack(side="left", padx=(12, 0))
    ttk.Button(brow, text="Deep sync", command=_deep_sync).pack(side="left", padx=(6, 0))
    ttk.Button(brow, text="Stop", command=lambda: state.__setitem__("cancel", True)).pack(side="left", padx=(6, 0))

    # --- results table ---
    tree_host = ttk.Frame(frm)
    tree_host.grid(row=3, column=0, columnspan=3, sticky="nsew", pady=(0, 8))
    tree_host.columnconfigure(0, weight=1)
    tree_host.rowconfigure(0, weight=1)
    make_block_resizable(tree_host)
    cols = ("name", "size")
    tree = ttk.Treeview(tree_host, columns=cols, selectmode="extended")
    tree.heading("name", text="Name")
    tree.heading("size", text="Size")
    tree.column("name", anchor="w", width=520)
    tree.column("size", anchor="e", width=110)
    tree_sb = ttk.Scrollbar(tree_host, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=tree_sb.set)
    tree.grid(row=0, column=0, sticky="nsew")
    tree_sb.grid(row=0, column=1, sticky="ns")
    tree.tag_configure("dir", foreground=T("accent"))
    tree.bind("<Double-1>", _on_double)
    tree.bind("<Button-3>", _on_right_click)

    # context menu
    menu = tk.Menu(root, tearoff=0)
    menu.add_command(label="Download (open proxy)", command=_download_selected)
    menu.add_command(label="Copy index URL", command=_copy_url)
    menu.add_command(label="Open in browser", command=_open_browser)

    # --- bottom ---
    bottom = ttk.Frame(frm)
    bottom.grid(row=4, column=0, columnspan=3, sticky="ew")
    ttk.Button(bottom, text="Download selected", style="Accent.TButton", command=_download_selected).pack(side="left")
    ttk.Button(bottom, text="Copy URLs", command=_copy_url).pack(side="left", padx=8)
    ttk.Label(bottom, textvariable=status_var, foreground=T("disabled")).pack(side="left", padx=(12, 0))

    # sync progress bar (above the bottom row; only visible while syncing)
    sync_bar = ttk.Progressbar(frm, mode="determinate")

    def _sync_progress(msg: str, done: int, total: int) -> None:
        """Called from the deep-sync worker thread via root.after."""
        status_var.set(msg)
        if total and total > done:
            sync_bar.configure(maximum=total, value=done)
        elif total:
            sync_bar.configure(value=total)

    def _sync_bar_off() -> None:
        sync_bar.forget()



def build_compress(parent) -> None:
    """VideoProc-AI-style compressor: pick files, give a target size, get
    something smaller. Uses ffmpeg with a computed video bitrate so the
    output lands under the target, with an optional resolution cap."""
    import subprocess
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = parent.winfo_toplevel()
    paths: list[str] = []
    status_var = tk.StringVar(value="Add videos, set a target size, then Compress.")
    state = {"proc": None, "cancel": False, "busy": False}
    out_var = tk.StringVar(value="")
    target_var = tk.StringVar(value="")
    res_var = tk.StringVar(value="Keep resolution")
    quality_var = tk.StringVar(value="Medium")

    frm = ttk.Frame(parent, padding=14)
    frm.pack(fill="both", expand=True)
    frm.columnconfigure(1, weight=1)
    frm.rowconfigure(0, weight=1)

    # --- file list ---
    ttk.Label(frm, text="Videos").grid(row=0, column=0, sticky="nw", pady=(0, 4))
    list_frame = ttk.Frame(frm)
    list_frame.grid(row=0, column=1, sticky="nsew", pady=(0, 4), padx=(0, 8))
    list_frame.columnconfigure(0, weight=1)
    list_frame.rowconfigure(0, weight=1)
    make_block_resizable(list_frame)
    listbox = tk.Listbox(
        list_frame, height=6, bg=T("entry"), fg=T("fg"),
        selectbackground=T("accent"), selectforeground="white",
        font=("Consolas", 10), relief="flat", highlightthickness=1,
        highlightbackground=T("hilite"), activestyle="none",
    )
    sb = ttk.Scrollbar(list_frame, orient="vertical", command=listbox.yview)
    listbox.configure(yscrollcommand=sb.set)
    listbox.grid(row=0, column=0, sticky="nsew")
    sb.grid(row=0, column=1, sticky="ns")

    def refresh() -> None:
        listbox.delete(0, "end")
        for p in paths:
            src = Path(p)
            line = f"{src.name}  ({_fmt(src.stat().st_size) if src.is_file() else 'folder'})"
            listbox.insert("end", line)

    def add_files() -> None:
        files = filedialog.askopenfilenames(parent=root, title="Select videos",
                                            filetypes=[("Video files", "*.mp4 *.mkv *.avi *.mov *.wmv *.flv *.webm *.m4v *.ts"), ("All files", "*.*")])
        for f in files or []:
            if f not in paths:
                paths.append(f)
        refresh()

    def add_folder() -> None:
        folder = filedialog.askdirectory(parent=root, title="Select folder")
        if not folder:
            return
        found = [str(p) for p in sorted(Path(folder).rglob("*")) if p.is_file() and p.suffix.lower() in VIDEO_EXTS]
        if not found:
            toast("No videos found in that folder", "info")
            return
        for f in found:
            if f not in paths:
                paths.append(f)
        refresh()

    def remove_sel() -> None:
        for i in reversed(listbox.curselection()):
            del paths[i]
        refresh()

    def clear_all() -> None:
        paths.clear()
        refresh()

    btns = ttk.Frame(frm)
    btns.grid(row=0, column=2, sticky="ne")
    ttk.Button(btns, text="Files", command=add_files, width=10).pack(pady=2)
    ttk.Button(btns, text="Folder", command=add_folder, width=10).pack(pady=2)
    ttk.Button(btns, text="Remove", command=remove_sel, width=10).pack(pady=2)
    ttk.Button(btns, text="Clear", command=clear_all, width=10).pack(pady=2)

    # --- options ---
    opt = ttk.Frame(frm)
    opt.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(8, 4))
    ttk.Label(opt, text="Target size per file (MB)").pack(side="left")
    ttk.Entry(opt, textvariable=target_var, width=8).pack(side="left", padx=(8, 16))
    ttk.Label(opt, text="Resolution cap").pack(side="left")
    res_box = ttk.Combobox(opt, textvariable=res_var,
                           values=["Keep resolution", "1080p", "720p", "480p"],
                           width=14, state="readonly")
    res_box.pack(side="left", padx=(8, 16))
    ttk.Label(opt, text="Quality/speed").pack(side="left")
    ttk.Combobox(opt, textvariable=quality_var,
                 values=["Fast", "Medium", "Slow"], width=8, state="readonly").pack(side="left", padx=(8, 0))

    out_row = ttk.Frame(frm)
    out_row.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(0, 4))
    ttk.Label(out_row, text="Output folder").pack(side="left")
    ttk.Entry(out_row, textvariable=out_var).pack(side="left", fill="x", expand=True, padx=(8, 8))

    def choose_out() -> None:
        chosen = filedialog.askdirectory(title="Output folder", parent=root)
        if chosen:
            out_var.set(chosen)

    ttk.Button(out_row, text="Choose", command=choose_out).pack(side="left")

    # --- log + progress ---
    log_host = ttk.Frame(frm)
    log_host.grid(row=3, column=0, columnspan=3, sticky="nsew", pady=8)
    log_host.rowconfigure(0, weight=1)
    log_host.columnconfigure(0, weight=1)
    frm.rowconfigure(3, weight=1)
    make_block_resizable(log_host)
    log = tk.Text(log_host, height=7, bg=T("log"), fg=T("log_fg"), insertbackground=T("fg"),
                  font=("Consolas", 10), relief="flat", wrap="word", state="disabled")
    log_sb = ttk.Scrollbar(log_host, orient="vertical", command=log.yview)
    log.configure(yscrollcommand=log_sb.set)
    log.grid(row=0, column=0, sticky="nsew")
    log_sb.grid(row=0, column=1, sticky="ns")
    bar = ttk.Progressbar(frm, mode="determinate", maximum=100)
    _vista_bar(bar)
    bar.grid(row=4, column=0, columnspan=3, sticky="ew")
    ttk.Label(frm, textvariable=status_var).grid(row=5, column=0, columnspan=3, sticky="w")

    def write(text: str) -> None:
        log.configure(state="normal")
        log.insert("end", text + "\n")
        log.see("end")
        log.configure(state="disabled")

    def stop() -> None:
        state["cancel"] = True
        if state["proc"]:
            try:
                state["proc"].terminate()
            except Exception:  # noqa: BLE001
                pass
        status_var.set("Stopping after current file...")

    def run() -> None:
        if state["busy"]:
            return
        if not paths:
            messagebox.showinfo("Compress", "Add some videos first.")
            return
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            messagebox.showinfo("Missing", "ffmpeg not found. Install it from the yt-dlp tab (Install tools).")
            return
        try:
            target_mb = float(target_var.get().strip() or 0)
        except ValueError:
            target_mb = 0
        if target_mb <= 0:
            messagebox.showinfo("Compress", "Enter a target size in MB per file (e.g. 50).")
            return
        resolution = {"1080p": 1080, "720p": 720, "480p": 480}.get(res_var.get())
        preset = {"Fast": "veryfast", "Medium": "medium", "Slow": "slow"}.get(quality_var.get(), "medium")
        out_dir = Path(out_var.get().strip()) if out_var.get().strip() else None

        jobs = [Path(p) for p in paths if Path(p).is_file()]
        # expand folders that were added directly
        for p in list(paths):
            pp = Path(p)
            if pp.is_dir():
                jobs += [f for f in sorted(pp.rglob("*")) if f.is_file() and f.suffix.lower() in VIDEO_EXTS]
        if not jobs:
            messagebox.showinfo("Compress", "No video files in the selection.")
            return

        state["busy"] = True
        state["cancel"] = False
        set_tab_status("Compress", "busy")
        job_start("Compress", "video compression")
        log.configure(state="normal")
        log.delete("1.0", "end")
        log.configure(state="disabled")
        bar.configure(mode="indeterminate")
        bar.start(12)

        def work() -> None:
            total_in = total_out = 0
            ok_n = fail_n = 0
            for i, src in enumerate(jobs, 1):
                if state["cancel"]:
                    break
                if out_dir:
                    out_dir.mkdir(parents=True, exist_ok=True)
                    dst = out_dir / (src.stem + " (compressed)" + src.suffix.lower())
                else:
                    dst = src.with_name(src.stem + " (compressed)" + src.suffix.lower())
                n = 1
                while dst.exists():
                    dst = src.with_name(f"{src.stem} (compressed {n}){src.suffix.lower()}")
                    n += 1
                root.after(0, lambda s=src: status_var.set(f"Reading {s.name}..."))
                dur = ffprobe_duration(src)
                if dur <= 0:
                    root.after(0, lambda s=src: write(f"skip {s.name}: could not read duration"))
                    fail_n += 1
                    continue
                cmd = ffmpeg_target_cmd(ffmpeg, src, dst, target_mb, dur, resolution, preset)
                if not cmd:
                    root.after(0, lambda s=src: write(f"skip {s.name}: cannot compute bitrate"))
                    fail_n += 1
                    continue
                in_size = src.stat().st_size
                root.after(0, lambda s=src, d=dur: (
                    write(f"[{i}/{len(jobs)}] {s.name}  {_fmt(in_size)} -> target {_fmt(target_mb * 1024 * 1024)}"),
                    status_var.set(f"Compressing {s.name}...")))
                try:
                    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            text=True, bufsize=1)
                    state["proc"] = proc
                    for line in proc.stdout or []:
                        if state["cancel"]:
                            proc.terminate()
                            break
                        pct = ffmpeg_progress_pct(line, dur)
                        if pct is not None:
                            overall = ((i - 1) + pct / 100) / len(jobs) * 100
                            root.after(0, lambda o=overall, s=src, p=pct: (
                                bar.configure(mode="determinate", value=o),
                                status_var.set(f"{s.name}: {pct:.0f}%")))
                    proc.wait()
                    state["proc"] = None
                    if state["cancel"]:
                        dst.unlink(missing_ok=True)
                        break
                    if proc.returncode != 0 or not dst.exists():
                        root.after(0, lambda s=src: write(f"FAIL {s.name}: ffmpeg error"))
                        fail_n += 1
                        continue
                    out_size = dst.stat().st_size
                    total_in += in_size
                    total_out += out_size
                    ok_n += 1
                    session_note(True, in_size - out_size)
                    root.after(0, lambda s=src, a=in_size, b=out_size: write(
                        f"ok {s.name}: {_fmt(a)} -> {_fmt(b)} ({b / max(a, 1) * 100:.0f}%)"))
                except Exception as exc:  # noqa: BLE001
                    root.after(0, lambda s=src, e=exc: write(f"FAIL {s.name}: {e}"))
                    fail_n += 1
            # finish
            def done() -> None:
                try:
                    bar.stop()
                except Exception:  # noqa: BLE001
                    pass
                bar.configure(mode="determinate", value=0)
                state["busy"] = False
                if state["cancel"]:
                    set_tab_status("Compress", "idle")
                    status_var.set("Stopped")
                elif ok_n:
                    pct = total_out / total_in * 100 if total_in else 0
                    set_tab_status("Compress", "ok")
                    status_var.set(f"Done: {ok_n} file(s), {_fmt(total_in)} -> {_fmt(total_out)} ({pct:.0f}%)")
                    toast(f"Compressed {ok_n} file(s)", "ok")
                    session_note(True)
                else:
                    set_tab_status("Compress", "fail")
                    status_var.set("Nothing was compressed")
            root.after(0, done)

        mk_thread(work).start()

    buttons = ttk.Frame(frm)
    buttons.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(6, 0))
    ttk.Button(buttons, text="Compress", style="Accent.TButton", command=run).pack(side="left")
    ttk.Button(buttons, text="Stop", command=stop).pack(side="left", padx=8)
    write("Tip: a resolution cap (720p/480p) shrinks files far more than bitrate alone. "
          "Lower target MB = smaller file, less quality.")


def build_links(parent) -> None:
    import tkinter as tk
    from tkinter import ttk, messagebox

    root = parent.winfo_toplevel()
    frm = ttk.Frame(parent, padding=14)
    frm.pack(fill="both", expand=True)
    frm.columnconfigure(0, weight=1)
    frm.rowconfigure(2, weight=1)

    top = ttk.Frame(frm)
    top.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
    ttk.Label(top, text="Indexed links  —  creation date and 90-day countdown").pack(side="left")
    confirm_var = tk.BooleanVar(value=bool(load_settings().get("links_confirm_remove", True)))

    def on_confirm() -> None:
        save_setting("links_confirm_remove", confirm_var.get())

    ttk.Checkbutton(top, text="Ask before removing", variable=confirm_var, command=on_confirm).pack(side="left", padx=(16, 0))

    # search / filter row
    filt = ttk.Frame(frm)
    filt.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 6))
    ttk.Label(filt, text="Search").pack(side="left")
    search_var = tk.StringVar()
    search_entry = ttk.Entry(filt, textvariable=search_var, width=28)
    search_entry.pack(side="left", padx=(6, 12))
    ttk.Label(filt, text="Kind").pack(side="left")
    kind_var = tk.StringVar(value="All")
    kind_box = ttk.Combobox(filt, textvariable=kind_var, values=["All", "upload", "download"], width=9, state="readonly")
    kind_box.pack(side="left", padx=(6, 12))
    ttk.Label(filt, text="Service").pack(side="left")
    svc_var = tk.StringVar(value="All")
    svc_box = ttk.Combobox(filt, textvariable=svc_var, values=["All"], width=12, state="readonly")
    svc_box.pack(side="left", padx=(6, 12))
    history_var = tk.BooleanVar(value=False)
    ttk.Checkbutton(filt, text="History (downloaded only)", variable=history_var).pack(side="left", padx=(4, 0))

    cols = ("kind", "service", "title", "size", "status", "created", "left", "url")
    tree_host = ttk.Frame(frm)
    tree = ttk.Treeview(tree_host, columns=cols, show="headings", height=8)
    configure_tree_tags(tree)
    for c, w, label, stretch in (
        ("kind", 60, "Kind", False),
        ("service", 75, "Service", False),
        ("title", 120, "Title", True),
        ("size", 70, "Size", False),
        ("status", 70, "Status", False),
        ("created", 85, "Created", False),
        ("left", 62, "Days left", False),
        ("url", 170, "Link", True),
    ):
        tree.heading(c, text=label)
        tree.column(c, width=w, stretch=stretch)
    tree_host.grid(row=2, column=0, sticky="nsew")
    tree_host.rowconfigure(0, weight=1)
    tree_host.columnconfigure(0, weight=1)
    tree.grid(row=0, column=0, sticky="nsew")
    sb = ttk.Scrollbar(tree_host, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    sb.grid(row=0, column=1, sticky="ns")
    make_block_resizable(tree_host)

    status = tk.StringVar(value="")
    ttk.Label(frm, textvariable=status).grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def refresh() -> None:
        configure_tree_tags(tree)
        for iid in tree.get_children():
            tree.delete(iid)
        items = link_history() if history_var.get() else load_links()
        # refresh the service filter choices
        svcs = ["All"] + sorted({it.get("service", "") for it in load_links() if it.get("service")})
        if svc_box.cget("values") != svcs:
            svc_box.configure(values=svcs)
            if svc_var.get() not in svcs:
                svc_var.set("All")
        needle = search_var.get().strip().lower()
        kind_f = kind_var.get()
        svc_f = svc_var.get()
        expired_n = warn_n = 0
        shown = 0
        for i, it in enumerate(items):
            if kind_f != "All" and it.get("kind", "") != kind_f:
                continue
            if svc_f != "All" and it.get("service", "") != svc_f:
                continue
            if needle and not (needle in (it.get("url") or "").lower() or needle in (it.get("title") or "").lower() or needle in (it.get("service") or "").lower()):
                continue
            left = days_left(it)
            exp = it.get("expiry_days") or 0
            base = "even" if i % 2 == 0 else "odd"
            if exp > 0 and left == 0:
                tag = f"{base}-expired"
                left_txt = "EXPIRED"
                expired_n += 1
            elif exp > 0 and left <= 7:
                tag = f"{base}-warn"
                left_txt = f"⚠ {left}d"
                warn_n += 1
            else:
                tag = base
                left_txt = "n/a" if exp == 0 else f"{left}d"
            size = it.get("size") or 0
            status_txt = "downloaded" if it.get("downloaded") else "listed"
            tree.insert("", "end", values=(
                it.get("kind", ""),
                it.get("service", ""),
                (it.get("title") or "")[:40],
                _fmt(size) if size else "",
                status_txt,
                (it.get("created") or "")[:16].replace("T", " "),
                left_txt,
                it.get("url", ""),
            ), tags=(tag,))
            shown += 1
        extra = f"   ({expired_n} expired, {warn_n} expiring within 7 days)" if (expired_n or warn_n) else ""
        view = "history" if history_var.get() else "all"
        status.set(f"{shown} of {len(items)} links shown ({view}){extra}")

    def copy_sel() -> None:
        sel = tree.selection()
        if not sel:
            return
        url = tree.item(sel[0], "values")[-1]
        root.clipboard_clear()
        root.clipboard_append(url)
        status.set("Copied")

    def remove_sel() -> None:
        sel = tree.selection()
        if not sel:
            return
        url = tree.item(sel[0], "values")[-1]
        if confirm_var.get() and not messagebox.askyesno("Remove link", f"Remove this link from the index?\n\n{url}"):
            return
        items = [it for it in load_links() if it.get("url") != url]
        save_links(items)
        refresh()

    def open_sel() -> None:
        sel = tree.selection()
        if not sel:
            return
        url = tree.item(sel[0], "values")[-1]
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception:
            pass

    def scan_links() -> None:
        win = tk.Toplevel(root)
        win.title("Scan downloaded links")
        win.geometry("640x420")
        win.configure(bg=T("bg"))
        ttk.Label(win, text="Paste links, one per line. Scans several at once and fills size + date.").pack(anchor="w", padx=12, pady=(12, 4))
        box = tk.Text(win, height=14, bg=T("log"), fg=T("log_fg"), insertbackground=T("fg"), font=("Consolas", 10), relief="flat", wrap="none")
        box.pack(fill="both", expand=True, padx=12, pady=4)

        def do_scan() -> None:
            raw = box.get("1.0", "end")
            urls = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
            if not urls:
                status.set("Nothing to scan")
                return
            status.set(f"Scanning {len(urls)} links in parallel...")
            win.destroy()

            def one(u: str) -> None:
                try:
                    if "transfer.it" in u or (len(u) >= 12 and "/" not in u):
                        xh = parse_xh(u)
                        nodes = list_nodes(xh)
                        created = link_created_ts(nodes)
                        files = build_files(nodes)
                        total = sum(f["size"] for f in files)
                        add_link(
                            u if u.startswith("http") else f"https://transfer.it/t/{xh}",
                            "download", "transfer.it", created=created, expiry_days=90,
                            note="scanned", size=total,
                        )
                    elif "mega.nz" in u or "mega.co.nz" in u:
                        try:
                            _node, files = mega_public_files(u)
                            total = sum(f["size"] for f in files)
                        except Exception:
                            total = 0
                        add_link(u, "download", "mega", expiry_days=90, note="scanned", size=total)
                    elif "archive.org" in u:
                        add_link(u, "download", "archive.org", expiry_days=0, note="scanned")
                    else:
                        add_link(u, "download", "other", expiry_days=90, note="scanned")
                except Exception:
                    add_link(u, "download", "unknown", expiry_days=90, note="scanned, no date")

            def work() -> None:
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=min(6, max(1, len(urls)))) as pool:
                    list(pool.map(one, urls))
                root.after(0, lambda: (refresh(), status.set(f"Scanned {len(urls)} links")))

            mk_thread(work).start()

        bt = ttk.Frame(win)
        bt.pack(fill="x", padx=12, pady=8)
        ttk.Button(bt, text="Scan", command=do_scan).pack(side="left")
        ttk.Button(bt, text="Cancel", command=win.destroy).pack(side="left", padx=8)

    def remove_expired() -> None:
        items = load_links()
        keep = [it for it in items if not (int(it.get("expiry_days") or 0) > 0 and days_left(it) == 0)]
        removed = len(items) - len(keep)
        if not removed:
            status.set("No expired links")
            return
        if not confirm_var.get() or messagebox.askyesno("Remove expired", f"Remove {removed} expired link(s) from the index?"):
            save_links(keep)
            refresh()
            status.set(f"Removed {removed} expired link(s)")

    def recheck_links() -> None:
        """Re-verify every indexed link in parallel; flag dead ones, update sizes."""
        items = load_links()
        if not items:
            status.set("Nothing to check")
            return
        status.set(f"Re-checking {len(items)} links...")
        results: dict[str, str] = {}
        lock = threading.Lock()

        def one(it: dict) -> None:
            url = it.get("url", "")
            svc = it.get("service", "")
            ok = None
            size = None
            try:
                if "transfer.it" in url or (svc == "transfer.it"):
                    xh = parse_xh(url)
                    nodes = list_nodes(xh)
                    files = build_files(nodes)
                    ok = True
                    size = sum(f["size"] for f in files)
                elif "mega.nz" in url or "mega.co.nz" in url or svc == "mega":
                    _node, files = mega_public_files(url)
                    ok = True
                    size = sum(f["size"] for f in files)
                elif "archive.org" in url or svc == "archive.org":
                    ok = True
                elif "gofile.io" in url or svc == "gofile":
                    ok = True
                else:
                    ok = True  # unknown service: assume alive
            except Exception:  # noqa: BLE001
                ok = False
            with lock:
                results[url] = "ok" if ok else "dead"
                if size is not None:
                    results[url + "|size"] = size

        def work() -> None:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=min(8, max(1, len(items)))) as pool:
                list(pool.map(one, items))

            def apply() -> None:
                cur = load_links()
                dead = alive = 0
                for it in cur:
                    r = results.get(it.get("url", ""))
                    if r == "dead":
                        it["dead"] = True
                        dead += 1
                    elif r == "ok":
                        it["dead"] = False
                        alive += 1
                        sz = results.get(it.get("url", "") + "|size")
                        if sz:
                            it["size"] = int(sz)
                save_links(cur)
                refresh()
                status.set(f"Re-checked {len(cur)} links: {alive} alive, {dead} dead")

            root.after(0, apply)

        mk_thread(work).start()

    def show_duplicates() -> None:
        dupes = find_duplicate_links()
        win = tk.Toplevel(root)
        win.title("Duplicate files")
        win.geometry("560x420")
        win.configure(bg=T("bg"))
        if not dupes:
            ttk.Label(win, text="No duplicate files found in the index.").pack(padx=16, pady=16)
            ttk.Button(win, text="Close", command=win.destroy).pack(pady=(0, 12))
            return
        ttk.Label(win, text=f"{len(dupes)} file size+name matches across different links:").pack(anchor="w", padx=12, pady=(12, 4))
        box = tk.Text(win, height=16, bg=T("log"), fg=T("log_fg"), insertbackground=T("fg"), font=("Consolas", 10), relief="flat", wrap="word")
        box.pack(fill="both", expand=True, padx=12, pady=4)
        box.insert("1.0", "\n".join(dupes))
        box.configure(state="disabled")
        ttk.Button(win, text="Close", command=win.destroy).pack(pady=8)

    def do_export() -> None:
        path = export_links_csv()
        if path:
            status.set(f"Exported to {path}")

    def do_import() -> None:
        before = len(load_links())
        import_links_csv(frm)
        refresh()
        status.set(f"Index now has {len(load_links())} links (was {before})")

    def pack_selected() -> None:
        sel = tree.selection()
        if not sel:
            status.set("Select links first (Ctrl+click for several), then Pack.")
            return
        urls = [tree.item(iid, "values")[-1] for iid in sel]
        export_suqp(frm, urls)

    # buttons that wrap onto new lines as the window narrows - a fixed row
    # used to clip (and hide) the right-hand ones
    add_btn_row = add_wrap_buttons(frm, pady=(8, 0))
    add_btn_row("Copy", copy_sel)
    add_btn_row("Open", open_sel)
    add_btn_row("Remove", remove_sel)
    add_btn_row("Remove expired", remove_expired)
    add_btn_row("Scan links", scan_links)
    add_btn_row("Re-check", recheck_links)
    add_btn_row("Duplicates", show_duplicates)
    add_btn_row("Refresh", refresh)
    add_btn_row("Export", do_export)
    add_btn_row("Import", do_import)
    add_btn_row("Pack...", lambda: pack_selected())
    add_btn_row("Open pack", lambda: import_suqp(frm))
    add_btn_row("Resume scan", lambda: resume_scan_dialog(frm))
    add_btn_row("Rename...", lambda: batch_rename_dialog(frm))

    # live filtering as you type / pick
    search_var.trace_add("write", lambda *_: refresh())
    kind_var.trace_add("write", lambda *_: refresh())
    svc_var.trace_add("write", lambda *_: refresh())
    history_var.trace_add("write", lambda *_: refresh())
    # refreshed when a pack import adds links from the dialog
    frm.bind("<<LinksChanged>>", lambda _e: refresh())

    refresh()
    def tick() -> None:
        refresh()
        root.after(60_000, tick)
    root.after(60_000, tick)


# --- TitanCloud (titancloud.site/zfile) ---------------------------------------
#
# The site gates every share behind a small proof-of-work (reverse-engineered
# from the Next.js chunks, verified live 2026-12):
#   1. GET the /zfile/<id> page; it sets cookies tc_gate + tc_pow="challenge:diff".
#   2. Solve: find a base-36 number r in [0, 200000) whose SHA-256("challenge:r")
#      starts with `diff` zero nibbles.
#   3. POST {file_id, t, pow, ent} to /api/files/process (same cookies).
#   4. The reply carries the real download URL on a Cloudflare Workers host.
#      NOTE: that host only honours Range requests starting at 0 (bytes=0-N ->
#      206). Any other offset silently returns the whole file with 200, so
#      segmented/parallel downloads are impossible and mid-file resume can't
#      work. HEAD is rejected with 400; size comes from a bytes=0-0 probe.

TC_BASE = "https://titancloud.site"
_TC_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
_TC_B36 = "0123456789abcdefghijklmnopqrstuvwxyz"


def _tc_b36(n: int) -> str:
    if n == 0:
        return "0"
    out = ""
    while n:
        n, r = divmod(n, 36)
        out = _TC_B36[r] + out
    return out


def _tc_pow_ok(digest: bytes, diff: int) -> bool:
    full = diff // 2
    if any(digest[i] != 0 for i in range(full)):
        return False
    if diff % 2 == 1 and digest[full] >> 4 != 0:
        return False
    return True


def _tc_solve_pow(challenge: str, diff: int) -> str:
    """Brute-force the PoW solution (same search space as the site's JS)."""
    import hashlib
    import random
    start = random.randrange(200_000)
    for e in range(200_000):
        s = _tc_b36((start + e) % 200_000)
        digest = hashlib.sha256(f"{challenge}:{s}".encode()).digest()
        if _tc_pow_ok(digest, diff):
            return s
    return "max_attempts_exceeded"


def tc_parse_id(url: str) -> str:
    """Accept a full zfile URL or a bare 16-hex file id."""
    url = (url or "").strip()
    m = re.search(r"titancloud\.site/zfile/([0-9a-f]{16})", url, re.I)
    if m:
        return m.group(1).lower()
    m = re.fullmatch(r"[0-9a-f]{16}", url, re.I)
    if m:
        return m.group(0).lower()
    raise ValueError("not a titancloud.site/zfile/ link (or 16-char file id)")


def tc_resolve(file_id: str) -> dict:
    """Run the gate flow and return {name, size, url} for the share."""
    import http.cookiejar
    import json as _json
    import urllib.parse

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.addheaders = [("User-Agent", _TC_UA)]

    def page_cookies() -> str:
        req = urllib.request.Request(f"{TC_BASE}/zfile/{file_id}",
                                     headers={"Referer": TC_BASE + "/"})
        with opener.open(req, timeout=60) as r:
            r.read(4096)
        for c in jar:
            if c.name == "tc_pow":
                return urllib.parse.unquote(c.value or "")
        return ""

    def post(payload: dict) -> dict:
        data = _json.dumps(payload).encode()
        req = urllib.request.Request(f"{TC_BASE}/api/files/process", data=data,
                                     headers={"User-Agent": _TC_UA,
                                              "Content-Type": "application/json",
                                              "Origin": TC_BASE,
                                              "Referer": f"{TC_BASE}/zfile/{file_id}"})
        with opener.open(req, timeout=120) as r:
            return _json.loads(r.read().decode("utf-8", "replace"))

    last_exc: Exception | None = None
    for attempt in range(3):
        tc_pow = page_cookies()
        if not tc_pow:
            time.sleep(0.3)
            continue
        challenge, _, diff_s = tc_pow.partition(":")
        try:
            diff = int(diff_s) if diff_s.isdigit() else 3
        except ValueError:
            diff = 3
        sol = _tc_solve_pow(challenge, diff)
        if sol == "max_attempts_exceeded":
            raise RuntimeError("TitanCloud proof-of-work failed (too hard)")
        payload = {"file_id": file_id,
                   "t": int(time.time()),
                   "pow": sol,
                   "ent": 8}
        try:
            res = post(payload)
        except urllib.error.HTTPError as exc:
            if exc.code == 403:  # gate wants a fresh attempt
                last_exc = exc
                time.sleep(0.3)
                continue
            raise
        if res.get("success") and (res.get("downloadUrl") or res.get("rawWorkerUrl")):
            url = res.get("downloadUrl") or res.get("rawWorkerUrl")
            info = res.get("fileInfo") or {}
            name = safe_name(str(info.get("name") or f"titancloud_{file_id}"))
            size = 0
            try:  # real byte size comes from the storage host, not the page
                head = urllib.request.Request(url, method="HEAD",
                                              headers={"User-Agent": _TC_UA})
                with urllib.request.urlopen(head, timeout=60) as r:
                    size = int(r.headers.get("Content-Length") or 0)
            except Exception:  # noqa: BLE001
                pass
            return {"name": name, "size": size, "url": url}
        last_exc = RuntimeError(str(res.get("error") or "TitanCloud refused the link"))
        time.sleep(0.4)
    raise last_exc or RuntimeError("TitanCloud resolve failed")


def tc_download(url: str, dest: Path, conns: int, progress, cancel: threading.Event | None,
                known_size: int = 0) -> str:
    """Single-stream download.

    The mkvbase storage host only honours Range requests that start at 0;
    any other offset silently returns the entire file (HTTP 200), which would
    corrupt a segmented download. So: one connection, restart-from-zero on
    failure, no mid-file resume. HEAD is rejected (400), so size comes from
    known_size (tc_resolve already fetched it) or a bytes=0-0 probe.
    """
    part = dest.with_name(dest.name + ".part")
    size = int(known_size or 0)
    if not size:
        try:
            probe = urllib.request.Request(url, headers={"User-Agent": _TC_UA,
                                                         "Range": "bytes=0-0"})
            with urllib.request.urlopen(probe, timeout=60) as r:
                total = (r.headers.get("Content-Range") or "").rpartition("/")[2]
                size = int(total) if total.isdigit() else 0
        except Exception:  # noqa: BLE001
            size = 0
    if not size:
        raise OSError("could not determine file size")
    if dest.exists() and dest.stat().st_size == size:
        progress.add(size)
        return "skip"
    if part.exists() and part.stat().st_size == size:
        os.replace(part, dest)
        progress.add(size)
        return "skip"

    dest.parent.mkdir(parents=True, exist_ok=True)
    last: Exception | None = None
    for attempt in range(3):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _TC_UA})
            got = 0
            with urllib.request.urlopen(req, timeout=180) as r, open(part, "wb") as fh:
                while True:
                    if cancel is not None and cancel.is_set():
                        raise Cancelled()
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    fh.write(chunk)
                    progress.add(len(chunk))
                    got += len(chunk)
            if got != size:
                raise OSError(f"short read: {got}/{size} bytes")
            os.replace(part, dest)
            return "ok"
        except Cancelled:
            # partial file is useless without Range resume - don't leave 3 GB of junk
            try:
                part.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        except Exception as exc:  # noqa: BLE001
            last = exc
            try:
                part.unlink(missing_ok=True)
            except OSError:
                pass
            time.sleep(1.0 * (attempt + 1))
    raise OSError(f"download failed after 3 attempts: {last}")


def build_titancloud(parent) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = parent.winfo_toplevel()
    path_file = (APP_DIR / ".titan_path.txt")
    saved = path_file.read_text(encoding="utf-8").strip() if path_file.exists() else ""
    path_var = tk.StringVar(value=saved)
    status_var = tk.StringVar(value="Paste one or more titancloud.site/zfile/ links, one per line.")
    speed_var = tk.StringVar(value="Speed: idle")
    state = {"cancel": None, "thread": None, "progress": None, "cur": None}
    uiq: queue.Queue = queue.Queue()
    file_rows: dict[str, str] = {}  # file name -> tree item id
    entries: dict[str, dict] = {}   # file name -> {"size", "url", "status"}

    frm = ttk.Frame(parent, padding=14)
    frm.pack(fill="both", expand=True)
    frm.columnconfigure(1, weight=1)

    ttk.Label(frm, text="Links (one per line)").grid(row=0, column=0, sticky="nw", pady=4)
    links_wrap = ttk.Frame(frm)
    links_wrap.grid(row=0, column=1, columnspan=2, sticky="nsew", pady=4)
    links_wrap.columnconfigure(0, weight=1)
    make_block_resizable(links_wrap)
    box = tk.Text(
        links_wrap, height=3, bg=T("entry"), fg=T("fg"), insertbackground=T("fg"),
        font=("Consolas", 10), relief="flat", wrap="none",
        highlightthickness=1, highlightbackground=T("hilite"),
    )
    box.grid(row=0, column=0, sticky="nsew")
    box_sb = ttk.Scrollbar(links_wrap, orient="vertical", command=box.yview)
    box.configure(yscrollcommand=box_sb.set)
    box_sb.grid(row=0, column=1, sticky="ns")

    ttk.Label(frm, text="Save to").grid(row=1, column=0, sticky="w", pady=4)
    ttk.Entry(frm, textvariable=path_var).grid(row=1, column=1, sticky="ew", pady=4)

    def choose() -> None:
        start = path_var.get().strip() or str(Path.home())
        chosen = filedialog.askdirectory(
            title="Folder for TitanCloud downloads",
            initialdir=start if Path(start).is_dir() else str(Path.home()),
            parent=root,
        )
        if chosen:
            path_var.set(chosen)
            try:
                path_file.write_text(chosen, encoding="utf-8")
            except OSError:
                pass

    ttk.Button(frm, text="Choose folder", command=choose).grid(row=1, column=2, padx=(8, 0), pady=4)

    opt = ttk.Frame(frm)
    opt.grid(row=2, column=0, columnspan=3, sticky="w", pady=6)
    ttk.Label(opt, text="Single-stream download (the storage host only serves from offset 0).").pack(side="left")
    ttk.Label(opt, text="The gate proof-of-work is solved automatically; files land next to the link name.").pack(side="left")

    btns = ttk.Frame(frm)
    btns.grid(row=3, column=0, columnspan=3, sticky="w", pady=(2, 6))
    add_btn = ttk.Button(btns, text="Add to list")
    add_btn.pack(side="left", padx=(0, 8))
    dl_btn = ttk.Button(btns, text="Download", style="Accent.TButton")
    dl_btn.pack(side="left", padx=(0, 8))
    stop_btn = ttk.Button(btns, text="Stop", state="disabled")
    stop_btn.pack(side="left")

    ttk.Label(frm, text="File list").grid(row=4, column=0, sticky="w", pady=(10, 2))
    listbtns = ttk.Frame(frm)
    listbtns.grid(row=4, column=2, sticky="e", pady=(10, 2))
    rm_btn = ttk.Button(listbtns, text="Remove selected", width=15)
    rm_btn.pack(side="left", padx=(0, 6))
    clr_btn = ttk.Button(listbtns, text="Clear list", width=10)
    clr_btn.pack(side="left")
    files_wrap = ttk.Frame(frm)
    files_wrap.grid(row=5, column=0, columnspan=3, sticky="nsew", pady=(0, 4))
    make_block_resizable(files_wrap)
    files_wrap.columnconfigure(0, weight=1)
    files_tree = ttk.Treeview(files_wrap, columns=("name", "size", "status"),
                              show="headings", height=4)
    files_tree.heading("name", text="File")
    files_tree.column("name", width=430, anchor="w", stretch=True)
    files_tree.heading("size", text="Size")
    files_tree.column("size", width=90, anchor="e")
    files_tree.heading("status", text="Status")
    files_tree.column("status", width=160, anchor="w")
    files_tree.grid(row=0, column=0, sticky="nsew")
    files_sb = ttk.Scrollbar(files_wrap, orient="vertical", command=files_tree.yview)
    files_tree.configure(yscrollcommand=files_sb.set)
    files_sb.grid(row=0, column=1, sticky="ns")

    log_host = ttk.Frame(frm)
    log = tk.Text(log_host, height=5, bg=T("log"), fg=T("log_fg"), insertbackground=T("fg"),
                  font=("Consolas", 10), relief="flat", wrap="word")
    log_host.grid(row=6, column=0, columnspan=3, sticky="nsew", pady=8)
    log_host.rowconfigure(0, weight=1)
    log_host.columnconfigure(0, weight=1)
    log.grid(row=0, column=0, sticky="nsew")
    frm.rowconfigure(6, weight=1)
    make_block_resizable(log_host)
    bar = ttk.Progressbar(frm, mode="determinate", maximum=100)
    _vista_bar(bar)
    bar.grid(row=7, column=0, columnspan=3, sticky="ew")
    ttk.Label(frm, textvariable=speed_var, font=("Segoe UI", 12)).grid(row=8, column=0, columnspan=3, sticky="w")
    ttk.Label(frm, textvariable=status_var).grid(row=9, column=0, columnspan=3, sticky="w")

    def write(text: str) -> None:
        log.insert("end", text + "\n")
        log.see("end")

    def upsert_file(name: str, size_txt: str, status: str) -> None:
        iid = file_rows.get(name)
        if iid is None:
            iid = files_tree.insert("", "end", values=(name, size_txt, status))
            file_rows[name] = iid
        else:
            files_tree.item(iid, values=(name, size_txt, status))
        files_tree.see(iid)

    def set_busy(busy: bool) -> None:
        for b in (add_btn, dl_btn, rm_btn, clr_btn):
            b.configure(state="disabled" if busy else "normal")
        stop_btn.configure(state="normal" if busy else "disabled")

    def remove_selected() -> None:
        for iid in files_tree.selection():
            vals = files_tree.item(iid, "values")
            if vals:
                name = vals[0]
                file_rows.pop(name, None)
                entries.pop(name, None)
            files_tree.delete(iid)

    def clear_list() -> None:
        files_tree.delete(*files_tree.get_children())
        file_rows.clear()
        entries.clear()

    def get_links() -> list[str]:
        out: list[str] = []
        for line in box.get("1.0", "end").splitlines():
            u = line.strip()
            if u and not u.startswith("#") and u not in out:
                out.append(u)
        return out

    def pump() -> None:
        try:
            while True:
                kind, payload = uiq.get_nowait()
                if kind == "write":
                    write(payload)
                elif kind == "status":
                    status_var.set(payload)
                elif kind == "file":
                    upsert_file(*payload)
                elif kind == "entry":
                    name, data = payload
                    entries[name] = data
                elif kind == "phase":
                    if payload == "dl":
                        bar.stop()
                        bar.configure(mode="determinate", maximum=100)
                        bar["value"] = 0
                elif kind == "finish_add":
                    n_ok, n_bad = payload
                    bar.stop()
                    status_var.set(f"{n_ok} link(s) added to the list."
                                   if n_ok else "Nothing added.")
                    set_busy(False)
                elif kind == "finish":
                    done_line, failed_n, stopped = payload
                    bar.stop()
                    bar["value"] = 0 if stopped else 100
                    status_var.set(done_line)
                    if failed_n:
                        write(f"{failed_n} failed (see titancloud_errors.log next to the app).")
                    elif not stopped:
                        write("Done.")
                    set_busy(False)
                elif kind == "error":
                    write(f"error: {payload}")
                    set_busy(False)
                    messagebox.showerror("TitanCloud", str(payload))
        except queue.Empty:
            pass
        root.after(200, pump)

    root.after(200, pump)

    def add_to_list() -> None:
        urls = get_links()
        if not urls:
            messagebox.showinfo("Links", "Paste at least one titancloud.site/zfile/ link.")
            return
        set_busy(True)
        set_tab_status("TitanCloud", "busy")
        status_var.set(f"Resolving {len(urls)} link(s)...")
        cancel = threading.Event()
        state["cancel"] = cancel
        state["progress"] = None
        state["cur"] = None
        bar.stop()
        bar.configure(mode="indeterminate", maximum=100)
        bar.start(15)  # animated while links resolve (proof-of-work)

        def add_work() -> None:
            ok_n = bad_n = 0
            try:
                for i, u in enumerate(urls, 1):
                    if cancel.is_set():
                        break
                    uiq.put(("status", f"Resolving link {i}/{len(urls)} (solving proof-of-work)..."))
                    try:
                        info = tc_resolve(tc_parse_id(u))
                    except Exception as exc:  # noqa: BLE001
                        bad_n += 1
                        uiq.put(("write", f"[fail] {u}: {exc}"))
                        continue
                    add_link(u, "download", "titancloud", title=info["name"],
                             expiry_days=0, note="titancloud tab", downloaded=True,
                             size=info.get("size", 0))
                    fsize = int(info.get("size") or 0)
                    uiq.put(("file", (info["name"], _fmt(fsize), "ready")))
                    uiq.put(("entry", (info["name"], {"size": fsize, "url": info["url"],
                                                      "status": "ready"})))
                    uiq.put(("write", f"[ok] {info['name']}  ({_fmt(fsize)})"))
                    ok_n += 1
            except Exception as exc:  # noqa: BLE001
                log_error("titancloud", str(exc))
                uiq.put(("error", str(exc)))
                return
            uiq.put(("finish_add", (ok_n, bad_n)))

        state["thread"] = mk_thread(add_work)
        state["thread"].start()

    def run() -> None:
        ready = [n for n, d in entries.items() if d.get("status") == "ready"]
        if not ready:
            messagebox.showinfo("File list",
                                "Nothing is 'ready' in the list.\n"
                                "Paste links and press Add to list.")
            return
        folder = path_var.get().strip()
        if not folder:
            choose()
            folder = path_var.get().strip()
            if not folder:
                return
        set_busy(True)
        set_tab_status("TitanCloud", "busy")
        job_start("TitanCloud", "titancloud download")
        log.delete("1.0", "end")
        status_var.set(f"Downloading {len(ready)} file(s)...")
        cancel = threading.Event()
        state["cancel"] = cancel
        state["progress"] = None
        speed_var.set("Speed: idle")
        state["cur"] = None
        bar.stop()
        bar.configure(mode="determinate", maximum=100)
        bar["value"] = 0

        def work() -> None:
            bad: list[str] = []

            class _Tap:
                """Forwards progress.add to the global bar and counts one file's bytes."""
                inner = None
                n = 0
                _mt = time.monotonic()
                _mn = 0
                _last = 0.0
                def add(self, k: int) -> None:
                    self.inner.add(k)
                    self.n += k
                def speed(self) -> float:
                    """This file's current bytes/s, sampled like Progress.sample."""
                    now = time.monotonic()
                    dt = now - self._mt
                    if dt < 0.4:
                        return self._last
                    self._last = (self.n - self._mn) / max(dt, 0.001)
                    self._mt, self._mn = now, self.n
                    return self._last

            try:
                jobs: list[tuple[dict, Path, str]] = []
                for name in ready:
                    d = entries.get(name)
                    if not d:
                        continue
                    jobs.append(({"name": name, "size": d["size"], "url": d["url"]},
                                 Path(folder) / name, d["url"]))

                if jobs:
                    uiq.put(("phase", "dl"))
                    total = sum(int(info.get("size") or 0) for info, _d, _u in jobs)
                    progress = Progress(total)
                    state["progress"] = progress
                    uiq.put(("write", f"Downloading {len(jobs)} file(s), {_fmt(total)}"))
                    for info, dest, u in jobs:
                        if cancel.is_set():
                            break
                        fsize = int(info.get("size") or 0)
                        tap = _Tap()
                        tap.inner = progress
                        state["cur"] = (info["name"], tap, fsize)
                        uiq.put(("status", f"Downloading {info['name']}"))
                        uiq.put(("file", (info["name"], _fmt(fsize), "downloading 0%")))
                        try:
                            st = tc_download(info["url"], dest, 1, tap, cancel,
                                             known_size=fsize)
                            session_note(st == "ok", fsize if st == "ok" else 0)
                            uiq.put(("write", f"[{st}] {dest.name}"))
                            state["cur"] = None
                            uiq.put(("file", (info["name"], _fmt(fsize),
                                              "done" if st == "ok" else st)))
                        except Cancelled:
                            state["cur"] = None
                            uiq.put(("file", (info["name"], _fmt(fsize), "stopped")))
                            break
                        except Exception as exc:  # noqa: BLE001
                            bad.append(dest.name)
                            uiq.put(("write", f"[fail] {dest.name}: {exc}"))
                            state["cur"] = None
                            uiq.put(("file", (info["name"], _fmt(fsize), "failed")))
                            if info["name"] in entries:
                                entries[info["name"]]["status"] = "failed"
                    stopped = cancel.is_set()
                    uiq.put(("finish", ("Stopped. Partial file discarded (no resume support)." if stopped
                                        else progress.line("done"), len(bad), stopped)))
                else:
                    uiq.put(("finish", ("Nothing to download.", len(bad), cancel.is_set())))
                set_tab_status("TitanCloud", "fail" if bad else "ok")
                toast("TitanCloud downloads complete" if not bad
                      else f"TitanCloud done with {len(bad)} failure(s)",
                      "fail" if bad else "ok")
                if bad:
                    try:
                        with (APP_DIR / "titancloud_errors.log").open("a", encoding="utf-8") as fh:
                            fh.write(f"# {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
                            for u in bad:
                                fh.write(u + "\n")
                    except OSError:
                        pass
            except Exception as exc:  # noqa: BLE001
                import traceback
                log_error("titancloud", str(exc))
                set_tab_status("TitanCloud", "fail")
                try:
                    (APP_DIR / "titancloud_errors.log").write_text(traceback.format_exc(), encoding="utf-8")
                except OSError:
                    pass
                uiq.put(("error", str(exc)))

        state["thread"] = mk_thread(work)
        state["thread"].start()

        def tick() -> None:
            progress = state.get("progress")
            if progress is not None:
                pct, avg, current = progress.sample()
                bar["value"] = pct
                speed_var.set(f"Speed: {_fmt(current)}/s  (avg {_fmt(avg)}/s)")
            cur = state.get("cur")
            if cur:
                cname, tap, fsize = cur
                iid = file_rows.get(cname)
                if iid is not None:
                    p = min(100, tap.n * 100 // fsize) if fsize else 0
                    sp = tap.speed()
                    files_tree.item(iid, values=(cname, _fmt(fsize),
                                                 f"downloading {p}%" + (f"  ·  {_fmt(sp)}/s" if sp > 1 else "")))
            if state["thread"] is not None and state["thread"].is_alive():
                root.after(400, tick)

        tick()

    add_btn.configure(command=add_to_list)
    dl_btn.configure(command=run)
    rm_btn.configure(command=remove_selected)
    clr_btn.configure(command=clear_list)
    stop_btn.configure(command=lambda: state["cancel"] and state["cancel"].set())
    ttk.Label(frm, text="_Suq", foreground=T("disabled"), font=("Segoe UI", 9)).grid(
        row=10, column=0, columnspan=3, sticky="se", pady=(8, 0))


# --- Quick Downloads -------------------------------------------------------------
# One paste box for every host: transfer.it, gofile, titancloud, archive.org.
# Each pasted link resolves (API / proof-of-work / metadata) into one or more file
# rows; Download walks the rows and dispatches to the matching engine. Mega is
# deliberately absent (its key/token flow needs the dedicated tab).

HOST_NICE = {"ti": "transfer.it", "gf": "gofile", "tc": "titancloud", "ar": "archive.org"}


def quick_host(url: str) -> str:
    """Detect which engine a pasted line belongs to. '' = unknown."""
    u = (url or "").strip()
    low = u.lower()
    if "transfer.it" in low:
        return "ti"
    if "gofile.io" in low:
        return "gf"
    if "titancloud.site" in low or re.fullmatch(r"[0-9a-f]{16}", low):
        return "tc"
    if "archive.org" in low:
        return "ar"
    if re.fullmatch(r"[A-Za-z0-9]{12}", u):  # bare transfer.it handle
        return "ti"
    return ""


def ar_item_id(url: str) -> str:
    text = url.strip().rstrip("/")
    for mark in ("/details/", "/download/"):
        if mark in text:
            text = text.split(mark, 1)[1]
            break
    text = text.split("?", 1)[0].split("#", 1)[0].split("/", 1)[0]
    if not text or text in ("archive.org", "www.archive.org"):
        raise ValueError("paste an archive.org/details/ or /download/ link")
    return text


def ar_list_item(ident: str) -> tuple[str, list[dict]]:
    req = urllib.request.Request(
        f"https://archive.org/metadata/{ident}",
        headers={"User-Agent": UA, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = json.loads(resp.read().decode())
    meta = data.get("metadata") or {}
    title = meta.get("title") or ident
    if isinstance(title, list):
        title = title[0]
    files = []
    for f in data.get("files") or []:
        name = f.get("name") or ""
        if not name or name.startswith("_") or "/" in name.replace("\\", "/").split("/", 1)[0] and name.endswith((".xml", ".sqlite", ".torrent")):
            continue
        size = int(f.get("size") or 0)
        files.append({
            "name": name,
            "size": size,
            "format": f.get("format") or "",
            "url": f"https://archive.org/download/{ident}/{urllib.parse.quote(name)}",
        })
    files.sort(key=lambda x: x["name"].lower())
    return str(title), files


def ar_download_one(item: dict, dest: Path, progress, cancel) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    size = int(item.get("size") or 0)
    if dest.exists() and size and dest.stat().st_size == size:
        progress.add(size, real=False)
        return "skip"
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(item["url"], headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as resp, open(part, "wb") as fh:
        while True:
            if cancel.is_set():
                raise Cancelled()
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            fh.write(chunk)
            progress.add(len(chunk))
    if size and part.stat().st_size != size:
        raise OSError(f"short file {part.stat().st_size} != {size}")
    os.replace(part, dest)
    return "ok"


def build_quick(parent) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = parent.winfo_toplevel()
    path_file = (APP_DIR / ".quick_path.txt")
    saved = path_file.read_text(encoding="utf-8").strip() if path_file.exists() else ""
    path_var = tk.StringVar(value=saved)
    status_var = tk.StringVar(value="Paste transfer.it, gofile.io, titancloud.site or archive.org links, one per line.")
    speed_var = tk.StringVar(value="Speed: idle")
    state = {"cancel": None, "thread": None, "progress": None, "cur": None}
    uiq: queue.Queue = queue.Queue()
    entries: dict[int, dict] = {}  # row id -> {"host", "name", "size", "status", "payload"}
    row_seq = [0]

    frm = ttk.Frame(parent, padding=14)
    frm.pack(fill="both", expand=True)
    frm.columnconfigure(1, weight=1)

    ttk.Label(frm, text="Links (one per line)").grid(row=0, column=0, sticky="nw", pady=4)
    links_wrap = ttk.Frame(frm)
    links_wrap.grid(row=0, column=1, columnspan=2, sticky="nsew", pady=4)
    links_wrap.columnconfigure(0, weight=1)
    make_block_resizable(links_wrap)
    box = tk.Text(
        links_wrap, height=3, bg=T("entry"), fg=T("fg"), insertbackground=T("fg"),
        font=("Consolas", 10), relief="flat", wrap="none",
        highlightthickness=1, highlightbackground=T("hilite"),
    )
    box.grid(row=0, column=0, sticky="nsew")
    box_sb = ttk.Scrollbar(links_wrap, orient="vertical", command=box.yview)
    box.configure(yscrollcommand=box_sb.set)
    box_sb.grid(row=0, column=1, sticky="ns")

    ttk.Label(frm, text="Save to").grid(row=1, column=0, sticky="w", pady=4)
    ttk.Entry(frm, textvariable=path_var).grid(row=1, column=1, sticky="ew", pady=4)

    def choose() -> None:
        start = path_var.get().strip() or str(Path.home())
        chosen = filedialog.askdirectory(
            title="Folder for Quick downloads",
            initialdir=start if Path(start).is_dir() else str(Path.home()),
            parent=root,
        )
        if chosen:
            path_var.set(chosen)
            try:
                path_file.write_text(chosen, encoding="utf-8")
            except OSError:
                pass

    ttk.Button(frm, text="Choose folder", command=choose).grid(row=1, column=2, padx=(8, 0), pady=4)

    opt = ttk.Frame(frm)
    opt.grid(row=2, column=0, columnspan=3, sticky="w", pady=6)
    ttk.Label(opt, text="Connections (transfer.it)").pack(side="left")
    conns_var = tk.IntVar(value=4)
    ttk.Spinbox(opt, from_=1, to=8, textvariable=conns_var, width=4).pack(side="left", padx=(6, 16))
    ttk.Label(opt, text="gofile, titancloud and archive.org download single-stream.").pack(side="left")

    btns = ttk.Frame(frm)
    btns.grid(row=3, column=0, columnspan=3, sticky="w", pady=(2, 6))
    add_btn = ttk.Button(btns, text="Add to list")
    add_btn.pack(side="left", padx=(0, 8))
    dl_btn = ttk.Button(btns, text="Download", style="Accent.TButton")
    dl_btn.pack(side="left", padx=(0, 8))
    stop_btn = ttk.Button(btns, text="Stop", state="disabled")
    stop_btn.pack(side="left")

    ttk.Label(frm, text="File list").grid(row=4, column=0, sticky="w", pady=(10, 2))
    listbtns = ttk.Frame(frm)
    listbtns.grid(row=4, column=2, sticky="e", pady=(10, 2))
    rm_btn = ttk.Button(listbtns, text="Remove selected", width=15)
    rm_btn.pack(side="left", padx=(0, 6))
    clr_btn = ttk.Button(listbtns, text="Clear list", width=10)
    clr_btn.pack(side="left")
    files_wrap = ttk.Frame(frm)
    files_wrap.grid(row=5, column=0, columnspan=3, sticky="nsew", pady=(0, 4))
    make_block_resizable(files_wrap)
    files_wrap.columnconfigure(0, weight=1)
    files_tree = ttk.Treeview(files_wrap, columns=("host", "name", "size", "status"),
                              show="headings", height=4)
    files_tree.heading("host", text="Host")
    files_tree.column("host", width=90, anchor="w")
    files_tree.heading("name", text="File")
    files_tree.column("name", width=370, anchor="w", stretch=True)
    files_tree.heading("size", text="Size")
    files_tree.column("size", width=85, anchor="e")
    files_tree.heading("status", text="Status")
    files_tree.column("status", width=140, anchor="w")
    files_tree.grid(row=0, column=0, sticky="nsew")
    files_sb = ttk.Scrollbar(files_wrap, orient="vertical", command=files_tree.yview)
    files_tree.configure(yscrollcommand=files_sb.set)
    files_sb.grid(row=0, column=1, sticky="ns")

    log_host = ttk.Frame(frm)
    log = tk.Text(log_host, height=5, bg=T("log"), fg=T("log_fg"), insertbackground=T("fg"),
                  font=("Consolas", 10), relief="flat", wrap="word")
    log_host.grid(row=6, column=0, columnspan=3, sticky="nsew", pady=8)
    log_host.rowconfigure(0, weight=1)
    log_host.columnconfigure(0, weight=1)
    log.grid(row=0, column=0, sticky="nsew")
    frm.rowconfigure(6, weight=1)
    make_block_resizable(log_host)
    bar = ttk.Progressbar(frm, mode="determinate", maximum=100)
    _vista_bar(bar)
    bar.grid(row=7, column=0, columnspan=3, sticky="ew")
    ttk.Label(frm, textvariable=speed_var, font=("Segoe UI", 12)).grid(row=8, column=0, columnspan=3, sticky="w")
    ttk.Label(frm, textvariable=status_var).grid(row=9, column=0, columnspan=3, sticky="w")

    def write(text: str) -> None:
        log.insert("end", text + "\n")
        log.see("end")

    def set_row(rid: int, status: str) -> None:
        e = entries.get(rid)
        if e is None:
            return
        files_tree.item(str(rid), values=(HOST_NICE[e["host"]], e["name"], _fmt(e["size"]), status))
        files_tree.see(str(rid))

    def set_busy(busy: bool) -> None:
        for b in (add_btn, dl_btn, rm_btn, clr_btn):
            b.configure(state="disabled" if busy else "normal")
        stop_btn.configure(state="normal" if busy else "disabled")

    def remove_selected() -> None:
        for iid in files_tree.selection():
            try:
                entries.pop(int(iid), None)
            except ValueError:
                pass
            files_tree.delete(iid)

    def clear_list() -> None:
        files_tree.delete(*files_tree.get_children())
        entries.clear()

    def get_links() -> list[str]:
        out: list[str] = []
        for line in box.get("1.0", "end").splitlines():
            u = line.strip()
            if u and not u.startswith("#") and u not in out:
                out.append(u)
        return out

    def pump() -> None:
        try:
            while True:
                kind, payload = uiq.get_nowait()
                if kind == "write":
                    write(payload)
                elif kind == "status":
                    status_var.set(payload)
                elif kind == "row":
                    rid, status = payload
                    set_row(rid, status)
                elif kind == "row_add":
                    e = payload
                    rid = row_seq[0]
                    row_seq[0] += 1
                    e["status"] = "ready"
                    entries[rid] = e
                    files_tree.insert("", "end", iid=str(rid),
                                      values=(HOST_NICE[e["host"]], e["name"], _fmt(e["size"]), "ready"))
                    files_tree.see(str(rid))
                elif kind == "phase":
                    if payload == "dl":
                        bar.stop()
                        bar.configure(mode="determinate", maximum=100)
                        bar["value"] = 0
                elif kind == "finish_add":
                    n_ok, n_bad = payload
                    bar.stop()
                    status_var.set(f"{n_ok} link(s) added to the list."
                                   if n_ok else "Nothing added.")
                    set_busy(False)
                elif kind == "finish":
                    done_line, failed_n, stopped = payload
                    bar.stop()
                    bar["value"] = 0 if stopped else 100
                    status_var.set(done_line)
                    if failed_n:
                        write(f"{failed_n} file(s) failed.")
                    elif not stopped:
                        write("Done.")
                    set_busy(False)
                elif kind == "error":
                    write(f"error: {payload}")
                    set_busy(False)
                    messagebox.showerror("Quick", str(payload))
        except queue.Empty:
            pass
        root.after(200, pump)

    root.after(200, pump)

    def add_to_list() -> None:
        urls = get_links()
        if not urls:
            messagebox.showinfo("Links", "Paste at least one link "
                                "(transfer.it, gofile.io, titancloud.site or archive.org).")
            return
        set_busy(True)
        set_tab_status("Quick", "busy")
        status_var.set(f"Resolving {len(urls)} link(s)...")
        cancel = threading.Event()
        state["cancel"] = cancel
        state["progress"] = None
        state["cur"] = None
        bar.stop()
        bar.configure(mode="indeterminate", maximum=100)
        bar.start(15)  # animated while links resolve

        def add_work() -> None:
            ok_n = bad_n = 0
            try:
                for i, u in enumerate(urls, 1):
                    if cancel.is_set():
                        break
                    uiq.put(("status", f"Resolving link {i}/{len(urls)}..."))
                    host = quick_host(u)
                    if not host:
                        bad_n += 1
                        uiq.put(("write", f"[fail] {u}: not a transfer.it / gofile / titancloud / archive.org link"))
                        continue
                    try:
                        if host == "ti":
                            hx = parse_xh(u)
                            nodes = list_nodes(hx)
                            created = link_created_ts(nodes)
                            files = build_files(nodes)
                            size = 0
                            for f in files:
                                f["src_xh"] = hx
                                size += int(f.get("size") or 0)
                                uiq.put(("row_add", {"host": "ti", "name": f["name"],
                                                     "size": int(f.get("size") or 0),
                                                     "payload": {"xh": hx, "item": f}}))
                            add_link(u, "download", "transfer.it", created=created, expiry_days=90,
                                     note="quick tab", downloaded=True, size=size)
                        elif host == "gf":
                            cid = gf_content_id(u)
                            token = gf_guest_token()
                            title, files = gf_tab_list(token, cid)
                            size = 0
                            for f in files:
                                size += int(f.get("size") or 0)
                                uiq.put(("row_add", {"host": "gf", "name": f["name"],
                                                     "size": int(f.get("size") or 0),
                                                     "payload": {"item": f, "title": title,
                                                                 "token": token}}))
                            add_link(u, "download", "gofile", expiry_days=0, note="quick tab",
                                     downloaded=True, size=size, title=title)
                        elif host == "tc":
                            info = tc_resolve(tc_parse_id(u))
                            uiq.put(("row_add", {"host": "tc", "name": info["name"],
                                                 "size": int(info.get("size") or 0),
                                                 "payload": {"url": info["url"]}}))
                            add_link(u, "download", "titancloud", expiry_days=0, note="quick tab",
                                     downloaded=True, size=int(info.get("size") or 0),
                                     title=info["name"])
                        else:  # ar
                            ident = ar_item_id(u)
                            title, files = ar_list_item(ident)
                            size = 0
                            for f in files:
                                size += int(f.get("size") or 0)
                                uiq.put(("row_add", {"host": "ar", "name": f["name"],
                                                     "size": int(f.get("size") or 0),
                                                     "payload": {"item": f, "ident": ident}}))
                            add_link(u, "download", "archive.org", title=title, expiry_days=0,
                                     note="quick tab", downloaded=True, size=size)
                        ok_n += 1
                        uiq.put(("write", f"[ok] {u}"))
                    except (Exception, SystemExit) as exc:  # noqa: BLE001
                        bad_n += 1
                        msg = str(exc) or "empty or unexpected response"
                        uiq.put(("write", f"[fail] {u}: {msg}"))
            except Exception as exc:  # noqa: BLE001
                log_error("quick", str(exc))
                uiq.put(("error", str(exc)))
                return
            uiq.put(("finish_add", (ok_n, bad_n)))

        state["thread"] = mk_thread(add_work)
        state["thread"].start()

    def run() -> None:
        ready = [rid for rid, e in entries.items() if e["status"] == "ready"]
        if not ready:
            messagebox.showinfo("File list",
                                "Nothing is 'ready' in the list.\n"
                                "Paste links and press Add to list.")
            return
        folder = path_var.get().strip()
        if not folder:
            choose()
            folder = path_var.get().strip()
            if not folder:
                return
        out = Path(folder)
        out.mkdir(parents=True, exist_ok=True)
        try:
            conns = max(1, int(conns_var.get()))
        except (tk.TclError, ValueError):
            conns = 4
        save_setting("quick_conns", conns)
        set_busy(True)
        set_tab_status("Quick", "busy")
        job_start("Quick", "quick download")
        log.delete("1.0", "end")
        status_var.set(f"Downloading {len(ready)} file(s)...")
        cancel = threading.Event()
        state["cancel"] = cancel
        speed_var.set("Speed: idle")
        state["cur"] = None
        bar.stop()
        bar.configure(mode="determinate", maximum=100)
        bar["value"] = 0

        def work() -> None:
            bad: list[str] = []

            class _Tap:
                """Forwards progress.add to the global bar and counts one file's bytes."""
                inner = None
                n = 0
                _mt = time.monotonic()
                _mn = 0
                _last = 0.0
                def add(self, k: int) -> None:
                    self.inner.add(k)
                    self.n += k
                def speed(self) -> float:
                    """This file's current bytes/s, sampled like Progress.sample."""
                    now = time.monotonic()
                    dt = now - self._mt
                    if dt < 0.4:
                        return self._last
                    self._last = (self.n - self._mn) / max(dt, 0.001)
                    self._mt, self._mn = now, self.n
                    return self._last

            try:
                total = sum(int(entries[rid]["size"]) for rid in ready)
                progress = Progress(total)
                state["progress"] = progress
                uiq.put(("phase", "dl"))
                uiq.put(("write", f"{len(ready)} file(s), {_fmt(total)}"))
                for rid in ready:
                    if cancel.is_set():
                        break
                    e = entries[rid]
                    host = e["host"]
                    p = e["payload"]
                    size = int(e["size"])
                    tap = _Tap()
                    tap.inner = progress
                    state["cur"] = (rid, tap, size)
                    uiq.put(("status", f"Downloading {e['name']}"))
                    uiq.put(("row", (rid, "downloading 0%")))
                    try:
                        if host == "ti":
                            item = p["item"]
                            dest = out / (item["name"] if str(item["name"]).lower().endswith(".zip")
                                          else rel_inside_show(item["rel"]))
                            if item.get("link"):
                                st = gf_download_one(item, dest, conns, tap, cancel)
                            else:
                                st = download_one(p["xh"], item, dest, conns, 1024 * 1024, tap, cancel)
                        elif host == "gf":
                            dest = out / p["title"] / p["item"]["rel"]
                            st = gf_tab_download_one(p["item"], dest, p["token"], tap, cancel)
                        elif host == "tc":
                            dest = out / e["name"]
                            st = tc_download(p["url"], dest, 1, tap, cancel, known_size=size)
                        else:  # ar
                            dest = out / p["ident"] / p["item"]["name"]
                            st = ar_download_one(p["item"], dest, tap, cancel)
                        session_note(st in ("ok", "skip"), size if st == "ok" else 0)
                        uiq.put(("write", f"[{st}] {e['name']}"))
                        e["status"] = st
                        state["cur"] = None
                        uiq.put(("row", (rid, "done" if st in ("ok", "skip") else st)))
                    except Cancelled:
                        e["status"] = "stopped"
                        state["cur"] = None
                        uiq.put(("row", (rid, "stopped")))
                        break
                    except Exception as exc:  # noqa: BLE001
                        bad.append(e["name"])
                        e["status"] = "failed"
                        state["cur"] = None
                        uiq.put(("write", f"[fail] {e['name']}: {exc}"))
                        uiq.put(("row", (rid, "failed")))
                stopped = cancel.is_set()
                uiq.put(("finish", ("Stopped. Run again to retry (partial files resume where possible)." if stopped
                                    else progress.line("done"), len(bad), stopped)))
                set_tab_status("Quick", "fail" if bad else "ok")
                toast("Quick downloads complete" if not bad
                      else f"Quick done with {len(bad)} failure(s)",
                      "fail" if bad else "ok")
            except Exception as exc:  # noqa: BLE001
                import traceback
                log_error("quick", str(exc))
                set_tab_status("Quick", "fail")
                try:
                    (APP_DIR / "quick_errors.log").write_text(traceback.format_exc(), encoding="utf-8")
                except OSError:
                    pass
                uiq.put(("error", str(exc)))

        state["thread"] = mk_thread(work)
        state["thread"].start()

        def tick() -> None:
            progress = state.get("progress")
            if progress is not None:
                pct, avg, current = progress.sample()
                bar["value"] = pct
                speed_var.set(f"Speed: {_fmt(current)}/s  (avg {_fmt(avg)}/s)")
            cur = state.get("cur")
            if cur:
                rid, tap, fsize = cur
                if str(rid) in files_tree.get_children():
                    p = min(100, tap.n * 100 // fsize) if fsize else 0
                    sp = tap.speed()
                    files_tree.item(str(rid), values=(HOST_NICE[entries[rid]["host"]],
                                                      entries[rid]["name"], _fmt(fsize),
                                                      f"downloading {p}%" + (f"  ·  {_fmt(sp)}/s" if sp > 1 else "")))
            if state["thread"] is not None and state["thread"].is_alive():
                root.after(400, tick)

        tick()

    try:
        conns_var.set(int(load_settings().get("quick_conns", 4)))
    except (TypeError, ValueError):
        pass
    add_btn.configure(command=add_to_list)
    dl_btn.configure(command=run)
    rm_btn.configure(command=remove_selected)
    clr_btn.configure(command=clear_list)
    stop_btn.configure(command=lambda: state["cancel"] and state["cancel"].set())
    ttk.Label(frm, text="_Suq", foreground=T("disabled"), font=("Segoe UI", 9)).grid(
        row=10, column=0, columnspan=3, sticky="se", pady=(8, 0))


def build_settings(parent) -> None:
    import tkinter as tk
    from tkinter import ttk

    root = parent.winfo_toplevel()
    frm = ttk.Frame(parent, padding=14)
    frm.pack(fill="both", expand=True)

    ttk.Label(frm, text="Appearance", font=("Segoe UI", 13, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 10))
    add_theme_toggle(frm).grid(row=1, column=0, sticky="w")

    ttk.Label(frm, text="Themes").grid(row=2, column=0, sticky="w", pady=(16, 4))
    theme_sel = tk.StringVar(value=FAMILY_NICE.get(_family(theme_name), _family(theme_name)))
    THEME_VARRADIOS.append(theme_sel)
    nice_names = [FAMILY_NICE[k] for k in FAMILIES]
    key_by_nice = {FAMILY_NICE[k]: k for k in FAMILIES}
    theme_cb = ttk.Combobox(frm, textvariable=theme_sel, values=nice_names,
                            state="readonly", width=24, style="Dark.TCombobox")
    theme_cb.grid(row=3, column=0, sticky="w")

    def on_edition(_e=None) -> None:
        key = key_by_nice.get(theme_cb.get())
        if key:
            set_theme(key + ("-dark" if theme_name.endswith("-dark") else ""))

    theme_cb.bind("<<ComboboxSelected>>", on_edition)

    ttk.Label(frm, text="Accent color").grid(row=4, column=0, sticky="w", pady=(16, 4))
    acc_sel = tk.StringVar(value=accent_name.capitalize())
    acc_names = ["Default"] + [k.capitalize() for k in ACCENTS]
    acc_cb = ttk.Combobox(frm, textvariable=acc_sel, values=acc_names,
                          state="readonly", width=24, style="Dark.TCombobox")
    acc_cb.grid(row=5, column=0, sticky="w")
    acc_cb._suq_accent_key = accent_name  # kept for refresh_accents

    def on_accent(_e=None) -> None:
        name = acc_cb.get()
        set_accent("default" if name == "Default" else name.lower())

    acc_cb.bind("<<ComboboxSelected>>", on_accent)
    acc_cb._suq_var = acc_sel  # keep the StringVar alive or the combo blanks
    ACCENT_BUTTONS.append(acc_cb)

    cur_var = tk.StringVar(value=f"Current theme: {theme_name}")
    THEME_LABELS.append((cur_var, "Current theme: "))
    ttk.Label(frm, textvariable=cur_var).grid(row=6, column=0, sticky="w", pady=(14, 0))
    ttk.Label(
        frm, foreground=T("disabled"), font=("Segoe UI", 9),
        text="Theme and accent apply to every tab instantly and are remembered between runs.",
    ).grid(row=7, column=0, sticky="w", pady=(4, 0))

    ttk.Label(frm, text="Behaviour", font=("Segoe UI", 13, "bold")).grid(row=8, column=0, sticky="w", pady=(18, 4))
    sg = tk.BooleanVar(value=load_settings().get("sleep_guard", True))
    ttk.Checkbutton(frm, text="Keep the PC awake while transfers run", variable=sg,
                    command=lambda: save_setting("sleep_guard", sg.get())).grid(row=9, column=0, sticky="w")
    ct = tk.BooleanVar(value=load_settings().get("close_to_tray", False))
    ttk.Checkbutton(frm, text="Close button minimises to the tray instead of quitting", variable=ct,
                    command=lambda: save_setting("close_to_tray", ct.get())).grid(row=10, column=0, sticky="w")
    sr = tk.BooleanVar(value=load_settings().get("session_report", True))
    ttk.Checkbutton(frm, text="Show a session report when closing", variable=sr,
                    command=lambda: save_setting("session_report", sr.get())).grid(row=11, column=0, sticky="w")

    ttk.Label(frm, text="Support", font=("Segoe UI", 13, "bold")).grid(row=12, column=0, sticky="w", pady=(18, 4))
    err_btn = ttk.Button(frm, text="Export error log",
                         command=lambda: export_error_log())
    err_btn.grid(row=13, column=0, sticky="w")
    err_note = ttk.Label(
        frm, foreground=T("disabled"), font=("Segoe UI", 9),
        text="Saves any errors the app ran into this session to a text file.")
    err_note.grid(row=14, column=0, sticky="w")

    ttk.Label(frm, text="About", font=("Segoe UI", 13, "bold")).grid(row=16, column=0, sticky="w", pady=(18, 4))
    ttk.Label(frm, text=f"Version {APP_VERSION}").grid(row=17, column=0, sticky="w")
    ttk.Label(
        frm, foreground=T("disabled"), font=("Segoe UI", 9),
        text="Updates are announced manually on the GitHub releases page.\n"
             "This app never checks for, downloads, or installs updates by itself.",
    ).grid(row=18, column=0, sticky="w", pady=(4, 0))


    ttk.Label(frm, text="_Suq", foreground=T("disabled"), font=("Segoe UI", 9)).grid(
        row=99, column=0, sticky="se", pady=(20, 0)
    )
    frm.rowconfigure(99, weight=1)


def launch_app() -> None:
    global APP_ROOT, TAB_BOOK
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    APP_ROOT = root
    root.title(app_window_title())
    set_app_icon(root)

    # capture errors for the export button in Settings
    def _on_callback_error(exc_type, exc_value, exc_tb):
        import traceback
        msg = "".join(traceback.format_exception(exc_type, exc_value, exc_tb)).strip()
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        ERROR_LOG.append((stamp, "interface", msg.splitlines()[-1] if msg else str(exc_value), msg))

    def _on_thread_error(args):
        log_error(f"thread {args.thread.name if args.thread else '?'}", str(args.exc_value))

    root.report_callback_exception = _on_callback_error
    threading.excepthook = _on_thread_error
    root.geometry("800x800")
    root.minsize(780, 620)
    root.configure(bg=T("bg"))

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style_theme(style)


    shell = ttk.Frame(root, padding=(8, 8, 8, 0))
    shell.pack(fill="both", expand=True)
    # The tab area sits on a theme-coloured card with a hairline border
    card = tk.Frame(shell, bg=T("card"), highlightbackground=T("card_bd"),
                    highlightthickness=1, bd=0)
    card._suq_card = True  # retint keeps this surface color
    card.pack(fill="both", expand=True, padx=1, pady=(0, 1))
    book = ttk.Notebook(card)
    book.pack(fill="both", expand=True, padx=2, pady=2)
    add_aero_header(shell, book)
    ytdlp = ttk.Frame(book)
    rename = ttk.Frame(book)
    idx111 = ttk.Frame(book)
    compress = ttk.Frame(book)
    quick = ttk.Frame(book)
    download = ttk.Frame(book)
    upload = ttk.Frame(book)
    links = ttk.Frame(book)
    mega = ttk.Frame(book)
    gofile = ttk.Frame(book)
    titan = ttk.Frame(book)
    archive = ttk.Frame(book)
    settings = ttk.Frame(book)
    book.add(ytdlp, text="yt-dlp")
    book.add(rename, text="Rename")
    book.add(idx111, text="111477")
    book.add(compress, text="Compress")
    book.add(quick, text="Quick")
    book.add(download, text="Transfer.it")
    book.add(upload, text="Upload")
    book.add(links, text="Links")
    book.add(mega, text="Mega")
    book.add(gofile, text="Gofile")
    book.add(titan, text="TitanCloud")
    book.add(archive, text="Archive.org")
    book.add(settings, text="Settings")
    # SUQ_TAB env var: open on a specific tab (used for screenshots/testing)
    init_tab = os.environ.get("SUQ_TAB", "").strip()
    if init_tab:
        for i, tab in enumerate(book.tabs()):
            if str(book.tab(tab, "text")) == init_tab:
                book.select(i)
                break
    TAB_BOOK = book
    TAB_INDEX.clear()
    TAB_LABELS.clear()
    def build_lite_stub(parent, what: str) -> None:
        """Placeholder for tabs excluded from the lite build."""
        import tkinter as tk
        frm = ttk.Frame(parent, padding=24)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text=f"{what} is not included in the lite build.",
                  font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(8, 4))
        ttk.Label(frm, text="The lite build drops it to stay small and fast on old PCs.\n"
                            "Use the full suq_multitool.exe for this feature.",
                  foreground=T("disabled"), font=("Segoe UI", 10)).pack(anchor="w")

    TOOL_BUILDERS = {
        "yt-dlp": build_ytdlp,
        "Rename": build_rename,
        "111477": build_idx,
        "Compress": build_compress,
        "Quick": build_quick,
        "Transfer.it": launch_gui,
        "Upload": build_upload,
        "Links": build_links,
        "Mega": build_mega,
        "Gofile": build_gofile,
        "TitanCloud": build_titancloud,
        "Archive.org": build_archive,
        "Settings": build_settings,
    }
    if LITE:  # heavy tabs become stubs in the lite build
        for _name, _what in (("Transfer.it", "Transfer.it download"), ("Upload", "Upload"), ("Mega", "Mega download")):
            TOOL_BUILDERS[_name] = (lambda w: (lambda fr: build_lite_stub(fr, w)))(_what)
    _initial_tabs = [
        (ytdlp, "yt-dlp", build_ytdlp),
        (rename, "Rename", build_rename),
        (idx111, "111477", build_idx),
        (compress, "Compress", build_compress),
        (quick, "Quick", build_quick),
        (download, "Transfer.it", TOOL_BUILDERS["Transfer.it"]),
        (upload, "Upload", TOOL_BUILDERS["Upload"]),
        (links, "Links", build_links),
        (mega, "Mega", TOOL_BUILDERS["Mega"]),
        (gofile, "Gofile", build_gofile),
        (titan, "TitanCloud", build_titancloud),
        (archive, "Archive.org", build_archive),
        (settings, "Settings", build_settings),
    ]
    for fr, label, _builder in _initial_tabs:
        fr._tool = label
        TAB_INDEX[label] = fr
        TAB_LABELS[label] = label
    _initial_frames = {fr for fr, _l, _b in _initial_tabs}
    for fr, _label, builder in _initial_tabs:
        builder(fr)
    # now that tabs exist, paint the header's tab blurb (first draw happened too early)
    root.after(120, lambda: [p() for p in list(AERO_PAINTERS)])

    # tab toolbar: +/− duplicate & close tabs, ◀ ▶ reorder (tabs also drag)
    def _current_frame():
        sel = book.select()
        if not sel:
            return None, None
        return book.index(sel), book.nametowidget(sel)

    def new_tab_of_current() -> None:
        idx, fr = _current_frame()
        if fr is None:
            return
        base = getattr(fr, "_tool", str(book.tab(book.tabs()[idx], "text")).strip())
        builder = TOOL_BUILDERS.get(base)
        if builder is None:
            toast(f"Cannot duplicate the '{base}' tab", "info")
            return
        new_fr = ttk.Frame(book)
        new_fr._tool = base
        book.add(new_fr, text=base)
        TAB_INDEX.setdefault(base, new_fr)  # first tab stays the status target
        TAB_LABELS.setdefault(base, base)
        try:
            builder(new_fr)
        except Exception as exc:  # noqa: BLE001
            toast(f"Could not open another {base} tab: {exc}", "fail")
        book.select(book.index(new_fr))

    def close_current_tab() -> None:
        idx, fr = _current_frame()
        if fr is None:
            return
        if len(book.tabs()) <= 1:
            toast("Keep at least one tab open", "info")
            return
        base = getattr(fr, "_tool", "")
        # extra (duplicate) tabs are destroyed; the originals are only
        # detached so Reset can bring them back with their contents intact
        if fr in _initial_frames:
            book.forget(idx)
        else:
            try:
                fr.destroy()
            except Exception:
                book.forget(idx)
        if TAB_INDEX.get(base) is fr:  # re-point the status target
            repl = None
            for t in book.tabs():
                w = book.nametowidget(t)
                if getattr(w, "_tool", "") == base:
                    repl = w
                    break
            if repl is not None:
                TAB_INDEX[base] = repl
            else:
                TAB_INDEX.pop(base, None)

    def move_current_tab(delta: int) -> None:
        idx, fr = _current_frame()
        if fr is None:
            return
        n = len(book.tabs())
        new = idx + delta
        if new < 0 or new >= n:
            return
        text = str(book.tab(book.tabs()[idx], "text"))
        book.forget(idx)
        book.insert(new, fr, text=text)
        book.select(new)

    def reset_tabs() -> None:
        """Close every extra tab and restore the original 9 in default order.
        Detached originals are re-attached with their contents intact;
        duplicate tabs are destroyed. If a detached original was destroyed
        anyway, it is rebuilt fresh."""
        for t in book.tabs():
            if book.nametowidget(t) not in _initial_frames:
                try:
                    book.nametowidget(t).destroy()
                except Exception:
                    book.forget(t)
        TAB_INDEX.clear()
        TAB_LABELS.clear()
        for fr, label, builder in _initial_tabs:
            try:
                if fr.winfo_exists():
                    book.add(fr, text=label)
                else:
                    fresh = ttk.Frame(book)
                    fresh._tool = label
                    book.add(fresh, text=label)
                    try:
                        builder(fresh)
                    except Exception:
                        pass
                    fr = fresh
            except Exception:
                continue
            TAB_INDEX[label] = fr
            TAB_LABELS[label] = label
        if book.tabs():
            book.select(0)
        toast("Tabs reset to default", "ok")

    # --- drag tabs with the mouse (ttk.Notebook has no native drag support) ---
    # Uses real widget geometry (not font estimates) so hit-testing is exact.
    _drag = {"on": False, "idx": -1, "moved": False}
    bx0 = by0 = 0

    def _tab_rects():
        """[(x0, x1, y0, y1)] in book-local coords for every tab."""
        rects = []
        for t in book.tabs():
            try:
                x, y = t.winfo_rootx(), t.winfo_rooty()
                rects.append((x - bx0, x - bx0 + t.winfo_width(),
                              y - by0, y - by0 + t.winfo_height()))
            except Exception:
                rects.append((0, 0, 0, 0))
        return rects

    def _press_pos(e):
        global bx0, by0
        bx0, by0 = book.winfo_rootx(), book.winfo_rooty()
        return e.x_root - bx0, e.y_root - by0

    def _drag_press(e) -> None:
        x, y = _press_pos(e)
        for i, (a, b, c, d) in enumerate(_tab_rects()):
            if a <= x <= b and c <= y <= d:
                _drag.update(on=True, idx=i, moved=False)
                book.select(i)
                return

    def _drag_motion(e) -> None:
        if not _drag["on"]:
            return
        x, y = _press_pos(e)
        _drag["moved"] = True
        rects = _tab_rects()
        if not rects:
            return
        # insertion point: midpoint of the tab whose band we are over
        ins = len(rects)
        for i, (a, b, c, d) in enumerate(rects):
            if c <= y <= d and x < (a + b) / 2:
                ins = i
                break
        if ins > _drag["idx"]:
            ins -= 1  # the dragged tab still occupies its old slot
        tabs = book.tabs()
        if ins != _drag["idx"] and 0 <= ins < len(tabs):
            t = tabs[_drag["idx"]]
            text = str(book.tab(t, "text"))
            book.forget(_drag["idx"])
            book.insert(ins, t, text=text)
            _drag["idx"] = ins
            book.select(ins)

    def _drag_release(_e) -> None:
        _drag["on"] = False

    book.bind("<Button-1>", _drag_press, add="+")
    book.bind("<B1-Motion>", _drag_motion, add="+")
    book.bind("<ButtonRelease-1>", _drag_release, add="+")

    tabbar = ttk.Frame(shell, padding=(2, 5, 2, 3))
    tabbar.pack(fill="x", before=card)
    ttk.Button(tabbar, text="+", width=3,
               command=new_tab_of_current).pack(side="left")
    ttk.Button(tabbar, text="−", width=3,
               command=close_current_tab).pack(side="left", padx=(4, 0))
    ttk.Button(tabbar, text="◀", width=3,
               command=lambda: move_current_tab(-1)).pack(side="left", padx=(14, 0))
    ttk.Button(tabbar, text="▶", width=3,
               command=lambda: move_current_tab(1)).pack(side="left", padx=(4, 0))
    ttk.Button(tabbar, text="Reset", command=reset_tabs).pack(side="left", padx=(14, 0))
    ttk.Label(
        tabbar,
        text="+ / − extra tabs of the same tool · drag tabs (or ◀ ▶) to reorder · Reset restores the default tabs",
        foreground=T("disabled"), font=("Segoe UI", 9),
    ).pack(side="left", padx=12)

    foot = ttk.Frame(root, padding=(16, 2, 16, 6))
    foot.pack(fill="x")
    ttk.Button(foot, text="Mini mode", command=lambda: toggle_mini(root)).pack(side="left")
    ttk.Label(foot, text="Mini mode shrinks the app to a small always-on-top bar.",
              foreground=T("disabled"), font=("Segoe UI", 9)).pack(side="left", padx=8)

    def on_close():
        if load_settings().get("close_to_tray"):
            ensure_tray(root)
            root.withdraw()
            return
        quit_app(root)

    root.protocol("WM_DELETE_WINDOW", on_close)

    root.resizable(True, True)  # the user can resize freely; the size is remembered
    if not restore_geometry(root):
        fit_window(root, 780, 560)
    remember_geometry(root)
    try:
        root.mainloop()
    finally:
        # safety net: when the main loop ends for any reason, make sure the
        # process actually exits instead of lingering in Task Manager
        # (worker threads like pystray/tray polling can keep Python alive)
        os._exit(0)


if __name__ == "__main__":
    try:
        if "--cli" in sys.argv:
            sys.argv.remove("--cli")
            main()
        else:
            launch_app()
    except Exception:
        import traceback
        err = traceback.format_exc()
        log = (APP_DIR / "transferit_error.log")
        log.write_text(err, encoding="utf-8")
        try:
            import tkinter as tk
            from tkinter import messagebox
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror("Transfer.it download", err[-1200:])
            r.destroy()
        except Exception:
            pass
        raise
