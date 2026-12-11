"""«بلّغ عن سطر خاطئ»: the player says WHERE a translation is wrong. Arrabha (the translator's tool) puts a small index in
every translation it publishes, ``arrabha-lines.json`` at the root of the zip: ``{"kind": "arrabha-lines", "format": 1,
"fields": ["id", "ar"], "lines": [[line id, Arabic], ...]}`` (a line id = 12 hex digits of a hash; an optional third
field, the English source, is read when a future index has it). The game never reads it; the install journal lists it
like every file of the zip, so it is removed with the translation.

Here: the player searches the lines of HIS installed translation (the index file, read locally, never sent anywhere),
picks one and one reason from a fixed list, and the app opens the site's page
``games/report-line/?id=<game>&v=<installed version>&l=<line id>&r=<reason>``, where he presses «أرسل البلاغ». Only the
ids and the reason code travel; the line's text never leaves this PC. A translation published before the index existed
has no file: the button is not shown. Reports are anonymous; the site damps floods."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from pathlib import Path
from urllib.parse import quote

from . import installer
from .common import LibraryError, fold, safe_dst, sha256_file

log = logging.getLogger("arrabha_library")
INDEX_NAME = "arrabha-lines.json"
REPORT_URL = "https://fastkiwi.app/ar/games/report-line/"
REASONS = ("wrong", "english", "clipped", "broken", "names", "spelling")
REASON_AR = {"wrong": "ترجمة خاطئة", "english": "كلمة بقيت بالإنجليزية", "clipped": "نص مقطوع أو خارج مكانه",
             "broken": "حروف مقلوبة أو متقطعة", "names": "اسم أو مصطلح غير موحّد", "spelling": "خطأ إملائي"}
LINE_ID_RE = re.compile(r"^[0-9a-f]{12}$")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.-]{0,15}$")        # the same rule as the site's page
REPORTABLE = ("installed", "disabled", "playing_english", "reverted", "game_updated")
MAX_FILE = 16 << 20                 # the index on disk (Arrabha writes at most 6 MB)
MAX_ENTRIES = 60000
MAX_TEXT = 600
MAX_RESULTS = 30
MIN_QUERY = 2
NO_INDEX_AR = "هذه النسخة من التعريب لا تحمل قائمة أسطرها، فلا يمكن البلاغ عن سطر منها. حدّث التعريب حين تصدر نسخة جديدة."
_CACHE: dict = {}
_LOCK = threading.Lock()


def _journal(gid: str) -> dict | None:
    j = installer.load_journal(gid)
    return j if isinstance(j, dict) else None


def index_file(gid: str, j: dict | None = None) -> Path | None:
    """The installed translation's own index: in the game folder (installed) or the stash (disabled), only when it is
    the very file the journal recorded (same sha256: what the signed catalog's zip carried)."""
    j = _journal(gid) if j is None else j
    if not j or j.get("state") not in ("installed", "disabled"):
        return None
    sha = (j.get("added") or {}).get(INDEX_NAME)
    if not isinstance(sha, str):
        return None
    try:
        places = [safe_dst(Path(j["game_dir"]), INDEX_NAME), installer.stash_root(gid) / INDEX_NAME]
    except (KeyError, OSError, LibraryError, TypeError):
        return None
    for p in places:
        try:
            if p.is_file() and p.stat().st_size <= MAX_FILE:
                return p
        except OSError:
            continue
    return None


def available(gid: str) -> bool:
    """The card's «بلّغ عن سطر خاطئ»: a stat, no parsing."""
    try:
        return index_file(gid) is not None
    except Exception:  # noqa: BLE001 - extra; never in the way of the card
        return False


def parse(raw: bytes) -> list[tuple[str, str, str]]:
    """The file's bytes -> [(line id, Arabic, English or '')], strictly (unknown kinds / formats -> [])."""
    try:
        d = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError):
        return []
    if not isinstance(d, dict) or d.get("kind") != "arrabha-lines" or d.get("format") != 1:
        return []
    lines = d.get("lines")
    out = []
    for e in (lines if isinstance(lines, list) else [])[:MAX_ENTRIES]:
        if not (isinstance(e, list) and 2 <= len(e) <= 3 and all(isinstance(x, str) for x in e)):
            continue
        if not LINE_ID_RE.match(e[0]) or not e[1].strip():
            continue
        out.append((e[0], e[1][:MAX_TEXT], (e[2] if len(e) == 3 else "")[:MAX_TEXT]))
    return out


def load(gid: str, j: dict | None = None) -> list[tuple]:
    """[(line id, Arabic, English, folded Arabic, folded English)], cached while the file is unchanged; [] when there is
    no index or it is not the journal's file."""
    j = _journal(gid) if j is None else j
    p = index_file(gid, j)
    if p is None:
        return []
    try:
        st = p.stat()
        key = (str(p), st.st_mtime_ns, st.st_size)
        with _LOCK:
            hit = _CACHE.get(gid)
            if hit and hit[0] == key:
                return hit[1]
        if sha256_file(p) != ((j or {}).get("added") or {}).get(INDEX_NAME):
            log.info("line index of %s is not the installed file; ignored", gid)
            return []
        rows = [(i, ar, en, fold(ar), fold(en)) for i, ar, en in parse(p.read_bytes())]
    except OSError as e:
        log.info("line index of %s unreadable: %s", gid, e)
        return []
    with _LOCK:
        if len(_CACHE) > 8:
            _CACHE.clear()
        _CACHE[gid] = (key, rows)
    return rows


def search(rows: list[tuple], q: str, limit: int = MAX_RESULTS) -> tuple[list[dict], bool]:
    """([{"l": line id, "ar": ..., "en": ...}], more?): every word of the query (folded as the app's search does: hamza /
    alef forms, diacritics, tatweel, case) in the Arabic or the English of the line; the whole query as written first,
    then shorter lines."""
    fq = fold(q)
    words = fq.split()
    if len(fq.replace(" ", "")) < MIN_QUERY:
        return [], False
    hits = []
    for i, ar, en, far, fen in rows:
        if all(w in far for w in words) or (fen and all(w in fen for w in words)):
            hits.append((0 if (fq in far or (fen and fq in fen)) else 1, len(ar), i, ar, en))
    hits.sort(key=lambda h: (h[0], h[1], h[2]))
    out = [{"l": i, "ar": ar, "b": _base(ar), **({"en": en} if en else {})} for _r, _n, i, ar, en in hits[:limit]]
    return out, len(hits) > limit


def _base(ar: str) -> str:
    """suggest.base_of (kept here too: suggest imports this module)."""
    return hashlib.sha256(ar.encode("utf-8")).hexdigest()[:8]


def lines(gid: str, q: str) -> dict:
    """/api/lines: the search box of «بلّغ عن سطر خاطئ» (local only)."""
    j = _journal(gid)
    if not j or j.get("state") not in ("installed", "disabled"):
        raise LibraryError("ثبّت التعريب أولاً، ثم بلّغ عن السطر.", "not_installed")
    rows = load(gid, j)
    if not rows:
        raise LibraryError(NO_INDEX_AR, "no_index")
    found, more = search(rows, str(q or "")[:200])
    return {"ok": True, "lines": found, "more": more, "count": len(rows)}


def report_url(gid: str, version: str, line: str, reason: str) -> str:
    """The site's page for this game, installed version, line and reason; only ids and codes, each checked."""
    if not _ID.match(gid or "") or not VERSION_RE.match(version or "") or not LINE_ID_RE.match(line or "") \
            or reason not in REASONS:
        raise LibraryError("لا يمكن إرسال هذا البلاغ.", "no_report")
    return f"{REPORT_URL}?id={quote(gid, safe='')}&v={quote(version, safe='')}&l={line}&r={reason}"


def report(gid: str, line: str, reason: str) -> str:
    """The address for /api/report_line: the line must be in THIS install's index, the version is the journal's."""
    j = _journal(gid)
    if not j or j.get("state") not in ("installed", "disabled"):
        raise LibraryError("ثبّت التعريب أولاً، ثم بلّغ عن السطر.", "not_installed")
    line, reason = str(line or ""), str(reason or "")
    if reason not in REASONS:
        raise LibraryError("اختر سبب المشكلة من القائمة.", "no_reason")
    rows = load(gid, j)
    if not rows:
        raise LibraryError(NO_INDEX_AR, "no_index")
    if not LINE_ID_RE.match(line) or not any(r[0] == line for r in rows):
        raise LibraryError("لم نجد هذا السطر في تعريبك المثبّت. ابحث عنه من جديد.", "no_line")
    return report_url(gid, str(j.get("version") or ""), line, reason)
