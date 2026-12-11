"""Does a Steam game have official Arabic? From the store's public appdetails (the same host and endpoint covers.py
already reads for header images): ``supported_languages`` names the languages, and marks the ones with full audio
(``Arabic<strong>*</strong>``). The store data does not separate interface text from subtitles, so the answer is
"text" (Arabic listed), "audio" (listed with full audio), "none" (not listed) or "na" (the store has no page for it).

Privacy and load: asked by appid only (no account, no cookie, no other data), only for games found on this PC that the
catalog does not translate, only when the «حالة العربية» list is opened, and never when the user turned
``lang_lookup`` off. One request at a time from one background thread, at least ``MIN_GAP_S`` apart, at most
``MAX_PER_HOUR`` an hour, a long pause after 429/403. Answers are kept ``TTL_S`` (7 days) in steam-lang.json, so the
list works offline from what is known. Nothing per game is written to the log (it feeds the diagnostics file)."""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from pathlib import Path

from . import covers, net
from .common import LibraryError, home, write_json

log = logging.getLogger("arrabha_library")
URL = "https://" + covers.STORE_API + "/api/appdetails?appids={appid}&filters=basic&l=english"
CAP = 4 << 20
TTL_S = 7 * 24 * 3600
MIN_GAP_S = 1.5
MAX_PER_HOUR = 60
PAUSE_S = 30 * 60                       # after "too many requests" / "forbidden": leave the store alone a while
RETRY_S = 30 * 60                       # an appid that got no answer (offline, a bad reply) is not asked again sooner
START_WORKER = True                     # tests turn the background thread off and call work() themselves
ANSWERS = ("text", "audio", "none", "na")
_LOCK = threading.Lock()
_STATE: dict = {"queue": [], "running": False, "sent": [], "pause_until": 0.0, "failed": {}}
_AR = re.compile(r"(?:^|[,>])\s*Arabic\s*(<strong>\s*\*\s*</strong>)?\s*(?:$|[,<])", re.IGNORECASE)


def cache_path() -> Path:
    return home() / "steam-lang.json"


def _load() -> dict:
    try:
        d = json.loads(cache_path().read_text(encoding="utf-8"))
        apps = d.get("apps") if isinstance(d, dict) else None
        return {k: v for k, v in apps.items() if isinstance(v, dict)} if isinstance(apps, dict) else {}
    except (OSError, ValueError):
        return {}


def known(appids, now: float | None = None) -> dict[str, str]:
    """appid -> answer, for the ones cached and younger than TTL_S."""
    now = time.time() if now is None else now
    with _LOCK:
        apps = _load()
    out = {}
    for a in appids:
        x = apps.get(str(a))
        if x and x.get("ar") in ANSWERS and 0 <= now - float(x.get("t", 0)) < TTL_S:
            out[str(a)] = x["ar"]
    return out


def parse(raw: bytes, appid: str) -> str:
    """The answer from one appdetails response (raises ValueError when it is not the expected JSON)."""
    d = json.loads(raw.decode("utf-8"))
    if not isinstance(d, dict) or not isinstance(d.get(str(appid)), dict):
        raise ValueError("unexpected appdetails shape")
    one = d[str(appid)]
    if not one.get("success"):
        return "na"
    langs = (one.get("data") or {}).get("supported_languages")
    if not isinstance(langs, str):
        return "none"
    m = _AR.search(langs)
    if not m:
        return "none"
    return "audio" if m.group(1) else "text"


def fetch(appid: str) -> bytes:
    """One appdetails GET (patched in tests). Allowed host only, JSON only, capped."""
    return net.fetch_bytes(URL.format(appid=appid), CAP, hosts=covers.STORE_HOSTS, timeout=10, accept="application/json")


def _save(appid: str, ar: str, now: float) -> None:
    with _LOCK:
        apps = _load()
        apps[appid] = {"t": now, "ar": ar}
        for k in [k for k, v in apps.items() if now - float(v.get("t", 0) or 0) > 4 * TTL_S]:
            apps.pop(k, None)                   # games long gone from this PC
        try:
            write_json(cache_path(), {"v": 1, "apps": apps})
        except OSError:
            pass


def _held(t: float) -> bool:
    """The store asked us to wait, or this hour's requests are used up (caller holds _LOCK)."""
    return t < _STATE["pause_until"] or len([x for x in _STATE["sent"] if t - x < 3600]) >= MAX_PER_HOUR


def request(appids, now: float | None = None) -> int:
    """Queue the appids not known yet (digits only; not one that got no answer in the last RETRY_S) and start the
    worker. Returns how many wait: 0 while the store asked us to wait or the hourly cap is reached, so a page that asks
    again while this is above 0 always comes to an end."""
    t = time.time() if now is None else now
    want = [str(a) for a in appids if re.fullmatch(r"[0-9]{1,10}", str(a))]
    have = known(want)
    with _LOCK:
        if _held(t):
            return 0
        q, failed = _STATE["queue"], _STATE["failed"]
        for a in want:
            if a not in have and a not in q and not 0 <= t - failed.get(a, -1e18) < RETRY_S:
                q.append(a)
        n = len(q)
        start = START_WORKER and n and not _STATE["running"]
        if start:
            _STATE["running"] = True
    if start:
        threading.Thread(target=_worker, daemon=True, name="steam-lang").start()
    return n


def pending() -> int:
    with _LOCK:
        return len(_STATE["queue"])


def held(now: float | None = None) -> bool:
    with _LOCK:
        return _held(time.time() if now is None else now)


def _worker() -> None:
    try:
        while work():
            pass
    finally:
        with _LOCK:
            _STATE["running"] = False


def work(sleep=time.sleep, now=time.time) -> bool:
    """Ask the store about the next queued appid (respecting the gap, the hourly cap and a pause). False when the
    queue is empty or the store asked us to stop for now (the queue is then dropped: the next opening asks again)."""
    with _LOCK:
        if not _STATE["queue"]:
            return False
        t = now()
        if t < _STATE["pause_until"]:
            _STATE["queue"].clear()
            return False
        sent = [x for x in _STATE["sent"] if t - x < 3600]
        _STATE["sent"] = sent
        if len(sent) >= MAX_PER_HOUR:
            _STATE["queue"].clear()
            return False
        wait = MIN_GAP_S - (t - sent[-1]) if sent else 0.0
        appid = _STATE["queue"][0]
    if wait > 0:
        sleep(wait)
    with _LOCK:
        _STATE["sent"].append(now())
    try:
        ar = parse(fetch(appid), appid)
    except LibraryError as e:
        with _LOCK:
            if e.code == "http" and e.detail in ("429", "403"):
                _STATE["pause_until"] = now() + PAUSE_S
                _STATE["queue"].clear()
                log.info("steam store asked us to slow down: pausing the Arabic lookups")
                return False
            if appid in _STATE["queue"]:
                _STATE["queue"].remove(appid)     # offline or one bad answer: unknown for now, asked again later
            _STATE["failed"][appid] = now()
        return True
    except (ValueError, UnicodeDecodeError, AttributeError, TypeError):
        ar = ""
    with _LOCK:
        if appid in _STATE["queue"]:
            _STATE["queue"].remove(appid)
        if not ar:
            _STATE["failed"][appid] = now()
    if ar:
        _save(appid, ar, now())
    return True


def reset() -> None:
    """Tests: forget the queue, the pacing and any pause."""
    with _LOCK:
        _STATE.update(queue=[], running=False, sent=[], pause_until=0.0, failed={})
