"""«حدّث تعريباتي وحدك» (opt-in, settings ``auto_update``, default off): an available update of an INSTALLED
translation is installed without a press, at the daily start-with-Windows check (news.run_background) and while the app
is open and idle (server.auto_update_tick, as a job like any other, so closing the window waits for it).

Only when a manual «حدّث» would go through without a question: the translation is installed and working (not
disabled, not undone by Steam, the game not updated since), the new version was tested on the game's build (or the
build cannot be known, as for «حدّث كل التعريبات»), it is not an unsigned entry while publisher keys are in use, the
game and Steam leave the folder alone (steam.refuse_if_running, the same rule as the manual update), and there is room
on the disk. The update itself is installer.update: verified download (sha256, allowed hosts), journal, the previous
version kept for «ارجع للنسخة السابقة», the old version put back on failure.

One attempt per version: ``auto_tried`` {id: "version|sha256"} is saved BEFORE the attempt, so a failure (or a crash in
the middle) is never retried for the same version; a newer version (or a republished zip) gets one attempt of its own.
Only a reason that is about the moment (the game or Steam running, no space, another job) puts it back for later; a
cancel by the player waits for the next start of the app or the next day (``PAUSED``, in memory).
``auto_failed`` {id: {version, message_ar, date}} is shown on the page until the translation is up to date again. It is
written together with ``auto_tried`` («انقطع», for a crash in the middle: the next start puts the old version back and
the player is told) and replaced by the real outcome when the attempt ends.

Translations whose files someone else changed since the install (the quick check's ``check_ar``) are left alone: a
manual «حدّث» shows that warning first, so the automatic one never writes over those files; the page shows them as
needing a look."""
from __future__ import annotations

import logging
import time
from pathlib import Path

from . import installer, settings, steam
from .common import LibraryError, home

log = logging.getLogger("arrabha_library")

# LibraryError codes that say "not now" rather than "this version failed": the attempt is given back
LATER = frozenset({"game_running", "steam_running", "steam_busy", "tasklist", "build_mismatch", "busy", "no_space",
                   "journal_corrupt", "no_game", "cancelled"})
SPACE_AR = "المساحة غير كافية على القرص."
INTERRUPTED_AR = ("انقطع التحديث التلقائي قبل أن يكتمل (ربما أُطفئ الحاسوب أو أُغلق البرنامج)، فأرجعنا النسخة السابقة عند "
                  "التشغيل التالي. حدّثه بنفسك متى شئت.")
NOT_DONE_AR = "لم يكتمل التحديث، والنسخة المثبّتة باقية."
PAUSED: dict[str, tuple[str, str]] = {}      # id -> (version key, day): cancelled by the player, not again before then
ACTIVE: set[str] = set()                     # being updated now: its «انقطع» stands only for a crash, never shown meanwhile


def enabled() -> bool:
    return settings.load()["auto_update"] is True


def _key(g: dict) -> str:
    return f"{g.get('version', '')}|{g.get('sha256', '')}"


def _space_ok(g: dict, game_dir: Path) -> bool:
    need = int(g.get("size") or 0) * 3 + (200 << 20)       # the zip, its unpacked copy and the backups (as «الفحص»)
    try:
        return min(installer._space(game_dir), installer._space(home())) >= need
    except OSError:
        return False


def due(games: list[dict]) -> list[dict]:
    """The entries an automatic update would try now (read only; preconditions about the moment not checked yet)."""
    s = settings.load()
    tried = s["auto_tried"] if isinstance(s["auto_tried"], dict) else {}
    out = []
    for g in games:
        if g.get("install") != "copy" or g.get("signed") is False or g.get("offline"):
            continue
        if installer.load_journal(g["id"]) is None or tried.get(g["id"]) == _key(g):
            continue
        if PAUSED.get(g["id"]) == (_key(g), time.strftime("%Y-%m-%d")):
            continue
        try:
            st = installer.status(g)
        except (OSError, LibraryError):
            continue
        if st.get("state") == "installed" and st.get("update_available") and not st.get("update_build_differs") \
                and not st.get("check_ar"):                 # our files changed by someone else: the player looks first
            out.append(g)
    return out


def run(games: list[dict]) -> dict:
    """Try each due update once. {updated: [item], failed: [item], later: [id]}; an item is a news item
    {id, name_ar, kind: auto_updated|auto_update_failed, version[, message_ar]}. Never raises."""
    res: dict[str, list] = {"updated": [], "failed": [], "later": []}
    if not enabled():
        return res
    for g in due(games):
        gid = g["id"]
        j = installer.load_journal(gid) or {}
        game_dir = Path(str(j.get("game_dir") or ""))
        item = {"id": gid, "name_ar": g["name_ar"], "version": g.get("version", "")}
        try:
            if not game_dir.is_dir():
                raise LibraryError("لم نجد مجلد اللعبة.", "no_game")
            steam.refuse_if_running(game_dir, j.get("source", "steam") == "steam")
            if not _space_ok(g, game_dir):
                raise LibraryError(SPACE_AR, "no_space")
        except LibraryError as e:
            log.info("auto-update of %s not now: %s", gid, e.code)
            res["later"].append(gid)
            continue
        ACTIVE.add(gid)
        _begin(gid, _key(g), item)                    # before the attempt: never a second try; a crash is told
        try:
            r = installer.update(g)
        except LibraryError as e:
            if e.code in LATER:
                _remember(gid, None)
                _failed(gid, None, "")
                if e.code == "cancelled":                 # the player said no: not again within the hour
                    PAUSED[gid] = (_key(g), time.strftime("%Y-%m-%d"))
                res["later"].append(gid)
                continue
            _failed(gid, item, e.ar)
            res["failed"].append(dict(item, kind="auto_update_failed", message_ar=e.ar))
            continue
        except Exception:  # noqa: BLE001 - one game never stops the others; the user is told
            log.exception("auto-update of %s failed", gid)
            ar = "حدث خطأ غير متوقع ولم يكتمل التحديث."
            _failed(gid, item, ar)
            res["failed"].append(dict(item, kind="auto_update_failed", message_ar=ar))
            continue
        finally:
            ACTIVE.discard(gid)
        if r.get("ok") is not True:                   # never «حدّثنا تلقائياً» for an update that did not happen
            ar = str(r.get("message_ar") or NOT_DONE_AR)
            _failed(gid, item, ar)
            res["failed"].append(dict(item, kind="auto_update_failed", message_ar=ar))
            continue
        _failed(gid, None, "")
        log.info("auto-update of %s to %s: %s", gid, g.get("version", ""), r.get("ok"))
        res["updated"].append(dict(item, kind="auto_updated"))
    return res


def _remember(gid: str, key: str | None) -> None:
    with settings._LOCK:
        t = settings.load()["auto_tried"]
        tried = dict(t) if isinstance(t, dict) else {}
        if key is None:
            tried.pop(gid, None)
        else:
            tried[gid] = key
        settings.update(auto_tried=tried)


def _begin(gid: str, key: str, item: dict) -> None:
    """One write: this version is tried (never again), and «انقطع» stands until the attempt ends (a crash in the
    middle leaves it: the next start puts the old version back, and the page says what happened)."""
    with settings._LOCK:
        s = settings.load()
        tried = dict(s["auto_tried"]) if isinstance(s["auto_tried"], dict) else {}
        failed = dict(s["auto_failed"]) if isinstance(s["auto_failed"], dict) else {}
        tried[gid] = key
        failed[gid] = {"version": item["version"], "message_ar": INTERRUPTED_AR, "date": time.strftime("%Y-%m-%d")}
        settings.update(auto_tried=tried, auto_failed=failed)


def _failed(gid: str, item: dict | None, ar: str) -> None:
    with settings._LOCK:
        f = settings.load()["auto_failed"]
        failed = dict(f) if isinstance(f, dict) else {}
        if item is None:
            failed.pop(gid, None)
        else:
            failed[gid] = {"version": item["version"], "message_ar": ar[:300], "date": time.strftime("%Y-%m-%d")}
        settings.update(auto_failed=failed)


def failures(games: list[dict]) -> dict:
    """{id: {version, message_ar, date}} still worth showing: the failed version is still the catalog's and still not
    installed (an update by hand, or a newer version, ends it)."""
    f = settings.load()["auto_failed"]
    if not isinstance(f, dict) or not f:
        return {}
    by_id = {g["id"]: g for g in games}
    out = {}
    for gid, x in f.items():
        if gid in ACTIVE:
            continue
        g = by_id.get(gid)
        j = installer.load_journal(gid)
        if g and j and isinstance(x, dict) and x.get("version") == g.get("version") and j.get("version") != g.get("version"):
            out[gid] = x
    return out


def summary_ar(res: dict) -> str:
    """One line for the notification ('' when nothing happened)."""
    parts = []
    up = [x["name_ar"] for x in res.get("updated", [])]
    bad = [x["name_ar"] for x in res.get("failed", [])]
    if up:
        parts.append("حدّثنا تلقائياً تعريب " + "، ".join(up[:3]) + (" وغيرها" if len(up) > 3 else ""))
    if bad:
        parts.append("تعذّر التحديث التلقائي لتعريب " + "، ".join(bad[:3]) + (" وغيرها" if len(bad) > 3 else ""))
    return " و".join(parts)
