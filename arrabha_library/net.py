"""HTTPS downloads from a fixed list of hosts only. Every redirect hop is checked again; the size is capped."""
from __future__ import annotations

import hashlib
import http.client
import json
import logging
import os
import re
import time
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
TIMEOUT = 30                         # per connect / per read: a stalled connection is noticed (and retried) sooner
UA = "ArrabhaLibrary"
log = logging.getLogger("arrabha_library")

HOST_AR = "رابط التنزيل ليس من المواقع المسموح بها (GitHub أو fastkiwi.app)، فلم ننزّل شيئاً."
NET_AR = "تعذّر التنزيل: {why}. تحقق من اتصالك بالإنترنت ثم حاول مرة أخرى."
BIG_AR = "الملف أكبر من الحجم المذكور في الفهرس، فأوقفنا التنزيل."


API_HOST = "api.github.com"          # download counts only (counts.py), never a file download

# The site's public game data (ratings.json, game-requests.json, ...): its 6-hourly sync publishes them on the site
# repository's branch game-data; the copies on fastkiwi.app/data/ (main) are frozen, the fallback. Of
# raw.githubusercontent.com only this exact prefix followed by a plain file name is allowed, and only for these reads
# (DATA_HOSTS), never for a download of a translation or a cover.
DATA_RAW = "https://raw.githubusercontent.com/sarmadiq9090-coder/sarmadiq9090-coder.github.io/game-data/data/"
DATA_SITE = "https://fastkiwi.app/data/"
DATA_HOSTS = ALLOWED_HOSTS | {DATA_RAW}     # an entry starting with https:// is an exact URL prefix, not a host
DATA_RAW_TIMEOUT = 8                        # the first of two tries: short, so offline the two do not add up
_DATA_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,40}\.json")


def _under_prefix(u, prefix: str) -> bool:
    p = urlsplit(prefix)
    if (u.hostname or "").lower() != p.hostname or u.query or u.fragment or not u.path.startswith(p.path):
        return False
    return _DATA_NAME.fullmatch(u.path[len(p.path):]) is not None


def allowed_url(url: object, hosts: frozenset = ALLOWED_HOSTS) -> bool:
    """https, an allowed host exactly (or, for an ``https://`` entry, that exact URL prefix + a plain file name), no
    credentials, no port other than 443."""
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
    if (u.hostname or "").lower() in hosts:
        return True
    return any(h.startswith("https://") and _under_prefix(u, h) for h in hosts)


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS

    def __init__(self, hosts: frozenset = ALLOWED_HOSTS):
        super().__init__()
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed_url(newurl, self.hosts):
            raise LibraryError(HOST_AR, "host", f"redirect to {newurl[:200]}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, timeout: int = TIMEOUT, hosts: frozenset = ALLOWED_HOSTS, accept: str = "*/*",
          headers: dict | None = None):
    if not allowed_url(url, hosts):
        raise LibraryError(HOST_AR, "host", url[:200])
    opener = urllib.request.build_opener(_Redirects(hosts))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept, **(headers or {})})
    try:
        resp = opener.open(req, timeout=timeout)
    except LibraryError:
        raise
    except urllib.error.HTTPError as e:
        if e.code == 416:
            raise LibraryError(NET_AR.format(why="HTTP 416"), "range", "416") from e
        raise LibraryError(NET_AR.format(why=f"HTTP {e.code}"), "http", str(e.code)) from e
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as e:
        raise LibraryError(NET_AR.format(why="لا اتصال بالموقع"), "network", str(e)[:300]) from e
    final = resp.geturl() or url
    if not allowed_url(final, hosts):
        resp.close()
        raise LibraryError(HOST_AR, "host", f"final {final[:200]}")
    return resp


def _stream(resp, cap: int, sink, start: int = 0, h=None) -> tuple[int, str]:
    """Read ``resp`` into ``sink``; ``start`` bytes are already there (a resumed download, hashed into ``h``)."""
    try:
        total = int(resp.headers.get("Content-Length") or 0)
    except ValueError:
        total = 0
    if total:
        total += start
    if total > cap:
        raise LibraryError(BIG_AR, "too_big", str(total))
    h = h or hashlib.sha256()
    got = start
    while True:
        try:
            b = resp.read(1 << 20)
        except (OSError, http.client.HTTPException, ValueError, AttributeError) as e:
            if jobs.cancelled():                 # the cancel shut the connection under the read
                raise LibraryError(jobs.CANCELLED_AR, "cancelled") from e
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
                accept: str = "*/*", headers: dict | None = None) -> bytes:
    buf = bytearray()
    with _open(url, timeout, hosts, accept, headers) as resp:
        _stream(resp, cap, buf.extend)
    return bytes(buf)


def fetch_data(name: str, cap: int, parse, fallback: bool = True, timeout: int = TIMEOUT):
    """``parse(bytes)`` of the site's game data file ``name``: the published copy (:data:`DATA_RAW`) first; when that
    fails (offline, HTTP error, too big, not parsable) and ``fallback``, the frozen copy on fastkiwi.app. Callers that
    already hold a copy pass ``fallback=False``: the frozen file must never replace newer data. Raises the last error."""
    if not _DATA_NAME.fullmatch(name):
        raise ValueError(name)
    tries = [(DATA_RAW + name, min(timeout, DATA_RAW_TIMEOUT))] + ([(DATA_SITE + name, timeout)] if fallback else [])
    err: Exception | None = None
    for url, t in tries:
        try:
            return parse(fetch_bytes(url, cap, hosts=DATA_HOSTS, timeout=t, accept="application/json"))
        except (LibraryError, ValueError, UnicodeDecodeError) as e:
            log.info("game data %s: %s", url, e)
            err = e
    raise err if err else LibraryError(NET_AR.format(why="لا اتصال بالموقع"), "network")


def _sidecar(part: Path) -> Path:
    return part.with_name(part.name + ".json")


RETRY_DELAYS = (2.0, 5.0, 10.0)            # a dropped connection: 3 more tries, resuming from the part
_sleep = time.sleep
RETRY_AR = "انقطع الاتصال، نعيد المحاولة…"


def fetch_file(url: str, dest: Path, cap: int, sha256: str) -> Path:
    """:func:`fetch_once` with automatic retries (backoff) after a dropped connection; each retry resumes."""
    for n, delay in enumerate((*RETRY_DELAYS, None)):
        try:
            p = fetch_once(url, dest, cap, sha256)
            jobs.note("")
            return p
        except LibraryError as e:
            if jobs.cancelled():
                jobs.note("")
                raise LibraryError(jobs.CANCELLED_AR, "cancelled") from e
            if e.code != "network" or delay is None:
                jobs.note("")
                raise
            log.warning("download of %s dropped (%s); retry %d in %.0f s", url, e.detail if hasattr(e, "detail") else e,
                        n + 1, delay)
            jobs.note(RETRY_AR)
            for _ in range(int(delay * 10)):          # a cancel during the wait still works
                jobs.progress(*_part_progress(dest, cap))
                _sleep(0.1)
    raise LibraryError("تعذّر التنزيل.", "network")


def _part_progress(dest: Path, cap: int) -> tuple[int, int]:
    j = jobs.current()
    got = j.got if j else 0
    return got, (j.total if j and j.total else cap)


def fetch_once(url: str, dest: Path, cap: int, sha256: str) -> Path:
    """Download ``url`` to ``dest`` + '.part'; renamed to ``dest`` only when the sha256 of the WHOLE file matches.
    A '.part' left by a cut connection is resumed with a Range request when its sidecar names the same url and
    sha256 (a 200 answer: the server ignored the range, start again). A finished file that does not match is
    deleted and downloaded once more from zero. A network failure keeps the '.part' for the next try; any other
    failure (sha256, size, host, cancel) deletes it."""
    dest = Path(dest)
    part = dest.with_name(dest.name + ".part")
    side = _sidecar(part)
    want = {"url": url, "sha256": sha256.lower(), "cap": cap}
    for attempt in (1, 2):
        start = 0
        try:
            if part.is_file() and json.loads(side.read_text(encoding="utf-8")) == want:
                start = part.stat().st_size
        except (OSError, ValueError):
            start = 0
        if not start or start > cap:
            part.unlink(missing_ok=True)
            start = 0
        side.write_text(json.dumps(want), encoding="utf-8")
        try:
            try:
                resp = _open(url, headers={"Range": f"bytes={start}-"} if start else None)
            except LibraryError as e:
                if e.code != "range":
                    raise
                part.unlink(missing_ok=True)                  # 416: the part is not a prefix of this file
                start = 0
                resp = _open(url)
            closer = lambda r=resp: _shut(r)     # noqa: E731 - «ألغِ التنزيل» while a read is stalled
            jobs.on_cancel(closer)
            if jobs.cancelled():
                closer()
            with resp:
                status = getattr(resp, "status", 200)
                h = hashlib.sha256()
                if start and status == 206 and _range_start(resp) == start:
                    with open(part, "rb") as f:
                        for b in iter(lambda: f.read(1 << 20), b""):
                            h.update(b)
                    mode = "ab"
                else:
                    start, mode = 0, "wb"                     # 200: the whole file again
                with open(part, mode) as f:
                    _, digest = _stream(resp, cap, f.write, start, h)
                    f.flush()
                    os.fsync(f.fileno())
            if digest != sha256.lower():
                part.unlink(missing_ok=True)
                if attempt == 1 and start:
                    log.warning("resumed download of %s did not verify: starting again from zero", url)
                    continue
                raise LibraryError("الملف المنزَّل لا يطابق البصمة (sha256) في الفهرس، فرفضناه ولم نغيّر شيئاً.",
                                   "sha256", digest)
            jobs.off_cancel(closer)
            os.replace(part, dest)
            side.unlink(missing_ok=True)
            return dest
        except LibraryError as e:
            if e.code not in ("network", "http", "cancelled"):   # a cancel keeps the part: the next try resumes
                part.unlink(missing_ok=True)
                side.unlink(missing_ok=True)
            raise
        except BaseException:
            part.unlink(missing_ok=True)
            side.unlink(missing_ok=True)
            raise
    raise LibraryError("تعذّر التنزيل.", "network")


def _shut(resp) -> None:
    """Shut the socket under an open response: a read blocked in another thread returns at once."""
    import socket
    sock = getattr(getattr(getattr(resp, "fp", None), "raw", None), "_sock", None)
    if sock is not None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


def _range_start(resp) -> int:
    m = re.match(r"bytes (\d+)-", str(resp.headers.get("Content-Range") or ""))
    return int(m.group(1)) if m else -1
