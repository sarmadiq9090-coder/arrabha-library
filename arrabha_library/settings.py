"""settings.json: theme, font size, download folder, start with Windows, the first-run guide, what was seen.
Start with Windows = one value in HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run (no admin), removed when
turned off. Tests patch ``run_key_set`` / ``run_key_delete``."""
from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

from .common import LibraryError, home, is_reparse, write_json

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "ArrabhaLibrary"
DEFAULTS = {"theme": "auto", "font": 0, "download_dir": "", "autostart": False, "guide_done": False,
            "seen_versions": None, "last_open": "", "last_background": "", "known_games": None,
            "alerted": None, "last_version": "", "followed": None, "auto_reapply": False,
            "rated": None, "followed_ids": None, "auto_update": False, "auto_tried": None, "auto_failed": None,
            "lang_lookup": True, "list_view": "covers", "rate_asked": None}
_LOCK = threading.RLock()


def path() -> Path:
    return home() / "settings.json"


def load() -> dict:
    try:
        d = json.loads(path().read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            d = {}
    except (OSError, ValueError):
        d = {}
    out = dict(DEFAULTS)
    out.update({k: v for k, v in d.items() if k in DEFAULTS})
    if out["theme"] not in ("auto", "light", "dark"):
        out["theme"] = "auto"
    if out["font"] not in (0, 1, 2):
        out["font"] = 0
    return out


def save(d: dict) -> dict:
    with _LOCK:
        write_json(path(), {k: d.get(k, v) for k, v in DEFAULTS.items()})
    return d


def update(**kw) -> dict:
    with _LOCK:
        d = load()
        d.update(kw)
        write_json(path(), {k: d.get(k, v) for k, v in DEFAULTS.items()})
        return d


def public(d: dict | None = None) -> dict:
    d = d or load()
    return {k: d[k] for k in ("theme", "font", "download_dir", "autostart", "guide_done", "auto_reapply", "auto_update",
                              "lang_lookup", "list_view")}


def set_user(body: dict) -> dict:
    """The settings page: only the user-facing keys, each checked (one change at a time: no lost update)."""
    with _LOCK:
        return _set_user(body)


def _set_user(body: dict) -> dict:
    d = load()
    if "theme" in body:
        if body["theme"] not in ("auto", "light", "dark"):
            raise LibraryError("قيمة غير صالحة.", "bad_setting")
        d["theme"] = body["theme"]
    if "font" in body:
        if body["font"] not in (0, 1, 2):
            raise LibraryError("قيمة غير صالحة.", "bad_setting")
        d["font"] = body["font"]
    if "download_dir" in body:
        v = str(body["download_dir"] or "")
        if v and (not Path(v).is_dir() or is_reparse(Path(v))):
            raise LibraryError("المجلد المختار غير موجود.", "bad_folder")
        d["download_dir"] = v
    if "guide_done" in body:
        d["guide_done"] = bool(body["guide_done"])
    if "auto_reapply" in body:
        d["auto_reapply"] = body["auto_reapply"] is True
    if "auto_update" in body:                     # «حدّث تعريباتي وحدك» (opt-in, see autoupdate.py)
        d["auto_update"] = body["auto_update"] is True
    if "lang_lookup" in body:                     # «حالة العربية»: ask Steam's store about games not in the catalog
        d["lang_lookup"] = body["lang_lookup"] is True
    if "list_view" in body:                       # the list as rows or as large covers (the list header's toggle)
        if body["list_view"] not in ("rows", "covers"):
            raise LibraryError("قيمة غير صالحة.", "bad_setting")
        d["list_view"] = body["list_view"]
    if "autostart" in body:
        on = bool(body["autostart"])
        if on:
            run_key_set(RUN_NAME, autostart_command())
        else:
            run_key_delete(RUN_NAME)
        d["autostart"] = on
    save(d)
    return public(d)


def autostart_command() -> str:
    """pythonw + our launcher + --background (the installed app has launch.pyw next to the package)."""
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    exe = w if w.is_file() else exe
    root = Path(__file__).resolve().parent.parent
    launch = root / "launch.pyw"
    if launch.is_file():
        return f'"{exe}" "{launch}" --background'
    code = f"import sys;sys.path.insert(0,r'{root}');import runpy;runpy.run_module('arrabha_library',run_name='__main__')"
    return f'"{exe}" -c "{code}" --background'


def run_key_set(name: str, value: str) -> None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)


def run_key_delete(name: str) -> None:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, name)
    except FileNotFoundError:
        pass
