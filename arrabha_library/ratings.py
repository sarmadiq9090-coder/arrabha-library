"""Star ratings of the translations: the site's public summary (ratings.json, rebuilt every 6 hours from the rating page's
answers and published on the site repository's game-data branch; net.fetch_data: that copy first, the frozen one on
https://fastkiwi.app/data/ratings.json only while there is no saved copy), read only, cached; and «قيّم هذا التعريب», which opens the site's rating page for
the installed version (the player picks the stars and one reason and presses «أرسل»; the app itself sends nothing).
Ratings are anonymous and approximate: the site damps floods, but nothing stops one person rating twice."""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from urllib.parse import quote

from . import net, settings
from .common import LibraryError, home, write_json

log = logging.getLogger("arrabha_library")
NAME = "ratings.json"
URL = net.DATA_RAW + NAME                      # first; net.DATA_SITE + NAME (frozen) is the fallback
RATE_URL = "https://fastkiwi.app/ar/games/rate/"
CAP = 512 << 10
TTL_S = 3600
FAIL_TTL_S = 600
MIN_COUNT = 3                       # the site publishes a game from 3 ratings; never show fewer
MAX_RATED = 500                     # «غيّر تقييمك» memory: game id -> rated version, at most this many
REASONS = ("great", "errors", "font", "clipped", "english", "update")
REASON_AR = {"great": "ممتازة", "errors": "أخطاء في الترجمة", "font": "الخط غير واضح",
             "clipped": "نص مقطوع أو خارج مكانه", "english": "كلمات بقيت بالإنجليزية", "update": "لا تعمل بعد تحديث اللعبة"}
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.-]{0,15}$")     # the same rule as the site's rating page
_MEM: dict = {"t": 0.0, "ok": False, "data": None}
_LOCK = threading.Lock()


def cache_path():
    return home() / "ratings-cache.json"


def _int(v, lo: int, hi: int) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi else None


def clean(data) -> dict[str, dict]:
    """{game id: {count, average, reasons: {code: n}}}: only well-formed entries with at least MIN_COUNT ratings."""
    games = data.get("games") if isinstance(data, dict) else None
    out: dict[str, dict] = {}
    for gid, g in (games.items() if isinstance(games, dict) else []):
        if not (isinstance(gid, str) and _ID.match(gid) and isinstance(g, dict)):
            continue
        count, avg = _int(g.get("count"), MIN_COUNT, 10 ** 7), g.get("average")
        if count is None or isinstance(avg, bool) or not isinstance(avg, (int, float)) or not 1 <= avg <= 5:
            continue
        rs0 = g.get("reasons")
        rs = rs0 if isinstance(rs0, dict) else {}
        reasons = {c: n for c in REASONS if (n := _int(rs.get(c), 0, count)) is not None}
        out[gid] = {"count": count, "average": round(float(avg), 1), "reasons": reasons}
        if len(out) >= 5000:
            break
    return out


def _from_disk() -> dict[str, dict]:
    try:
        return clean(json.loads(cache_path().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


def load(now: float | None = None) -> dict[str, dict]:
    """The summary: the network at most once an hour (after a failure, every 10 minutes), else the last good copy;
    {} when there is none. Never raises: ratings are extra, never in the way."""
    now = time.time() if now is None else now
    with _LOCK:
        mem = _MEM["data"]
        age = now - _MEM["t"]
        if mem is not None and 0 <= age < (TTL_S if _MEM["ok"] else FAIL_TTL_S):
            return mem
    try:
        have = bool(mem) or cache_path().is_file()          # a saved copy is never replaced by the frozen fallback
        data = net.fetch_data(NAME, CAP, lambda b: clean(json.loads(b.decode("utf-8"))), fallback=not have, timeout=15)
        ok = True
        try:
            write_json(cache_path(), {"games": data})
        except OSError:
            pass
    except (LibraryError, ValueError, UnicodeDecodeError, OSError) as e:
        log.info("ratings hidden: %s", e)
        data, ok = (mem if mem else _from_disk()), False
    with _LOCK:
        _MEM.update(t=now, ok=ok, data=data)
    return data


def cached() -> dict[str, dict]:
    """What is already known (memory, then the disk copy); never the network."""
    with _LOCK:
        if _MEM["data"] is not None:
            return _MEM["data"]
    return _from_disk()


# ---------------------------------------------------------------- «قيّم هذا التعريب» / «غيّر تقييمك»
def rated() -> dict[str, str]:
    v = settings.load()["rated"]
    return {k: x for k, x in v.items() if isinstance(k, str) and isinstance(x, str)} if isinstance(v, dict) else {}


def rate_url(gid: str, version: str) -> str:
    """The site's rating page for this game and installed version, or a LibraryError when either cannot be sent."""
    if not _ID.match(gid or "") or not VERSION_RE.match(version or ""):
        raise LibraryError("لا يمكن تقييم هذه النسخة من التعريب.", "no_rate")
    return f"{RATE_URL}?id={quote(gid, safe='')}&v={quote(version, safe='')}"


def remember(gid: str, version: str) -> dict[str, str]:
    """Kept on this PC only: which version was rated here (the button then says «غيّر تقييمك»)."""
    with settings._LOCK:
        cur = {k: v for k, v in rated().items() if k != gid}
        cur[gid] = version
        if len(cur) > MAX_RATED:
            cur = dict(list(cur.items())[-MAX_RATED:])
        settings.update(rated=cur)
    return cur


# ---------------------------------------------------------------- «قيّم هذا التعريب» asked once per game (1.3.3)
MAX_ASKED = 500


def asked() -> list[str]:
    v = settings.load()["rate_asked"]
    return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []


def should_ask(gid: str, version: str) -> bool:
    """After a «العب» that follows an install: ask once, for a version that can be rated, never after a rating here."""
    return bool(_ID.match(gid or "") and VERSION_RE.match(version or "")) and gid not in rated() and gid not in asked()


def mark_asked(gid: str) -> list[str]:
    """Kept on this PC only: the games whose one prompt was shown (never shown again, whatever the player chose)."""
    if not _ID.match(gid or ""):
        raise LibraryError("طلب غير معروف.", "bad_id")
    with settings._LOCK:
        cur = [x for x in asked() if x != gid] + [gid]
        settings.update(rate_asked=cur[-MAX_ASKED:])
    return cur[-MAX_ASKED:]
