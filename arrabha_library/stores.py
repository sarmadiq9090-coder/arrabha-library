"""Epic Games and GOG Galaxy installs (read only).

Epic: the launcher's manifests, C:\\ProgramData\\Epic\\EpicGamesLauncher\\Data\\Manifests\\*.item (JSON with
InstallLocation, AppName, DisplayName). GOG: HKLM\\SOFTWARE\\WOW6432Node\\GOG.com\\Games\\<id> (path, gameName).
Tests point ARRABHA_EPIC_MANIFESTS at fake manifests and patch ``gog_registry``."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from .common import is_reparse

log = logging.getLogger("arrabha_library")
EPIC_DEFAULT = Path(r"C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests")
GOG_KEY = r"SOFTWARE\WOW6432Node\GOG.com\Games"


def epic_dir() -> Path:
    return Path(os.environ.get("ARRABHA_EPIC_MANIFESTS") or EPIC_DEFAULT)


def epic_games() -> dict[str, dict]:
    """AppName -> {dir, name}. Unreadable manifests are skipped."""
    out = {}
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
