"""Card images through our own server (/api/cover/<id>): the page never calls another host. Steam's own store
header for a Steam appid (two official hosts), or the catalog's "cover" / first "after" shot. Images only
(Content-Type image/*, magic bytes checked), 1 MB cap, cached 7 days in covers/. Never bundled with the app."""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

from . import net
from .common import LibraryError, home, write_json

log = logging.getLogger("arrabha_library")

STEAM_HOSTS = frozenset({"shared.akamai.steamstatic.com", "cdn.akamai.steamstatic.com",
                         "shared.fastly.steamstatic.com", "cdn.fastly.steamstatic.com",
                         "shared.cloudflare.steamstatic.com", "cdn.cloudflare.steamstatic.com"})
HOSTS = net.ALLOWED_HOSTS | STEAM_HOSTS          # image GETs only (this module)
STORE_API = "store.steampowered.com"             # appdetails JSON only: the real header_image of newer apps
STORE_HOSTS = frozenset({STORE_API})
CACHE_V = 2                                      # misses saved before the store lookup existed are retried
CAP = 1 << 20
TTL_S = 7 * 24 * 3600
MISS_TTL_S = 24 * 3600
TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}
_LOCK = threading.Lock()


def candidates(game: dict) -> list[str]:
    out = []
    if game.get("cover"):
        out.append(game["cover"])
    if game.get("store") == "steam" and str(game.get("appid", "")).isdigit():
        a = game["appid"]
        out += [f"https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/{a}/header.jpg",
                f"https://cdn.akamai.steamstatic.com/steam/apps/{a}/header.jpg"]
    for s in game.get("shots") or []:
        out.append(s["after"])
        break
    return [u for u in out if net.allowed_url(u, HOSTS)]


def steam_header(appid: str) -> str | None:
    """The store's own header_image URL for ``appid``. Newer apps keep it under a hashed folder
    (.../apps/<appid>/<hash>/header.jpg), so the plain .../apps/<appid>/header.jpg is a 404 for them."""
    if not str(appid).isdigit():
        return None
    url = f"https://{STORE_API}/api/appdetails?appids={appid}&filters=basic"
    try:
        raw = net.fetch_bytes(url, 4 << 20, hosts=STORE_HOSTS, timeout=10, accept="application/json")
        d = json.loads(raw.decode("utf-8")).get(str(appid)) or {}
        u = (d.get("data") or {}).get("header_image") if d.get("success") else None
    except (LibraryError, ValueError, UnicodeDecodeError, AttributeError, TypeError) as e:
        log.info("steam appdetails %s: %s", appid, e)
        return None
    return u if isinstance(u, str) and net.allowed_url(u, STEAM_HOSTS) else None


def _magic_ok(ctype: str, data: bytes) -> bool:
    return {"image/jpeg": data[:3] == b"\xff\xd8\xff", "image/png": data[:8] == b"\x89PNG\r\n\x1a\n",
            "image/gif": data[:6] in (b"GIF87a", b"GIF89a"),
            "image/webp": data[:4] == b"RIFF" and data[8:12] == b"WEBP"}.get(ctype, False)


def fetch_image(url: str) -> tuple[bytes, str]:
    """GET one image: allowed host on every hop, an image Content-Type, ≤ 1 MB, real image bytes."""
    with net._open(url, 10, HOSTS, "image/*") as resp:
        ctype = str(resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype not in TYPES:
            raise LibraryError("ليست صورة", "not_image", ctype)
        buf = bytearray()
        net._stream(resp, CAP, buf.extend)
    data = bytes(buf)
    if not _magic_ok(ctype, data):
        raise LibraryError("ليست صورة", "not_image", "magic")
    return data, ctype


def _dir() -> Path:
    p = home() / "covers"
    p.mkdir(parents=True, exist_ok=True)
    return p


def get(game: dict, now: float | None = None) -> tuple[bytes, str] | None:
    """(bytes, content type) or None (the page then shows the styled title block)."""
    appid = str(game.get("appid", "")) if game.get("store") == "steam" else ""
    return _cached(game["id"], candidates(game), now, appid)


def get_shot(game: dict, n: int, side: str, now: float | None = None) -> tuple[bytes, str] | None:
    """One before/after picture of the gallery, same rules and cache as the covers."""
    shots = game.get("shots") or []
    if side not in ("before", "after") or not 0 <= n < len(shots):
        return None
    url = shots[n][side]
    return _cached(f"{game['id']}--{n}-{side}", [url] if net.allowed_url(url, HOSTS) else [], now)


def _cached(gid: str, urls: list[str], now: float | None, appid: str = "") -> tuple[bytes, str] | None:
    now = time.time() if now is None else now
    meta_p = _dir() / f"{gid}.json"
    with _LOCK:
        try:
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
            age = now - float(meta["t"])
            if meta.get("ctype") is None and age < MISS_TTL_S and meta.get("v") == CACHE_V:
                return None
            if meta.get("ctype") in TYPES and age < TTL_S:
                data = (_dir() / f"{gid}{TYPES[meta['ctype']]}").read_bytes()
                if _magic_ok(meta["ctype"], data):
                    return data, meta["ctype"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
    got = None
    for url in urls:
        try:
            got = fetch_image(url)
            break
        except LibraryError as e:
            log.info("cover %s: %s", url, e)
    if got is None and appid:
        u = steam_header(appid)
        if u:
            try:
                got = fetch_image(u)
            except LibraryError as e:
                log.info("cover %s: %s", u, e)
    with _LOCK:
        try:
            if got:
                f = _dir() / f"{gid}{TYPES[got[1]]}"
                tmp = f.with_name(f.name + ".tmp")
                tmp.write_bytes(got[0])
                tmp.replace(f)
            write_json(meta_p, {"t": now, "ctype": got[1] if got else None, "v": CACHE_V})
        except OSError:
            pass
    return got

# ---------------------------------------------------------------- warm-up and clean-up
PRUNE_S = 30 * 86400
_WARM = threading.Lock()


def prune(now: float | None = None) -> int:
    """Pictures not refreshed for 30 days (games gone from the catalog): deleted. Returns the count."""
    now = time.time() if now is None else now
    n = 0
    with _LOCK:
        for f in list(_dir().iterdir()):
            try:
                if f.is_file() and now - f.stat().st_mtime > PRUNE_S:
                    f.unlink()
                    n += 1
            except OSError:
                continue
    return n


def warm(games: list[dict]) -> None:
    """In the background after the catalog loads: fetch the covers not cached yet, one at a time, so the next scroll
    (and the next start) shows them at once. One warm-up at a time; a failure is only logged."""
    if not _WARM.acquire(blocking=False):
        return
    try:
        prune()
        for g in games:
            if candidates(g) or g.get("store") == "steam":
                try:
                    get(g)
                except Exception:  # noqa: BLE001 - a picture never matters enough to stop
                    log.info("cover warm-up of %s failed", g.get("id"), exc_info=True)
    finally:
        _WARM.release()
