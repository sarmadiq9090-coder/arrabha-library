"""«الأكثر طلباً»: the public list of requested games from the site (https://fastkiwi.app/data/game-requests.json, rebuilt
from the requests form every 6 hours), read only. «أريدها أيضاً» opens the site's request page with the name filled in;
the app itself never sends anything."""
from __future__ import annotations

import json
import logging
import time
from typing import Any
from urllib.parse import quote

from . import catalog, net
from .common import LibraryError, fold, home, write_json

log = logging.getLogger("arrabha_library")
URL = "https://fastkiwi.app/data/game-requests.json"
CAP = 512 << 10
TTL_S = 3600
MAX_ITEMS = 50
UNAVAILABLE_AR = "تعذّر تحميل قائمة الطلبات الآن. تحقق من اتصالك ثم حاول مرة أخرى."
_MEM: dict = {"t": 0.0, "data": None}


def cache_path():
    return home() / "requests-cache.json"


def clean(data) -> dict:
    """{updated, requests: [{name, count, latest}]}: only well-formed entries, at most MAX_ITEMS, most requested first."""
    out: list[dict[str, Any]] = []
    reqs = data.get("requests") if isinstance(data, dict) else None
    for r in reqs if isinstance(reqs, list) else []:
        if not isinstance(r, dict):
            continue
        name, count = r.get("name"), r.get("count")
        if not (isinstance(name, str) and 2 <= len(name.strip()) <= 80):
            continue
        if not isinstance(count, int) or isinstance(count, bool) or count < 1:
            continue
        lt = r.get("latest")
        latest = lt if isinstance(lt, str) and len(lt) == 10 else ""
        out.append({"name": name.strip(), "count": min(count, 10 ** 6), "latest": latest})
    out.sort(key=lambda x: (-x["count"], x["name"]))
    upd = data.get("updated") if isinstance(data, dict) else None
    return {"updated": upd if isinstance(upd, str) and len(upd) == 10 else "", "requests": out[:MAX_ITEMS]}


def load(refresh: bool = False, now: float | None = None) -> dict:
    """The list (network at most once an hour; the last good copy when offline), or a LibraryError."""
    now = time.time() if now is None else now
    if not refresh and _MEM["data"] is not None and now - _MEM["t"] < TTL_S:
        return _MEM["data"]
    try:
        data = clean(json.loads(net.fetch_bytes(URL, CAP, accept="application/json", timeout=15).decode("utf-8")))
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


def with_catalog(data: dict, games: list[dict]) -> dict:
    """Mark the requests that already have a translation in the catalog (same name, folded)."""
    have = {}
    for g in games:
        for n in (g.get("name_en"), g.get("name_ar")):
            if n:
                have[fold(n)] = g["id"]
    reqs = [dict(r, game=have.get(fold(r["name"]), "")) for r in data["requests"]]
    return dict(data, requests=reqs)


def request_page(name: str) -> str:
    """The site's request page with the name filled in (no account needed; the visitor presses «أرسل»)."""
    return catalog.REQUEST_URL + "?name=" + quote(name.strip()[:80], safe="")
