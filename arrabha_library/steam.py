"""Read-only Steam discovery (libraries, appmanifests) and the process checks before any write."""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from .common import LibraryError, is_reparse, path_form

TASKLIST_TIMEOUT_S = 15
TASKLIST_AR = "تعذّر قراءة قائمة البرامج العاملة، فلم نغيّر شيئاً (للأمان)."
STEAM_AR = "برنامج Steam يعمل الآن. أغلقه تماماً (من أيقونته بجانب الساعة: Exit) ثم حاول مرة أخرى."
STEAM_BUSY_AR = ("برنامج Steam يحدّث هذه اللعبة أو ينزّلها الآن. انتظر حتى ينتهي التحديث (تراه في صفحة التنزيلات في "
                 "Steam) ثم حاول مرة أخرى.")
GAME_AR = "اللعبة تعمل الآن ({names}). أغلقها ثم حاول مرة أخرى."


def _steam_root() -> Path | None:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            return Path(winreg.QueryValueEx(k, "SteamPath")[0])
    except (OSError, ImportError):
        return None


def _vdf_paths(text: str) -> list[str]:
    return [m.group(1).replace("\\\\", "\\") for m in re.finditer(r'"path"\s+"([^"]+)"', text)]


def libraries() -> list[Path]:
    """The ``steamapps`` folders of every Steam library. ``ARRABHA_STEAM_LIBS`` (os.pathsep-separated library
    roots, or their steamapps folders) replaces discovery: tests."""
    env = os.environ.get("ARRABHA_STEAM_LIBS")
    roots: list[Path] = []
    if env:
        roots = [Path(x) for x in env.split(os.pathsep) if x]
    else:
        sr = _steam_root()
        if sr is not None:
            roots.append(sr)
            try:
                t = (sr / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
                roots += [Path(p) for p in _vdf_paths(t)]
            except OSError:
                pass
    out: list[Path] = []
    for r in roots:
        sa = r if r.name.lower() == "steamapps" else r / "steamapps"
        key = os.path.normcase(os.path.abspath(sa))
        if sa.is_dir() and key not in {os.path.normcase(os.path.abspath(x)) for x in out}:
            out.append(sa)
    return out


def parse_acf(text: str) -> dict:
    """Top-level string keys of an appmanifest (appid, installdir, buildid, name ...)."""
    out: dict[str, str] = {}
    for m in re.finditer(r'^\s*"(\w+)"\s+"([^"]*)"', text, re.MULTILINE):
        out.setdefault(m.group(1).lower(), m.group(2))
    return out


def find_game(appid: str, libs: list[Path] | None = None) -> dict | None:
    """{dir, installdir, buildid, library} of an installed app, or None. Read only."""
    if not re.fullmatch(r"[0-9]{1,10}", str(appid or "")):
        return None
    for lib in libs if libs is not None else libraries():
        acf = Path(lib) / f"appmanifest_{appid}.acf"
        try:
            t = acf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = parse_acf(t)
        inst = m.get("installdir", "")
        if not inst or path_form(inst) or "/" in inst or "\\" in inst:
            continue
        d = Path(lib) / "common" / inst
        if d.is_dir() and not is_reparse(d):
            return {"dir": d, "installdir": inst, "buildid": m.get("buildid", ""), "library": Path(lib)}
    return None


# ---------------------------------------------------------------- processes (fail closed before a write)
def tasklist() -> str | None:
    """The process list as lower-case CSV, or None when it cannot be read."""
    try:
        r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                           timeout=TASKLIST_TIMEOUT_S, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = str(r.stdout or "").lower()
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return out if out.strip() else None


def exe_names(folder: Path) -> set[str]:
    names: set[str] = set()
    for _root, _dirs, fs in os.walk(str(folder), onerror=lambda _e: None):
        names.update(f.lower() for f in fs if f.lower().endswith(".exe"))
    return names


def _manifest_state(m: dict) -> str:
    """The :func:`steam_state` answer ("idle" / "busy" / "unknown") for one parsed appmanifest."""
    flags = m.get("stateflags", "").strip()
    if not flags.isdigit():
        return "unknown"
    if flags != "4":                                   # 4 = fully installed, nothing else (no update/validate/...)
        return "busy"
    for total, done in (("bytestodownload", "bytesdownloaded"), ("bytestostage", "bytesstaged")):
        t, d = m.get(total, "").strip(), m.get(done, "").strip()
        if t and t != d:                               # an update left part-way (paused or queued)
            return "busy"
    return "idle"


def steam_state(game_dir: Path) -> str:
    """What Steam is doing with the game in ``game_dir`` (``<library>/steamapps/common/<installdir>``), read only from
    its appmanifest: "idle" (StateFlags exactly 4 and no update bytes pending: safe to write with Steam open), "busy"
    (Steam is updating / downloading / validating / ... this game, or an update is pending) or "unknown" (no matching
    appmanifest, no StateFlags, or unreadable). Does not look at processes."""
    try:
        game_dir = Path(game_dir)
        sa = game_dir.parent.parent
        if game_dir.parent.name.lower() != "common" or not sa.is_dir():
            return "unknown"
        want = game_dir.name.lower()
        states = []
        for acf in sorted(sa.glob("appmanifest_*.acf")):
            try:
                m = parse_acf(acf.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                states.append("unknown")
                continue
            if m.get("installdir", "").strip().lower() == want:
                states.append(_manifest_state(m))
    except OSError:
        return "unknown"
    if "busy" in states:
        return "busy"
    if not states or "unknown" in states:
        return "unknown"
    return "idle"


def refuse_if_running(game_dir: Path, check_steam: bool = True) -> None:
    """Raise :class:`LibraryError` when the process list cannot be read, an exe of the game runs, or (Steam games,
    ``check_steam``) Steam runs and is not idle for this game: Steam open is fine while its appmanifest says the game
    is fully installed with no update pending (:func:`steam_state` "idle"); "busy" refuses with ``steam_busy``, and
    "unknown" keeps the old safe answer ``steam_running`` (close Steam)."""
    out = tasklist()
    if out is None:
        raise LibraryError(TASKLIST_AR, "tasklist")
    if check_steam and '"steam.exe"' in out:
        st = steam_state(game_dir)
        if st == "busy":
            raise LibraryError(STEAM_BUSY_AR, "steam_busy")
        if st != "idle":
            raise LibraryError(STEAM_AR, "steam_running")
    running = sorted(e for e in exe_names(game_dir) if f'"{e}"' in out)
    if running:
        raise LibraryError(GAME_AR.format(names="، ".join(running)), "game_running", ",".join(running))


def game_running(game_dir: Path) -> bool:
    """True when an exe of the game runs, or when the process list cannot be read (the safe answer)."""
    out = tasklist()
    if out is None:
        return True
    return any(f'"{e}"' in out for e in exe_names(game_dir))
