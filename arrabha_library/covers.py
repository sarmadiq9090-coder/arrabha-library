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

STEAM_HOSTS = frozenset({"shared.akamai.steamstatic.com", "cdn.akamai.steamstatic.com"})
HOSTS = net.ALLOWED_HOSTS | STEAM_HOSTS          # image GETs only (this module)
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


def _magic_ok(ctype: str, data: bytes) -> bool:
    return {"image/jpeg": data[:3] == b"\xff\xd8\xff", "image/png": data[:8] == b"\x89PNG\r\n\x1a\n",
            "image/gif": data[:6] in (b"GIF87a", b"GIF89a"),
            "image/webp": data[:4] == b"RIFF" and data[8:12] == b"WEBP"}.get(ctype, False)


def fetch_image(url: str) -> tuple[bytes, str]:
    """GET one image: allowed host on every hop, an image Content-Type, ≤ 1 MB, real image bytes."""
    with net._open(url, 15, HOSTS, "image/*") as resp:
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
    return _cached(game["id"], candidates(game), now)


def get_shot(game: dict, n: int, side: str, now: float | None = None) -> tuple[bytes, str] | None:
    """One before/after picture of the gallery, same rules and cache as the covers."""
    shots = game.get("shots") or []
    if side not in ("before", "after") or not 0 <= n < len(shots):
        return None
    url = shots[n][side]
    return _cached(f"{game['id']}--{n}-{side}", [url] if net.allowed_url(url, HOSTS) else [], now)


def _cached(gid: str, urls: list[str], now: float | None) -> tuple[bytes, str] | None:
    now = time.time() if now is None else now
    meta_p = _dir() / f"{gid}.json"
    with _LOCK:
        try:
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
            age = now - float(meta["t"])
            if meta.get("ctype") is None and age < MISS_TTL_S:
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
    with _LOCK:
        try:
            if got:
                f = _dir() / f"{gid}{TYPES[got[1]]}"
                tmp = f.with_name(f.name + ".tmp")
                tmp.write_bytes(got[0])
                tmp.replace(f)
            write_json(meta_p, {"t": now, "ctype": got[1] if got else None})
        except OSError:
            pass
    return got
