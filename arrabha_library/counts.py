"""«نُزّل N مرة»: a release asset's public download count from the GitHub API (no token, nothing identifying).
Cached 24 hours; any failure (rate limit, offline, a non-GitHub URL) just hides the count."""
from __future__ import annotations

import json
import logging
import threading
import time
from urllib.parse import quote, unquote, urlsplit

from . import net
from .common import LibraryError, home, write_json

log = logging.getLogger("arrabha_library")

TTL_S = 24 * 3600
FAIL_TTL_S = 3600                     # a failure is not retried for an hour (rate limits)
API_HOSTS = frozenset({net.API_HOST})
_LOCK = threading.Lock()


def release_of(zip_url: str) -> tuple[str, str, str, str] | None:
    """(owner, repo, tag, file) of https://github.com/<owner>/<repo>/releases/download/<tag>/<file>, else None."""
    if not net.allowed_url(zip_url):
        return None
    u = urlsplit(zip_url)
    if (u.hostname or "").lower() != "github.com" or u.query or u.fragment:
        return None
    parts = u.path.split("/")
    if len(parts) != 7 or parts[0] != "" or parts[3] != "releases" or parts[4] != "download":
        return None
    owner, repo, tag, name = parts[1], parts[2], unquote(parts[5]), unquote(parts[6])
    if not all((owner, repo, tag, name)):
        return None
    return owner, repo, tag, name


def _cache_file():
    return home() / "download-counts.json"


def _read_cache() -> dict:
    try:
        d = json.loads(_cache_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _fetch(owner: str, repo: str, tag: str) -> dict:
    url = f"https://api.github.com/repos/{quote(owner)}/{quote(repo)}/releases/tags/{quote(tag, safe='')}"
    raw = net.fetch_bytes(url, 1 << 20, hosts=API_HOSTS, timeout=10, accept="application/vnd.github+json")
    return json.loads(raw.decode("utf-8"))


def count(zip_url: str, now: float | None = None) -> int | None:
    """The asset's download_count, or None (hidden)."""
    rel = release_of(zip_url)
    if rel is None:
        return None
    now = time.time() if now is None else now
    with _LOCK:
        cache = _read_cache()
        hit = cache.get(zip_url)
        if isinstance(hit, dict) and isinstance(hit.get("t"), (int, float)):
            age = now - hit["t"]
            if hit.get("n") is None and age < FAIL_TTL_S:
                return None
            if isinstance(hit.get("n"), int) and age < TTL_S:
                return hit["n"]
    n = None
    try:
        data = _fetch(rel[0], rel[1], rel[2])
        for a in data.get("assets", []) if isinstance(data, dict) else []:
            if isinstance(a, dict) and a.get("name") == rel[3] and isinstance(a.get("download_count"), int):
                n = a["download_count"]
                break
    except (LibraryError, ValueError, UnicodeDecodeError, OSError, AttributeError, TypeError) as e:
        log.info("download count hidden for %s: %s", zip_url, e)
        n = None
    with _LOCK:
        cache = _read_cache()
        cache[zip_url] = {"n": n, "t": now}
        try:
            write_json(_cache_file(), cache)
        except OSError:
            pass
    return n
