"""Epic Games and GOG Galaxy installs (read only).

Epic: the launcher's manifests, C:\\ProgramData\\Epic\\EpicGamesLauncher\\Data\\Manifests\\*.item (JSON with
InstallLocation, AppName, DisplayName). GOG: HKLM\\SOFTWARE\\WOW6432Node\\GOG.com\\Games\\<id> (path, gameName).
Tests point ARRABHA_EPIC_MANIFESTS at fake manifests and patch ``gog_registry``."""
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path

from .common import fold, is_reparse

log = logging.getLogger("arrabha_library")
EPIC_DEFAULT = Path(r"C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests")
GOG_KEY = r"SOFTWARE\WOW6432Node\GOG.com\Games"


def epic_dir() -> Path:
    return Path(os.environ.get("ARRABHA_EPIC_MANIFESTS") or EPIC_DEFAULT)


def epic_games() -> dict[str, dict]:
    """AppName -> {dir, name}. Unreadable manifests are skipped."""
    out: dict[str, dict] = {}
    d = epic_dir()
    try:
        items = sorted(d.glob("*.item"))
    except OSError:
        return out
    for f in items[:500]:
        try:
            if f.stat().st_size > 1 << 20:
                continue
            m = json.loads(f.read_text(encoding="utf-8", errors="replace"))
            app, loc = m.get("AppName"), m.get("InstallLocation")
            if isinstance(app, str) and isinstance(loc, str) and loc:
                out[app] = {"dir": loc, "name": str(m.get("DisplayName", ""))}
        except (OSError, ValueError, AttributeError):
            continue
    return out


def gog_registry() -> dict[str, dict]:
    """GOG id -> {path, gameName} from the registry (empty off Windows or without GOG)."""
    out = {}
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, GOG_KEY) as root:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(root, sub) as k:
                        path = winreg.QueryValueEx(k, "path")[0]
                        try:
                            name = winreg.QueryValueEx(k, "gameName")[0]
                        except OSError:
                            name = ""
                        out[sub] = {"path": str(path), "gameName": str(name)}
                except OSError:
                    continue
    except (ImportError, OSError):
        pass
    return out


def find(game: dict) -> dict | None:
    """{dir, source: epic|gog} for an Epic (``epic_app``) or GOG (``gog_id``) entry, or None."""
    try:
        if game.get("store") == "epic" and game.get("epic_app"):
            e = epic_games().get(game["epic_app"])
            if e:
                p = Path(e["dir"])
                if p.is_dir() and not is_reparse(p):
                    return {"dir": p, "source": "epic"}
        if game.get("store") == "gog" and game.get("gog_id"):
            g = gog_registry().get(str(game["gog_id"]))
            if g:
                p = Path(g["path"])
                if p.is_dir() and not is_reparse(p):
                    return {"dir": p, "source": "gog"}
    except OSError as e:
        log.info("store lookup of %s failed: %s", game.get("id"), e)
    return None


# ---------------------------------------------------------------- Game Pass / Microsoft Store (detected, never touched)
GAMEPASS_AR = "لعبتك من Game Pass أو متجر مايكروسوفت، والتعريب لا يعمل على هذه النسخة."
GAMEPASS_WHY_AR = ("ويندوز يحمي ملفات نسخة Game Pass ومتجر مايكروسوفت، وهي تختلف عن نسخة {store} التي صُنع لها التعريب، "
                   "لذلك لا نثبّته عليها كي لا تتلف اللعبة. التعريب يعمل مع نسخة {store} من اللعبة.")
STORE_AR = {"steam": "Steam", "gog": "GOG", "epic": "Epic", "other": "الكمبيوتر العادية"}
_XBOX: dict = {"t": 0.0, "dirs": {}, "roots": []}
XBOX_TTL = 60.0


def xbox_roots() -> list[Path]:
    """Where the Xbox app / Microsoft Store put PC games: <drive>:\\XboxGames (the default since 2021) and the older
    C:\\Program Files\\ModifiableWindowsApps. Fixed drives only (a network or removable drive never stalls a refresh).
    Tests set ARRABHA_XBOX_DIRS (paths separated by os.pathsep)."""
    env = os.environ.get("ARRABHA_XBOX_DIRS")
    if env is not None:
        return [Path(p) for p in env.split(os.pathsep) if p]
    roots = []
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        mask = k32.GetLogicalDrives()
        for i in range(26):
            if mask >> i & 1:
                d = f"{chr(65 + i)}:\\"
                if k32.GetDriveTypeW(d) == 3:            # DRIVE_FIXED
                    roots.append(Path(d) / "XboxGames")
    except (AttributeError, OSError):
        return []
    pf = os.environ.get("ProgramFiles")
    if pf:
        roots.append(Path(pf) / "ModifiableWindowsApps")
    return roots


def _key(name: str) -> str:
    return re.sub(r"[^0-9a-z\u0600-\u06ff]+", "", fold(name or ""))


def xbox_games(now: float | None = None) -> dict[str, str]:
    """folded folder name -> its path, for every game folder under the Xbox roots (cached a minute)."""
    now = time.time() if now is None else now
    roots = xbox_roots()
    if _XBOX["roots"] == roots and 0 <= now - _XBOX["t"] < XBOX_TTL:
        return _XBOX["dirs"]
    out: dict[str, str] = {}
    for root in roots:
        try:
            for d in list(root.iterdir())[:500]:
                if d.is_dir():
                    k = _key(d.name)
                    if k:
                        out.setdefault(k, str(d))
        except OSError:
            continue
    _XBOX.update(t=now, dirs=out, roots=roots)
    return out


def gamepass_dir(game: dict) -> str:
    """The Game Pass / Microsoft Store folder of this game ('' when none): its folder name is the English name
    (punctuation, spaces and case ignored), e.g. XboxGames\\Prison Architect."""
    want = _key(game.get("name_en", ""))
    if len(want) < 3:
        return ""
    return xbox_games().get(want, "")


PROTECTED_NAMES = ("xboxgames", "modifiablewindowsapps", "windowsapps")


def _parts(p: str) -> list[str]:
    """Lower-cased path components, both separators, trailing dots/spaces dropped as Windows does."""
    return [x.rstrip(". ").casefold() for x in re.split(r"[\\/]+", p) if x]


def in_protected_store(folder) -> bool:
    """True when ``folder`` is inside a Game Pass / Microsoft Store folder (XboxGames, ModifiableWindowsApps or
    WindowsApps on any drive, any case), checked on the path as given and on its real path (junctions, symlinks,
    8.3 short names resolved), and also under any Xbox root in use. «اختر مجلداً» must never point the app there."""
    raw = os.path.abspath(str(folder or ""))
    cands = [raw]
    try:
        cands.append(str(Path(raw).resolve(strict=False)))
    except (OSError, RuntimeError, ValueError):
        return True                            # cannot tell where it really is: refuse
    try:
        cands.append(os.path.realpath(raw))
    except (OSError, ValueError):
        pass
    for c in cands:
        if any(x in PROTECTED_NAMES for x in _parts(c)):
            return True
    roots = []
    for r in xbox_roots():
        roots.append(os.path.normcase(os.path.abspath(str(r))))
        try:
            roots.append(os.path.normcase(str(Path(r).resolve(strict=False))))
        except (OSError, RuntimeError, ValueError):
            pass
    for c in cands:
        n = os.path.normcase(c)
        if any(n == r or n.startswith(r.rstrip("\\/") + os.sep) for r in roots if r):
            return True
    return False


def gamepass_info(game: dict, folder: str) -> dict:
    """The card's short line, the details' explanation and the folder found."""
    return {"gamepass": True, "message_ar": GAMEPASS_AR, "gamepass_dir": folder,
            "gamepass_why_ar": GAMEPASS_WHY_AR.format(store=STORE_AR.get(game.get("store", ""), "Steam"))}
