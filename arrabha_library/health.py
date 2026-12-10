"""The quiet self-check at every start (before the journals are recovered): the data folder can be written, the
small JSON files read, and leftovers of cut downloads and rebuilt zips go. It never touches a journal, a backup or a
game; a broken settings file is kept aside (settings.json.bad) rather than lost. Returns what it fixed, for the log."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from .common import home

log = logging.getLogger("arrabha_library")
PART_DAYS = 7                   # a cut download is resumed for a week, then dropped
BUILT_DAYS = 1                  # a zip rebuilt from a patch: only needed during that update
CACHES = ("catalog-cache.json", "requests-cache.json", "news.json")


def _old(p: Path, days: float, now: float) -> bool:
    try:
        return now - p.stat().st_mtime > days * 86400
    except OSError:
        return False


def _json_ok(p: Path) -> bool:
    try:
        return isinstance(json.loads(p.read_text(encoding="utf-8")), dict)
    except (OSError, ValueError, UnicodeDecodeError):
        return False


def check(now: float | None = None) -> list[str]:
    now = time.time() if now is None else now
    fixed: list[str] = []
    h = home()
    probe = h / ".write-probe"
    try:
        probe.write_bytes(b"ok")
        probe.unlink()
    except OSError as e:
        log.error("self-check: the data folder %s cannot be written: %s", h, e)
        return [f"data folder not writable: {e}"]
    s = h / "settings.json"
    if s.is_file() and not _json_ok(s):
        bad = s.with_name("settings.json.bad")
        try:
            bad.unlink(missing_ok=True)
            s.replace(bad)
            fixed.append("settings.json unreadable: kept as settings.json.bad, defaults used")
        except OSError:
            pass
    for name in CACHES:                          # caches: fetched again when needed
        p = h / name
        if p.is_file() and not _json_ok(p):
            p.unlink(missing_ok=True)
            fixed.append(f"{name} unreadable: removed")
    dl = h / "downloads"
    for p in list(dl.iterdir()) if dl.is_dir() else []:
        n = p.name
        if p.is_file() and (n.endswith((".part", ".part.json")) and _old(p, PART_DAYS, now)
                            or n.endswith((".built.zip", ".patch.zip", ".tmp")) and _old(p, BUILT_DAYS, now)):
            p.unlink(missing_ok=True)
            fixed.append(f"old download leftover removed: {n}")
    vr = h / "versions"
    for p in list(vr.glob("*/*.tmp")) if vr.is_dir() else []:
        if _old(p, BUILT_DAYS, now):
            p.unlink(missing_ok=True)
            fixed.append(f"unfinished kept version removed: {p.parent.name}/{p.name}")
    for x in fixed:
        log.info("self-check: %s", x)
    return fixed
