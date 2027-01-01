"""«تعريبات الفرق»: the games other Arabic teams translated, gathered in one list with who made each (owner 2027-01-01).
https://fastkiwi.app/data/ready-arabic.json, read only, at most once a day, the last good copy when offline. Nothing of
theirs is downloaded or installed by this program: «افتح» opens the page of the team that made it, and only an address on
that team's own site (checked again here)."""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Any
from urllib.parse import urlsplit

from . import covers, mygames, net
from .common import LibraryError, fold, home, write_json

log = logging.getLogger("arrabha_library")
URL = net.DATA_SITE + "ready-arabic.json"
PAGES = "https://fastkiwi.app/ar/games/ready/"
CAP = 4 << 20
TTL_S = 24 * 3600
MAX_GAMES = 10000
UNAVAILABLE_AR = "تعذّر تحميل قائمة تعريبات الفرق الآن. تحقق من اتصالك ثم حاول مرة أخرى."
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,79}")
_MEM: dict = {"t": -1e18, "data": None}


def cache_path():
    return home() / "ready-arabic-cache.json"


def _https(u: object) -> str:
    """The host of a plain https address, else ''."""
    if not isinstance(u, str) or len(u) > 500 or re.search(r"[\s\"<>\\]", u):
        return ""
    try:
        p = urlsplit(u)
        return (p.hostname or "") if p.scheme == "https" and p.port is None and not p.username else ""
    except ValueError:
        return ""


def _text(v: object, n: int) -> str:
    return " ".join(v.split())[:n] if isinstance(v, str) else ""


def clean(data: Any) -> dict:
    """{updated, sources: {id: {name, home}}, games: [{id, name, appid, official, from: [{s, url, by}]}]}: only well-formed
    entries whose address is on their own source's site."""
    data = data if isinstance(data, dict) else {}
    src = {}
    for s in data.get("sources") or []:
        if isinstance(s, dict) and _ID.fullmatch(str(s.get("id"))) and _text(s.get("name"), 60) and _https(s.get("home")):
            src[s["id"]] = {"name": _text(s["name"], 60), "home": s["home"]}
    games = []
    for g in (data.get("games") or [])[:MAX_GAMES]:
        if not isinstance(g, dict) or not _ID.fullmatch(str(g.get("id"))) or not _text(g.get("name"), 150):
            continue
        at = [{"s": f["s"], "url": f["url"], "by": _text(f.get("by"), 60)} for f in g.get("from") or []
              if isinstance(f, dict) and f.get("s") in src and _https(f.get("url")) and
              (f["url"] + "/").startswith(src[f["s"]]["home"].rstrip("/") + "/")]
        if at:
            appid = str(g.get("appid") or "")
            games.append({"id": g["id"], "name": _text(g["name"], 150), "appid": appid if re.fullmatch(r"[0-9]{1,10}", appid) else "",
                          "official": g.get("official") if g.get("official") in ("text", "audio", "none") else "", "from": at,
                          "pic": g.get("pic") is True, "dev": _text(g.get("dev"), 80), "pub": _text(g.get("pub"), 80),
                          "year": _text(g.get("year"), 4), "plat": [_text(x, 30) for x in (g.get("plat") or [])[:12] if _text(x, 30)],
                          "genres": [_text(x, 30) for x in (g.get("genres") or [])[:6] if _text(x, 30)]})
    return {"updated": _text(data.get("updated"), 10), "sources": src, "games": games}


def load(now: float | None = None) -> dict:
    now = time.time() if now is None else now
    if _MEM["data"] is not None and 0 <= now - _MEM["t"] < TTL_S:
        return _MEM["data"]
    try:
        raw = json.loads(net.fetch_bytes(URL, CAP, timeout=15, accept="application/json").decode("utf-8"))
        data = clean(raw)
        if not data["games"]:
            raise ValueError("no games in the list")
        try:
            write_json(cache_path(), raw)
        except OSError:
            pass
        _MEM.update(t=now, data=data)
        return data
    except (LibraryError, ValueError, UnicodeDecodeError) as e:
        log.info("ready list: %s", e)
    try:
        data = clean(json.loads(cache_path().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        raise LibraryError(UNAVAILABLE_AR, "network") from None
    _MEM.update(t=now - TTL_S + 600, data=data)                     # the saved copy: asked again in ten minutes
    return data


def view() -> dict:
    """The list for the page, each game with ``owned`` (on this PC, by its Steam number or its exact name); owned first."""
    d = load()
    local = mygames.scan()
    ids = {x["appid"] for x in local if x["store"] == "steam"}
    names = {fold(x["name"]) for x in local if x["store"] != "steam"}
    games = [dict(g, owned=(g["appid"] in ids if g["appid"] else False) or fold(g["name"]) in names) for g in d["games"]]
    games.sort(key=lambda g: (not g["owned"], g["name"].casefold()))
    return {"ok": True, "updated": d["updated"], "sources": d["sources"], "games": games}


def picture(gid: str, kind: str) -> tuple[bytes, str] | None:
    """One game's picture from its page on our site (``cover`` tall, ``wide``), cached like the other covers."""
    if kind not in ("cover", "wide") or not any(g["id"] == gid and g["pic"] for g in load()["games"]):
        return None
    return covers._cached(f"ready--{gid}--{kind}", [f"{PAGES}{gid}/{kind}.webp"], None)


def address(gid: str, n: int) -> str:
    """The address behind «افتح»: taken from the list, never from the page's request."""
    for g in load()["games"]:
        if g["id"] == gid and 0 <= n < len(g["from"]):
            return g["from"][n]["url"]
    raise LibraryError("لم نجد هذه اللعبة في القائمة. حدّث الصفحة.", "unknown_game")
