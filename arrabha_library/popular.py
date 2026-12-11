"""«الأكثر طلباً»: the public list of requested games from the site (game-requests.json, rebuilt from the requests form
every 6 hours and published on the site repository's game-data branch; net.fetch_data: that copy first, the frozen one on
https://fastkiwi.app/data/game-requests.json only while there is no saved copy), read only. «أريدها أيضاً» opens the site's request page with the name filled in;
the app itself never sends anything."""
from __future__ import annotations

import json
import logging
import re
import time
import unicodedata
from typing import Any
from urllib.parse import quote

from . import catalog, net, settings
from .common import LibraryError, fold, home, write_json

log = logging.getLogger("arrabha_library")
NAME = "game-requests.json"
URL = net.DATA_RAW + NAME                      # first; net.DATA_SITE + NAME (frozen) is the fallback
CAP = 512 << 10
TTL_S = 3600
MAX_ITEMS = 50
MAX_FOLLOWED = 50
UNAVAILABLE_AR = "تعذّر تحميل قائمة الطلبات الآن. تحقق من اتصالك ثم حاول مرة أخرى."
_MEM: dict = {"t": 0.0, "data": None}


def cache_path():
    return home() / "requests-cache.json"


# The site filters names before publishing (tools/sync-game-requests.mjs); these are re-checked here in case the file is
# old, edited by hand or not from that script: a shown name never carries a link, an e-mail, an @handle, a phone-like
# number, invisible / control characters, or a rating row (@rate|...).
_LINK = re.compile(r"(?:[a-z][a-z0-9+.-]*://|www\.)|\S@\S+\.\S|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|net|org|io|gg|tv|me|ly|app|"
                   r"dev|xyz|ru|cn|info|biz|co|ws|to|cc|link|click|shop|store|site|online|top|vip)\b", re.I)
_HANDLE = re.compile(r"(?:^|[^\w])@[\w.]{2,}")
_PHONE = re.compile(r"\+?\d(?:[\s().\/-]*\d){6,}")


def safe_name(name: object) -> str:
    """The name trimmed, or '' when it must not be shown."""
    if not isinstance(name, str):
        return ""
    n = " ".join(name.split())
    if not 2 <= len(n) <= 80 or n.startswith("@"):
        return ""
    if any(unicodedata.category(c) in ("Cc", "Cf", "Co", "Cs") for c in n):
        return ""
    if not any(c.isalpha() for c in n):
        return ""
    if _LINK.search(n) or _HANDLE.search(n) or _PHONE.search(n):
        return ""
    return n


def clean(data) -> dict:
    """{updated, requests: [{name, count, latest}]}: only well-formed entries with a safe name, at most MAX_ITEMS, most
    requested first."""
    out: list[dict[str, Any]] = []
    reqs = data.get("requests") if isinstance(data, dict) else None
    for r in reqs if isinstance(reqs, list) else []:
        if not isinstance(r, dict):
            continue
        name, count = safe_name(r.get("name")), r.get("count")
        if not name:
            continue
        if not isinstance(count, int) or isinstance(count, bool) or count < 1:
            continue
        lt = r.get("latest")
        latest = lt if isinstance(lt, str) and len(lt) == 10 else ""
        out.append({"name": name, "count": min(count, 10 ** 6), "latest": latest})
    out.sort(key=lambda x: (-x["count"], x["name"]))
    upd = data.get("updated") if isinstance(data, dict) else None
    return {"updated": upd if isinstance(upd, str) and len(upd) == 10 else "", "requests": out[:MAX_ITEMS]}


def load(refresh: bool = False, now: float | None = None) -> dict:
    """The list (network at most once an hour; the last good copy when offline), or a LibraryError."""
    now = time.time() if now is None else now
    if not refresh and _MEM["data"] is not None and now - _MEM["t"] < TTL_S:
        return _MEM["data"]
    try:
        have = _MEM["data"] is not None or cache_path().is_file()   # a saved copy is never replaced by the frozen fallback
        data = net.fetch_data(NAME, CAP, lambda b: clean(json.loads(b.decode("utf-8"))), fallback=not have, timeout=15)
        try:
            write_json(cache_path(), data)
        except OSError:
            pass
        data["offline"] = False
    except (LibraryError, ValueError, UnicodeDecodeError) as e:
        log.info("requests list: %s", e)
        try:
            data = clean(json.loads(cache_path().read_text(encoding="utf-8")))
            data["offline"] = True
        except (OSError, ValueError):
            raise LibraryError(UNAVAILABLE_AR, "network") from None
    _MEM.update(t=now, data=data)
    return data


def _names(games: list[dict]) -> dict[str, dict]:
    have: dict[str, dict] = {}
    for g in games:
        for n in (g.get("name_en"), g.get("name_ar")):
            if n:
                have[fold(n)] = g
    return have


def with_catalog(data: dict, games: list[dict]) -> dict:
    """Mark the requests that already have a translation in the catalog (same name, folded), and the ones followed."""
    have = _names(games)
    mine = {fold(n) for n in followed()}
    reqs = [dict(r, game=have.get(fold(r["name"]), {}).get("id", ""), followed=fold(r["name"]) in mine)
            for r in data["requests"]]
    return dict(data, requests=reqs)


# ---------------------------------------------------------------- «أخبرني حين يصير معرّباً»
def followed() -> list[str]:
    v = settings.load()["followed"]
    return [n for n in v if isinstance(n, str)] if isinstance(v, list) else []


def follow(name: str, on: bool) -> list[str]:
    """Remember (or forget) a game name to be told about once its translation is in the catalog. Kept on this PC
    only; nothing is sent."""
    name = " ".join(str(name or "").split())[:80]
    if len(name) < 2:
        raise LibraryError("اكتب اسم اللعبة أولاً.", "no_name")
    with settings._LOCK:
        cur = [n for n in followed() if fold(n) != fold(name)]
        if on:
            if len(cur) >= MAX_FOLLOWED:
                raise LibraryError(f"تتابع {MAX_FOLLOWED} لعبة الآن، وهذا الحد. ألغِ متابعة لعبة أولاً.", "too_many")
            cur.append(name)
        settings.update(followed=cur)
    return cur


def followed_ids() -> list[str]:
    """The «قريباً» items followed by id (catalog.parse_upcoming): told about once an entry with that id appears."""
    v = settings.load()["followed_ids"]
    return [x for x in v if isinstance(x, str) and catalog._ID.match(x)] if isinstance(v, list) else []


def follow_upcoming(item: dict, on: bool) -> dict:
    """«أخبرني حين تجهز» on a «قريباً» item: the same follow as a requested game, by its id (the published entry keeps
    the id) and so also found when it is published under another name. Turning it off forgets its names too."""
    with settings._LOCK:
        ids = [x for x in followed_ids() if x != item["id"]]
        names = followed()
        if on:
            if len(ids) >= MAX_FOLLOWED:
                raise LibraryError(f"تتابع {MAX_FOLLOWED} لعبة الآن، وهذا الحد. ألغِ متابعة لعبة أولاً.", "too_many")
            ids.append(item["id"])
        else:
            gone = {fold(item.get("name_ar", "")), fold(item.get("name_en", ""))}
            names = [n for n in names if fold(n) not in gone]
        settings.update(followed_ids=ids, followed=names)
    return {"followed": names, "followed_ids": ids}


def is_followed(item: dict) -> bool:
    mine = {fold(n) for n in followed()}
    return item["id"] in followed_ids() or bool({fold(item.get("name_ar", "")), fold(item.get("name_en", ""))} & mine)


def arrived(games: list[dict]) -> list[dict]:
    """The followed games now in the catalog (by name, or by the id of a followed «قريباً» item):
    [{id, name_ar, kind: followed, version}]; each is said once (it stops being followed here)."""
    if not games:
        return []
    have = _names(games)
    by_id = {g["id"]: g for g in games}
    with settings._LOCK:
        out, keep, keep_ids = [], [], []
        for gid in followed_ids():
            g = by_id.get(gid)
            if g is None:
                keep_ids.append(gid)
            else:
                out.append({"id": g["id"], "name_ar": g["name_ar"], "kind": "followed", "version": g.get("version", "")})
        said = {x["id"] for x in out}
        for n in followed():
            g = have.get(fold(n))
            if g is None:
                keep.append(n)
            elif g["id"] not in said:
                said.add(g["id"])
                out.append({"id": g["id"], "name_ar": g["name_ar"], "kind": "followed", "version": g.get("version", "")})
        if out:
            settings.update(followed=keep, followed_ids=keep_ids)
    return out


def request_page(name: str) -> str:
    """The site's request page with the name filled in (no account needed; the visitor presses «أرسل»)."""
    return catalog.REQUEST_URL + "?name=" + quote(name.strip()[:80], safe="")
