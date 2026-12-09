"""HTTPS downloads from a fixed list of hosts only. Every redirect hop is checked again; the size is capped."""
from __future__ import annotations

import hashlib
import http.client
import os
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from . import jobs
from .common import LibraryError

# exact host names (no subdomain wildcard, no user:pass@, default port only)
ALLOWED_HOSTS = frozenset({"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com",
                           "fastkiwi.app"})
MAX_REDIRECTS = 5
TIMEOUT = 60
UA = "ArrabhaLibrary"

HOST_AR = "رابط التنزيل ليس من المواقع المسموح بها (GitHub أو fastkiwi.app)، فلم ننزّل شيئاً."
NET_AR = "تعذّر التنزيل: {why}. تحقق من اتصالك بالإنترنت ثم حاول مرة أخرى."
BIG_AR = "الملف أكبر من الحجم المذكور في الفهرس، فأوقفنا التنزيل."


API_HOST = "api.github.com"          # download counts only (counts.py), never a file download


def allowed_url(url: str, hosts: frozenset = ALLOWED_HOSTS) -> bool:
    """https, an allowed host exactly, no credentials, no port other than 443."""
    if not isinstance(url, str) or len(url) > 2048:
        return False
    try:
        u = urlsplit(url)
        port = u.port
    except ValueError:
        return False
    if u.scheme != "https" or u.username is not None or u.password is not None:
        return False
    if port not in (None, 443):
        return False
    return (u.hostname or "").lower() in hosts


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS

    def __init__(self, hosts: frozenset = ALLOWED_HOSTS):
        super().__init__()
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed_url(newurl, self.hosts):
            raise LibraryError(HOST_AR, "host", f"redirect to {newurl[:200]}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, timeout: int = TIMEOUT, hosts: frozenset = ALLOWED_HOSTS, accept: str = "*/*"):
    if not allowed_url(url, hosts):
        raise LibraryError(HOST_AR, "host", url[:200])
    opener = urllib.request.build_opener(_Redirects(hosts))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    try:
        resp = opener.open(req, timeout=timeout)
    except LibraryError:
        raise
    except urllib.error.HTTPError as e:
        raise LibraryError(NET_AR.format(why=f"HTTP {e.code}"), "http", str(e.code)) from e
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as e:
        raise LibraryError(NET_AR.format(why="لا اتصال بالموقع"), "network", str(e)[:300]) from e
    final = resp.geturl() or url
    if not allowed_url(final, hosts):
        resp.close()
        raise LibraryError(HOST_AR, "host", f"final {final[:200]}")
    return resp


def _stream(resp, cap: int, sink) -> tuple[int, str]:
    try:
        total = int(resp.headers.get("Content-Length") or 0)
    except ValueError:
        total = 0
    if total > cap:
        raise LibraryError(BIG_AR, "too_big", str(total))
    h = hashlib.sha256()
    got = 0
    while True:
        try:
            b = resp.read(1 << 20)
        except (OSError, http.client.HTTPException) as e:
            raise LibraryError(NET_AR.format(why="انقطع الاتصال أثناء التنزيل"), "network", str(e)[:200]) from e
        if not b:
            break
        got += len(b)
        if got > cap:
            raise LibraryError(BIG_AR, "too_big", str(got))
        h.update(b)
        sink(b)
        jobs.progress(got, total or cap)
    if total and got != total:
        raise LibraryError(NET_AR.format(why="انقطع الاتصال أثناء التنزيل"), "network", f"{got} of {total}")
    return got, h.hexdigest()


def fetch_bytes(url: str, cap: int, hosts: frozenset = ALLOWED_HOSTS, timeout: int = TIMEOUT,
                accept: str = "*/*") -> bytes:
    buf = bytearray()
    with _open(url, timeout, hosts, accept) as resp:
        _stream(resp, cap, buf.extend)
    return bytes(buf)


def fetch_file(url: str, dest: Path, cap: int, sha256: str) -> Path:
    """Download ``url`` to ``dest`` + '.part'; renamed to ``dest`` only when the sha256 matches. The part file is
    deleted on any failure."""
    dest = Path(dest)
    part = dest.with_name(dest.name + ".part")
    part.unlink(missing_ok=True)
    try:
        with _open(url) as resp, open(part, "wb") as f:
            _, digest = _stream(resp, cap, f.write)
            f.flush()
            os.fsync(f.fileno())
        if digest != sha256.lower():
            raise LibraryError("الملف المنزَّل لا يطابق البصمة (sha256) في الفهرس، فرفضناه ولم نغيّر شيئاً.",
                               "sha256", digest)
        os.replace(part, dest)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return dest
