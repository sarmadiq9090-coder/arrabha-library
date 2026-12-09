"""«أنشئ ملف تشخيص»: a small text the user can attach to a report. Shown in full before saving; never sent.
No user name, no profile path, no full game path (journals are summarised with paths relative to the game folder)."""
from __future__ import annotations

import os
import platform
import re
import secrets
import threading
import time
import zipfile
from pathlib import Path

from . import VERSION
from .common import home

LOG_LINES = 200
_PENDING: dict[str, str] = {}               # token -> the exact previewed text
LAST_SAVED: dict[str, Path] = {}             # "dir" -> the folder of the last saved file («افتح المجلد»)
_LOCK = threading.Lock()


def log_file() -> Path:
    p = home() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p / "library.log"


def _game_roots() -> list[str]:
    """Game folders and Steam libraries (any drive): shown as <GAME>."""
    from . import installer, steam
    out = []
    try:
        out += [j["game_dir"] for j in installer.scan_journals()[0].values()]
    except Exception:  # noqa: BLE001
        pass
    try:
        out += [str(x) for x in steam.libraries()]
    except Exception:  # noqa: BLE001
        pass
    out += list(installer.chosen_paths().values())         # folders the user chose (paths.json)
    out += installer.chosen_download_folders()
    return [x for x in out if x and len(x) > 3]


DRIVE_PATH = re.compile(r"(?<![\w<])[A-Za-z]:[\\/][^\s\"'<>|,;]*")


def scrub(text: str) -> str:
    """Game folders / Steam libraries → <GAME>; user name and profile path → <USER> (every spelling: back /
    forward slashes, any case)."""
    for v in sorted(set(_game_roots()), key=len, reverse=True):
        for form in {v, v.replace("\\", "/"), v.replace("\\", "\\\\")}:
            text = re.sub(re.escape(form), "<GAME>", text, flags=re.IGNORECASE)
    subs = set()
    for k in ("USERPROFILE", "HOME", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP"):
        v = os.environ.get(k)
        if v and len(v) > 3:
            subs.add(v)
    try:
        subs.add(str(Path.home()))
    except RuntimeError:
        pass
    for v in sorted(subs, key=len, reverse=True):
        for form in {v, v.replace("\\", "/"), v.replace("\\", "\\\\")}:
            text = re.sub(re.escape(form), "<USER>", text, flags=re.IGNORECASE)
    for k in ("USERNAME", "USER"):
        u = os.environ.get(k)
        if u and len(u) >= 2:
            text = re.sub(r"(?<![\w])" + re.escape(u) + r"(?![\w])", "<USER>", text, flags=re.IGNORECASE)
    return DRIVE_PATH.sub("<PATH>", text)                  # any other drive path left: hidden too


def _tail(p: Path, n: int) -> list[str]:
    try:
        return p.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
    except OSError:
        return []


def build_text(names: dict | None = None) -> str:
    from . import installer
    names = names or {}
    good, bad = installer.scan_journals()
    lines = ["Arrabha Library diagnostics", f"launcher: {VERSION}", f"windows: {platform.release()}",
             f"created: {time.strftime('%Y-%m-%d %H:%M')}", "", "installed translations:"]
    if not good:
        lines.append("  (none)")
    for gid, j in sorted(good.items()):
        lines.append(f"  {gid}: version={j.get('version', '')} build_id={j.get('build_id', '')} "
                     f"state={j['state']} kind={j.get('kind', 'installed')} source={j.get('source', 'steam')}")
    lines += ["", "journal summaries (paths relative to the game folder):"]
    for gid, j in sorted(good.items()):
        lines.append(f"  [{gid}] game folder: <GAME>/{Path(j['game_dir']).name}")
        lines.append(f"    added ({len(j['added'])}): " + ", ".join(sorted(j["added"])[:30]))
        lines.append(f"    replaced ({len(j['replaced'])}): " + ", ".join(
            r + (" (original unknown)" if v.get("unknown") else "") for r, v in sorted(j["replaced"].items())[:30]))
        lines.append(f"    folders created ({len(j['dirs'])}): " + ", ".join(j["dirs"][:30]))
    if bad:
        lines.append("  unreadable journals: " + ", ".join(bad))
    lines += ["", "antivirus events (file names only):"]
    evs = installer.av_events()[-20:]
    lines += [f"  {e.get('time', '')} {e.get('id', '')}: {e.get('file', '')} ({e.get('kind', '')})" for e in evs]         or ["  (none)"]
    lines += ["", f"log (last {LOG_LINES} lines):"]
    lines += ["  " + x for x in _tail(log_file(), LOG_LINES)] or ["  (empty)"]
    return scrub("\n".join(lines)) + "\n"


def preview(names: dict | None = None) -> dict:
    text = build_text(names)
    token = secrets.token_hex(8)
    with _LOCK:
        _PENDING.clear()
        _PENDING[token] = text
    return {"ok": True, "token": token, "text": text}


def save(token: str, folder: Path | None = None) -> dict:
    """Write exactly the previewed text into a zip in Downloads."""
    from .installer import default_downloads
    with _LOCK:
        text = _PENDING.pop(str(token), None)
    if text is None:
        from .common import LibraryError
        raise LibraryError("انتهت صلاحية المعاينة. اضغط «أنشئ ملف تشخيص» مرة أخرى.", "expired")
    dest = Path(folder) if folder else default_downloads()
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / f"arrabha-library-diagnostics-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    tmp = target.with_name(target.name + ".part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("diagnostics.txt", text)
    os.replace(tmp, target)
    LAST_SAVED["dir"] = dest
    return {"ok": True, "path": str(target), "name": target.name,
            "message_ar": f"حفظنا ملف التشخيص ({target.name}) في مجلد التنزيلات."}
