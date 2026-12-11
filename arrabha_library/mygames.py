"""Every game found on this PC, not only the catalog's (read only): Steam appmanifests in every library, Epic
manifests, GOG's registry, and the folders the user chose for catalog games. Used by «حالة العربية في كل ألعابي»
(:func:`arabic_status`) and by the covers of games outside the catalog (``/api/cover/<key>``).

Keys: ``steam-<appid>``, ``epic-<slug>``, ``gog-<id>`` (the cover route's id form). Folders stay on this PC: the page
gets names, stores and appids only."""
from __future__ import annotations

import hashlib
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any

from . import installer, langs, settings, steam, stores
from .common import is_reparse

log = logging.getLogger("arrabha_library")
TTL_S = 60.0
NOT_GAMES = ("steamworks common", "steam linux runtime", "proton ", "proton-", "proton experimental", "steamvr",
             "steam controller configs")
NOT_GAME_IDS = frozenset({"228980", "1070560", "1391110", "1628350", "1493710", "2180100", "250820"})
_LOCK = threading.Lock()
_CACHE: dict = {"t": -1e18, "games": []}


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:40] or "x"
    return f"{s}-{hashlib.sha256(str(text).encode('utf-8')).hexdigest()[:8]}"


def _steam() -> list[dict]:
    out, seen = [], set()
    for lib in steam.libraries():
        try:
            acfs = sorted(Path(lib).glob("appmanifest_*.acf"))[:5000]
        except OSError:
            continue
        for acf in acfs:
            try:
                m = steam.parse_acf(acf.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
            appid, name, inst = m.get("appid", ""), m.get("name", "").strip(), m.get("installdir", "")
            if not re.fullmatch(r"[0-9]{1,10}", appid) or appid in seen or appid in NOT_GAME_IDS:
                continue
            if any(name.lower().startswith(x) for x in NOT_GAMES) or "dedicated server" in name.lower():
                continue
            f = steam.find_game(appid, [Path(lib)])
            if not f:
                continue
            seen.add(appid)
            out.append({"key": f"steam-{appid}", "store": "steam", "appid": appid, "name": name or inst,
                        "dir": f["dir"]})
    return out


def _epic() -> list[dict]:
    out = []
    for app, e in stores.epic_games().items():
        p = Path(e["dir"])
        if p.is_dir() and not is_reparse(p):
            out.append({"key": f"epic-{_slug(app)}", "store": "epic", "epic_app": app, "appid": "",
                        "name": e.get("name") or app, "dir": p})
    return out


def _gog() -> list[dict]:
    out = []
    for gid, g in stores.gog_registry().items():
        p = Path(g.get("path") or "")
        if re.fullmatch(r"[0-9]{1,20}", gid) and p.is_absolute() and p.is_dir() and not is_reparse(p):
            out.append({"key": f"gog-{gid}", "store": "gog", "gog_id": gid, "appid": "", "name": g.get("gameName") or gid,
                        "dir": p})
    return out


def scan(now: float | None = None) -> list[dict]:
    """[{key, store, appid, epic_app?, gog_id?, name, dir}] of the games on this PC (cached a minute)."""
    now = time.monotonic() if now is None else now
    with _LOCK:
        if 0 <= now - _CACHE["t"] < TTL_S:
            return list(_CACHE["games"])
    games: list[dict] = []
    for part in (_steam, _epic, _gog):
        try:
            games += part()
        except OSError as e:
            log.info("game scan (%s) failed: %s", part.__name__, e)
    with _LOCK:
        _CACHE.update(t=now, games=games)
    return list(games)


def forget() -> None:
    with _LOCK:
        _CACHE.update(t=-1e18, games=[])


def find(key: str) -> dict | None:
    return next((g for g in scan() if g["key"] == key), None)


def _ours(local: dict, catalog_games: list[dict]) -> dict | None:
    for g in catalog_games:
        if local["store"] == "steam" and g.get("store") == "steam" and g.get("appid") == local["appid"]:
            return g
        if local["store"] == "epic" and g.get("epic_app") and g["epic_app"] == local.get("epic_app"):
            return g
        if local["store"] == "gog" and g.get("gog_id") and g["gog_id"] == local.get("gog_id"):
            return g
    return None


def arabic_status(catalog_games: list[dict]) -> dict:
    """«حالة العربية في كل ألعابي»: what is known NOW, without waiting for the network. Each game:
    {key, name, store, appid, arabic: ours|official|none|unknown, audio: bool|None, id, cover}. ``ours`` = a catalog
    entry (``id``); ``official`` = the Steam store lists Arabic (``audio`` True when with full audio; the store does not
    separate interface text from subtitles); ``none`` = the store does not list it («اطلب تعريبها» with ``name``);
    ``unknown`` = not a Steam game, not on the store, or not asked yet (``pending`` > 0: ask again in a few seconds;
    ``later`` True: some could not be asked now (offline, the store asked us to wait, the hourly cap): try in a while).
    Starts the store lookups (langs.py) for the unknown Steam games unless ``lang_lookup`` is off."""
    lookup = settings.load()["lang_lookup"] is not False
    rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    ask: list[str] = []
    local = scan()
    steam_ids = [g["appid"] for g in local if g["store"] == "steam"]
    answers = langs.known(steam_ids)
    for x in local:
        g = _ours(x, catalog_games)
        row: dict[str, Any] = {"key": x["key"], "name": x["name"], "store": x["store"], "appid": x.get("appid", ""), "id": "",
               "arabic": "unknown", "audio": None, "cover": x["key"]}
        if g is not None:
            seen_ids.add(g["id"])
            row.update(arabic="ours", id=g["id"], name=g["name_ar"], cover=g["id"])
        elif x["store"] == "steam":
            a = answers.get(x["appid"])
            if a in ("text", "audio"):
                row.update(arabic="official", audio=a == "audio")
            elif a == "none":
                row["arabic"] = "none"
            elif a is None:
                ask.append(x["appid"])
        rows.append(row)
    for g in catalog_games:                    # catalog games found through a folder the user chose
        if g["id"] in seen_ids or g.get("install") != "copy":
            continue
        try:
            loc = installer.locate(g) if installer.chosen_paths().get(g["id"]) else None
        except OSError:
            loc = None
        if loc:
            rows.append({"key": g["id"], "name": g["name_ar"], "store": g.get("store", "other"), "appid": g.get("appid", ""),
                         "id": g["id"], "arabic": "ours", "audio": None, "cover": g["id"]})
    order = {"none": 0, "unknown": 1, "official": 2, "ours": 3}
    rows.sort(key=lambda r: (order[r["arabic"]], r["name"].casefold()))
    pending = langs.request(ask) if lookup and ask else (langs.pending() if lookup else 0)
    later = bool(lookup and ask and pending < len(ask))
    return {"ok": True, "lookup": lookup, "pending": pending, "later": later, "games": rows,
            "counts": {k: sum(1 for r in rows if r["arabic"] == k) for k in order}}
