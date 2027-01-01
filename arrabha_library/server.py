"""The local page server: 127.0.0.1 only, Host / Origin / Sec-Fetch-Site checked on every request, JSON API."""
from __future__ import annotations

import hmac
import json
import logging
import mimetypes
import os
import re
import secrets
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import (
    VERSION,
    autoupdate,
    catalog,
    changes,
    common,
    counts,
    covers,
    diagnostics,
    exeicon,
    health,
    installer,
    jobs,
    linereports,
    mygames,
    news,
    popular,
    ratings,
    readygames,
    selfupdate,
    settings,
    storage,
    suggest,
    transfer,
)
from .common import LibraryError, downloads_dir

log = logging.getLogger("arrabha_library")
WEB = Path(__file__).resolve().parent / "web"
STATIC = {"core.js", "screens.js", "cards.js", "suggest.js", "app.js", "style.css", "app.ico", "fonts/lalezar-400.woff2", "fonts/mada-var.woff2",
          "fonts/OFL-Lalezar.txt", "fonts/OFL-Mada.txt"}
CSP = ("default-src 'self'; img-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")


class State:
    """The catalog in memory, the cached card states and the download counts."""

    def __init__(self):
        self.lock = threading.Lock()
        self.refresh_lock = threading.Lock()
        self.cat: dict | None = None
        self.status: dict[str, dict] = {}
        self.counts: dict[str, int] = {}
        self.ratings: dict[str, dict] = {}            # «★ 4.3 (12)»: the site's ratings.json, cached; empty = hidden
        self.recovered: list[dict] = []
        self.whats_new: list[dict] | None = None      # computed once per run, against the last open
        self.baseline: dict | None = None             # the versions seen at the last visit (before this run)
        self.app_news: list[dict] | None = None       # «ما الجديد في المكتبة» after the app was updated: once per run

    def catalog(self, refresh: bool = False) -> dict:
        """The catalog in memory. The network is read only on the first call without a saved copy, or on an
        explicit refresh, and never while holding ``lock``: a slow connection must not freeze the other requests
        (images, job progress, an install click) behind it. A stale first paint stays until the page refreshes."""
        with self.lock:
            if self.cat is not None and not refresh:
                return self.cat
            if self.cat is None and not refresh:
                quick = catalog.load_cached()
                if quick is not None:
                    self.cat = quick             # first paint from the cache; the page then asks to refresh
                    return quick
        with self.refresh_lock:                  # one network load at a time; the others wait for its result
            with self.lock:
                if self.cat is not None and not self.cat.get("stale") and not refresh:
                    return self.cat
            cat = catalog.load()
            with self.lock:
                self.cat = cat
                self.status.clear()
            threading.Thread(target=self._counts, args=(list(cat["games"]),), daemon=True).start()
            if WARM_RATINGS:
                if not self.ratings:
                    self.ratings = ratings.cached()      # the disk copy now (no network), so the first paint has stars
                threading.Thread(target=self._ratings, daemon=True).start()
            if WARM_COVERS:
                threading.Thread(target=covers.warm, args=(list(cat["games"]),), daemon=True).start()
            return cat

    def _counts(self, games):
        for g in games:
            if g.get("zip_url") and not g.get("zip_local"):
                n = counts.count(g["zip_url"])
                if n is not None:
                    self.counts[g["id"]] = n

    def _ratings(self):
        self.ratings = ratings.load()               # the network at most hourly; the last good copy when offline

    def games(self) -> list[dict]:
        """The catalog's games, plus installed translations the catalog does not list (offline, or removed from
        the catalog): built from their journals so disable / enable / remove / play still work."""
        cat = self.catalog()["games"]
        good, _bad = installer.scan_journals()
        # an installed translation whose entry is now a page entry (e.g. its "oneclick" was dropped or is invalid):
        # still its journal's card, so «أزل التعريب» keeps working (with the entry's name and page)
        cat = [_from_journal(good[g["id"]], g) if g.get("install") == "page" and g["id"] in good else g for g in cat]
        ids = {g["id"] for g in cat}
        extra = []
        for gid, j in sorted(good.items()):
            if gid not in ids:
                extra.append(_from_journal(j))
        return cat + extra

    def game(self, gid) -> dict:
        for g in self.games():
            if g["id"] == gid:
                return g
        raise LibraryError("لم نجد هذه اللعبة في الفهرس. حدّث الصفحة.", "unknown_game")

    def card_status(self, g: dict) -> dict:
        s = self.status.get(g["id"])
        if s is None:
            try:
                s = installer.status(g)
            except (OSError, LibraryError) as e:
                log.warning("status of %s failed: %s", g["id"], e)
                s = {"state": "no_game"}
            self.status[g["id"]] = s
        return s

    def invalidate(self):
        self.status.clear()


STATE = State()
WARM_COVERS = True                       # tests turn the background picture fetch off
WARM_RATINGS = True                      # tests turn the background ratings fetch off
INTERNAL_AR = "حدث خطأ غير متوقع. أغلق البرنامج وافتحه من جديد ثم حاول مرة أخرى."
QUIT = threading.Event()                 # set when the app should close (the window closed, or «أغلق البرنامج»)
DOWNLOADED: dict[str, str] = {}          # gid -> the path of its last saved zip («افتح المجلد» on the card)
TOKEN = secrets.token_urlsafe(24)        # per run; the window gets it in the URL fragment, every /api/* call sends it
TOKEN_HEADER = "X-Arrabha-Token"


class Life:
    """The page's heartbeat: it pings every 10 s and says bye when it is closed."""

    def __init__(self):
        self.lock = threading.Lock()
        self.pinged = False
        self.last = 0.0
        self.bye = 0.0

    def seen(self, now: float | None = None):
        with self.lock:
            self.pinged, self.last = True, time.monotonic() if now is None else now

    def gone(self, now: float | None = None):
        with self.lock:
            self.bye = time.monotonic() if now is None else now

    def should_quit(self, window_alive: bool, now: float | None = None, silence_s: float = 30.0,
                    bye_grace_s: float = 5.0) -> bool:
        """Never before the first ping. Bye then no ping within the grace (a reload pings again): quit. Silence
        over ``silence_s`` while no window process of ours is alive: quit."""
        now = time.monotonic() if now is None else now
        with self.lock:
            if not self.pinged:
                return False
            if self.bye > self.last and now - self.bye > bye_grace_s:
                return True
            return not window_alive and now - self.last > silence_s


LIFE = Life()


def open_external(target: str) -> None:
    """A link or steam:// URI through Windows' own handler (the default browser / the Steam client). Patched in
    tests. Never an executable path."""
    os.startfile(target)  # noqa: S606 - only https://, steam://rungameid/<digits>, windowsdefender://threat/ and
    # the folder of the diagnostics file just saved, the download folder, a game folder, the app's data folder, the
    # folder of a checked app update and steam://store/<digits> reach here


def pick_folder(title: str) -> str:
    """The folder dialog, '' when cancelled. The modern Windows dialog owned by the app window (picker.py); when it
    cannot be shown at all, the older one through PowerShell. The callers check the folder as before."""
    from . import picker, window
    owner = window.hwnd()
    if not owner:              # no app window to own it (default browser, demo): the older dialog is always on top
        return _pick_folder_ps(title)
    try:
        return picker.pick_folder(title, owner)
    except picker.PickerBusy:
        raise LibraryError("نافذة اختيار المجلد مفتوحة الآن. اختر المجلد منها أو أغلقها أولاً.", "picker_open")
    except Exception as e:  # noqa: BLE001 - any failure of the new dialog: the old one still works
        log.info("folder dialog unavailable (%s): the older dialog instead", e)
    return _pick_folder_ps(title)


def _pick_folder_ps(title: str) -> str:
    """The older folder dialog (PowerShell FolderBrowserDialog, on top). '' when cancelled."""
    ps = ("Add-Type -AssemblyName System.Windows.Forms;"
          "$f=New-Object System.Windows.Forms.Form -Property @{TopMost=$true};"
          "$d=New-Object System.Windows.Forms.FolderBrowserDialog;"
          f"$d.Description='{title}';$d.ShowNewFolderButton=$false;"
          "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
          "if($d.ShowDialog($f) -eq 'OK'){$d.SelectedPath}")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps], capture_output=True,
                           timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.stdout.decode("utf-8", "replace").strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _from_journal(j: dict, page: dict | None = None) -> dict:
    """A card for an installed translation from its journal (``page``: its catalog page entry, for name and page)."""
    steam_game = j.get("source", "steam") == "steam" and str(j.get("appid", "")).isdigit()
    inst = j.get("install") if j.get("install") in catalog.ONECLICK_KINDS else "copy"
    out = {"id": j["id"], "name_ar": j.get("name_ar") or j["id"], "name_en": j.get("name_en") or "",
            "store": "steam" if steam_game else "other", "appid": str(j.get("appid", "") or ""),
            "install": inst, "version": j.get("version", ""), "page": catalog.REQUEST_URL.rsplit("/games/", 1)[0] + "/",
            "note_ar": "", "detect": [], "shots": [], "sha256": j.get("zip_sha256", ""), "size": 0,
            "removal": {"delete": [], "dirs": [], "restore": []}, "build_id": j.get("catalog_build_id", ""),
            "tested_builds": [], "offline": True}
    if page:
        out.update({k: page[k] for k in ("name_ar", "name_en", "page", "note_ar", "shots", "cover") if page.get(k)})
    return out


RATEABLE = ("installed", "disabled", "playing_english", "reverted", "game_updated")


def _card(g: dict, rated: dict | None = None, sg: dict | None = None) -> dict:
    s = STATE.card_status(g)
    out = {k: g.get(k) for k in ("id", "name_ar", "name_en", "version", "size", "page", "note_ar", "install",
                                 "store", "quality_ar", "toggle_hint", "build_id", "known_issues_ar", "tested_builds",
                                 "removal", "scope", "added", "translator", "date", "lines", "reviewed_pct",
                                 "zip_url", "sha256", "offline", "changes_ar", "appid", "enable_ar", "signed")}
    if g.get("install") in catalog.ONECLICK_KINDS:     # the page shows the simple set of actions for these
        out["oneclick"] = g["install"]
    out["shots"] = [{"caption_ar": x.get("caption_ar", "")} for x in g.get("shots") or []]   # images: /api/shot
    if s.get("state") in ("installed", "disabled", "game_updated", "reverted", "playing_english"):
        j = installer.load_journal(g["id"]) or {}
        out["changed_at"] = str(j.get("time", ""))[:16].replace("T", " ")   # the last install / update / toggle
    out["has_cover"] = bool(covers.candidates(g)) or s.get("state") not in ("no_game", "page")   # else its exe icon
    out["status"] = s
    out["mine"] = s.get("state") not in ("no_game", "page")
    out["is_new"] = any(x["id"] == g["id"] and x["kind"] == "new" for x in STATE.whats_new or [])   # «جديد»
    if g["id"] in STATE.counts:
        out["downloads"] = STATE.counts[g["id"]]
    r = STATE.ratings.get(g["id"])
    if r:
        out["rating"] = r
    iv = str(s.get("installed_version") or "")
    if s.get("state") in RATEABLE and ratings.VERSION_RE.match(iv):   # «قيّم هذا التعريب» / «غيّر تقييمك»
        out["can_rate"] = True
        out["rated"] = (rated if rated is not None else ratings.rated()).get(g["id"]) == iv
        if linereports.available(g["id"]):             # «بلّغ عن سطر خاطئ»: only when this install has its line index
            out["can_report_line"] = True
            if STATE.cat and STATE.cat.get("suggest"):  # «اقترح تصحيحاً»: and the catalog says the site takes them
                out["can_suggest"] = True
        else:                                           # an older translation: the suggestion as free text
            out["can_suggest_free"] = True
    n = (suggest.counts() if sg is None else sg).get(g["id"], 0)
    if n:
        out["suggestions_n"] = n                        # «اقتراحاتي» for this game (this PC only)
    return out


def api_state(q: str = "", refresh: bool = False) -> dict:
    if refresh:
        STATE.invalidate()
    cat = STATE.catalog(refresh)
    if STATE.whats_new is None and cat["games"] and not cat.get("stale"):
        STATE.baseline = settings.load()["seen_versions"]     # None on the very first open: nothing is «جديد»
        STATE.whats_new = news.open_app(cat["games"])
    elif refresh and STATE.whats_new is not None and cat["games"] and cat.get("origin") in ("url", "file"):
        STATE.whats_new = news.open_app(cat["games"], STATE.baseline)   # a refresh while open: same last visit
    if STATE.app_news is None:
        STATE.app_news = app_news()
    games = [g for g in STATE.games() if catalog.matches(g, q)]
    rated = ratings.rated()
    sg = suggest.counts()                               # «اقتراحاتي»: one read, not one per game
    bad = installer.corrupt_journals()
    j = jobs.busy()
    return {"version": VERSION, "query": q,
            "catalog": {k: cat.get(k) for k in ("origin", "updated", "warning_ar", "error_ar", "library", "stale")},
            "skipped": len(cat.get("skipped", [])),
            "upcoming_n": len(cat.get("upcoming") or []),     # «قريباً»: the list itself is /api/upcoming
            "blocked_ar": installer.CORRUPT_AR.format(files="، ".join(bad)) if bad else "",
            "recovered": STATE.recovered,
            "request_url": catalog.REQUEST_URL,
            "settings": settings.public(),
            "whats_new": STATE.whats_new or [],
            "news": news.pending(),
            "app_news": STATE.app_news,
            "job": j.view() if j else None,
            "auto_failed": [dict(x, id=gid, name_ar=next((g["name_ar"] for g in cat["games"] if g["id"] == gid), gid))
                            for gid, x in sorted(autoupdate.failures(cat["games"]).items())],
            "games": [_card(g, rated, sg) for g in games]}


def app_news() -> list[dict]:
    """What changed in the app since the version that last ran here. An app from before this was remembered (the
    guide was already seen, no version saved) gets this version's list; a first install gets nothing."""
    s = settings.load()
    last = s["last_version"]
    if last == VERSION:
        return []
    out = changes.since(last, VERSION) if last else (changes.current(VERSION) if s["guide_done"] else [])
    try:
        settings.update(last_version=VERSION)
    except OSError:
        pass
    return out


MAX_PATH_CHARS = common.MAX_PATH_CHARS   # names kept here: precheck reads (and tests patch) server.<name>
long_paths_enabled = common.long_paths_enabled


def _not_writable(game_dir: Path, rels: list[str]) -> str:
    """'' when a file can be created (then deleted) in the game folder and in each existing folder the translation
    writes into (at most 20); else the first folder that refused, relative to the game folder."""
    dirs = [game_dir]
    for r in rels:
        parent = game_dir.joinpath(*r.split("/")[:-1])
        if parent not in dirs and parent.is_dir():
            dirs.append(parent)
    for d in dirs[:20]:
        probe = d / f".arrabha-write-test-{secrets.token_hex(4)}"
        try:
            probe.write_bytes(b"")
            probe.unlink()
        except OSError:
            try:
                probe.unlink(missing_ok=True)
            except OSError:
                pass
            return "." if d == game_dir else d.relative_to(game_dir).as_posix()
    return ""


def precheck(g: dict) -> dict:
    """«الفحص قبل التثبيت»: read only. Each check {key, ok: True|False|None (a warning), text_ar, fix_ar}; ``ready``
    when nothing blocks (a version warning still needs the card's confirm box)."""
    from . import steam
    checks = []

    def add(key, ok, text, fix=""):
        checks.append({"key": key, "ok": ok, "text_ar": text, "fix_ar": fix})
    loc = installer.locate(g)
    if not loc:
        add("game", False, "لم نجد اللعبة على هذا الحاسوب.", "ثبّت اللعبة من Steam أو اضغط «حدّد مجلد اللعبة».")
        return {"ok": True, "ready": False, "checks": checks}
    add("game", True, "وجدنا اللعبة على هذا الحاسوب.")
    kind = installer.kind(g)
    tested = g.get("tested_builds") or ([g["build_id"]] if g.get("build_id") else [])
    m = installer.build_match(g, loc)
    if kind == "build":                       # one exact game file, by its sha256: no "install anyway"
        oc = g["oneclick"]
        pck = Path(loc["dir"]) / oc["target"]
        try:
            cur = installer.sha256_file(pck) if pck.is_file() and pck.stat().st_size in (oc["from_size"], oc["to_size"]) else ""
        except OSError:
            cur = ""
        if cur == oc["from_sha256"]:
            add("build", True, f"ملف اللعبة مطابق للنسخة التي صُنع لها التعريب (Steam build {g.get('build_id', '')}).")
        elif cur == oc["to_sha256"]:
            add("build", False, installer.BUILT_THERE_AR)
        else:
            add("build", False, installer.WRONG_BUILD_AR.format(build=g.get("build_id", "")))
    elif m is True:
        add("build", True, f"متوافق مع إصدار لعبتك ({loc['buildid']}).")
    elif m is False:
        add("build", None, f"لم يُختبر على إصدار لعبتك ({loc['buildid']}). اختُبر على: {'، '.join(tested)}.",
            "غالباً يعمل. إن أردت المتابعة فاختر خانة الموافقة على البطاقة.")
    else:
        add("build", None, "إصدار اللعبة غير معروف، فلا نستطيع مقارنته بالإصدار الذي اختُبر عليه التعريب.")
    out = steam.tasklist()
    if out is None:
        add("running", False, steam.TASKLIST_AR, "أعد تشغيل الحاسوب ثم حاول مرة أخرى.")
    else:
        names = sorted(e for e in steam.exe_names(Path(loc["dir"])) if f'"{e}"' in out)
        if names:
            add("running", False, "اللعبة تعمل الآن (" + "، ".join(names) + ").", "أغلق اللعبة ثم اضغط «أعد الفحص».")
        elif loc["source"] == "steam" and '"steam.exe"' in out:
            ss = steam.steam_state(Path(loc["dir"]))            # Steam open is fine while it leaves this game alone
            if ss == "idle":
                add("running", True, "اللعبة مغلقة، وSteam لا يحدّثها الآن (يمكن أن يبقى مفتوحاً).")
            elif ss == "busy":
                add("running", False, "برنامج Steam يحدّث هذه اللعبة أو ينزّلها الآن.",
                    "انتظر حتى ينتهي التحديث (تراه في صفحة التنزيلات في Steam)، ثم اضغط «أعد الفحص».")
            else:
                add("running", False, "برنامج Steam يعمل الآن، ولم نستطع التأكد من أنه لا يحدّث اللعبة.",
                    "أغلقه تماماً: زر أيمن على أيقونته بجانب الساعة ← Exit، ثم اضغط «أعد الفحص».")
        else:
            add("running", True, "اللعبة مغلقة.")
    need = int(g.get("size") or 0) * 3 + (200 << 20)          # the zip, its unpacked copy and the backups, roughly
    game_dir = Path(loc["dir"])
    rels = list((g.get("removal") or {}).get("delete") or []) + list((g.get("removal") or {}).get("restore") or [])
    if kind == "build":                                       # the built file, its staging copy and the backup
        need = g["oneclick"]["to_size"] * 2 + g["oneclick"]["from_size"] + (200 << 20)
    elif kind == "mod":                                       # the game's own mods folder, not the game folder
        root, mods_name = installer.mod_root(g)
        st = installer.status(g)
        if st["state"] in ("first_run", "elsewhere"):
            add("mods", False, st["message_ar"])
            return {"ok": True, "ready": False, "checks": checks}
        add("modsdir", True, "وجدنا مجلد إعدادات اللعبة، فيه نضع الإضافة.")
        game_dir = root
        rels = [mods_name + "/" + r for r in rels]
    try:
        free = min(installer._space(game_dir), installer._space(installer.home()))
        if free < need:
            add("space", False, f"المساحة غير كافية: متاح {free >> 20} ميغابايت ونحتاج نحو {need >> 20}.",
                "احذف ملفات لا تحتاجها من القرص ثم اضغط «أعد الفحص».")
        else:
            add("space", True, f"مساحة القرص كافية ({free >> 30} غيغابايت متاحة).")
    except OSError:
        add("space", None, "تعذّر قياس مساحة القرص.")
    where = "مجلد الإضافات" if kind == "mod" else "مجلد اللعبة"
    denied = _not_writable(game_dir, rels)
    if denied:
        add("write", False, f"لا نملك صلاحية الكتابة في {where} (" + denied + ").",
            "قد يكون المجلد محمياً أو على قرص للقراءة فقط. انقل اللعبة من Steam إلى مكتبة أخرى "
            "(خصائص ← الملفات المثبّتة ← انقل مجلد التثبيت) ثم اضغط «أعد الفحص».")
    else:
        add("write", True, f"يمكننا الكتابة في {where}.")
    longest = max((len(str(game_dir.joinpath(*r.split("/")))) for r in rels), default=0)
    if longest > MAX_PATH_CHARS and not long_paths_enabled():
        add("paths", False, f"مسار بعض ملفات التعريب طويل جداً على ويندوز ({longest} حرفاً، والحد {MAX_PATH_CHARS}).",
            "انقل اللعبة إلى مكتبة Steam بمسار أقصر (مثل D:\\SteamLibrary) ثم اضغط «أعد الفحص».")
    mods = installer.other_mods(g, loc)
    if kind in ("mod", "build"):
        pass                                                  # their own states and checks above say it
    elif mods:
        add("mods", False, "في مجلد اللعبة تعديلات أخرى: " + "، ".join(mods) + ".",
            "أزلها، أو اطلب من Steam «التحقق من سلامة ملفات اللعبة»، ثم اضغط «أعد الفحص».")
    elif installer.hand_installed(g, loc):
        add("mods", False, "يبدو أن هذا التعريب مثبّت يدوياً من قبل.", "استعمل «تبنَّ التعريب» على البطاقة.")
    else:
        add("mods", True, "لا تعديلات أخرى في مجلد اللعبة.")
    return {"ok": True, "ready": all(c["ok"] is not False for c in checks), "checks": checks}


def update_all(games: list[dict]) -> dict:
    """«حدّث كل التعريبات»: every installed translation with an update whose new version was tested on the game's
    build (an untested one is skipped: update it from its card after the confirm), one after the other; stops at
    the first failure. The previous version stays kept for «ارجع للنسخة السابقة». {ok, results, skipped}."""
    results, skipped = [], []
    for g in games:
        if g.get("install") != "copy":
            continue
        st = installer.status(g)
        if st.get("state") != "installed" or not st.get("update_available"):
            continue
        if st.get("update_build_differs"):
            skipped.append({"id": g["id"], "message_ar": f"{g['name_ar']}: التحديث لم يُختبر على إصدار لعبتك، حدّثه من تفاصيله بعد التأكيد."})
            continue
        try:
            r = installer.update(g)
            if r.get("ok") is not True:                  # an update that did not happen is never reported as done
                results.append({"id": g["id"], "ok": False, "message_ar": f"{g['name_ar']}: {r.get('message_ar') or 'لم يكتمل التحديث.'}"})
                return {"ok": False, "stopped": True, "results": results, "skipped": skipped}
            results.append({"id": g["id"], "ok": True, "message_ar": f"{g['name_ar']}: {r.get('message_ar', 'تمّ.')}"})
        except LibraryError as e:
            results.append({"id": g["id"], "ok": False, "message_ar": f"{g['name_ar']}: {e.ar}"})
            return {"ok": False, "stopped": True, "results": results, "skipped": skipped}
    return {"ok": True, "stopped": False, "results": results, "skipped": skipped}


def cover_for(key: str) -> tuple[bytes, str] | None:
    """/api/cover/<key>: a catalog entry's picture (covers.py), else the icon of its exe when the game is on this PC;
    for a game outside the catalog («حالة العربية»: ``steam-<appid>``, ``epic-…``, ``gog-…``) only its exe icon, read
    on this PC (no request to Steam about a game the catalog does not list: those go through langs.py's limits)."""
    g: dict | None
    try:
        g = STATE.game(key)
    except LibraryError:
        g = None
    if g is not None:
        got = covers.get(g)
        if got:
            return got
        loc = installer.locate(g)
        return exeicon.cover(key, Path(loc["dir"]), g.get("detect") or ()) if loc else None
    x = mygames.find(key)
    if x is None:
        raise LibraryError("لم نجد هذه اللعبة في الفهرس. حدّث الصفحة.", "unknown_game")
    return exeicon.cover(key, Path(x["dir"]))


def upcoming_view() -> list[dict]:
    """The catalog's «قريباً» items for the page, each with ``owned`` (the game is on this PC: Steam appmanifest, Epic
    / GOG install; read only) and ``followed`` («أخبرني حين تجهز»)."""
    from . import steam, stores
    out = []
    for u in STATE.catalog().get("upcoming") or []:
        owned = False
        try:
            if u["store"] == "steam" and u["appid"]:
                owned = steam.find_game(u["appid"]) is not None
            elif u["store"] in ("epic", "gog"):
                owned = stores.find(u) is not None
        except OSError:
            owned = False
        out.append({**u, "owned": owned, "followed": popular.is_followed(u)})
    out.sort(key=lambda x: (not x["owned"], x["expected"] or "9999", x["name_en"].lower()))
    return out


def _upcoming_item(uid: str) -> dict:
    for u in STATE.catalog().get("upcoming") or []:
        if u["id"] == uid:
            return u
    raise LibraryError("لم نجد هذه اللعبة في قائمة «قريباً». حدّث الصفحة.", "unknown_upcoming")


def _job(kind: str, gid: str, fn) -> dict:
    def run():
        try:
            return fn()
        finally:
            STATE.invalidate()
    return {"job": jobs.start(kind, gid, run).view()}


def _auto_update_job(games: list[dict]) -> dict:
    """The job body of «حدّث تعريباتي وحدك» while the app is open: one try per due update, the banner, ONE
    notification for the whole run."""
    try:
        res = autoupdate.run(games)
    finally:
        STATE.invalidate()
    items = res["updated"] + res["failed"]
    if items:
        news.add_pending(items)
        threading.Thread(target=news.notify, args=("مكتبة عرّبها", autoupdate.summary_ar(res) + "."), daemon=True).start()
    text = autoupdate.summary_ar(res)
    return {"ok": not res["failed"], "message_ar": text + "." if text else "لا تحديثات الآن.", "updated": [x["id"] for x in res["updated"]],
            "failed": [x["id"] for x in res["failed"]]}


def auto_update_tick() -> bool:
    """While the app is open: start the automatic updates as a job when the setting is on, the catalog in memory was
    read fresh (never the saved copy shown before the network answered), no other job runs and something is due.
    True when a job was started. Never raises."""
    try:
        if not autoupdate.enabled():
            return False
        cat = STATE.cat
        if cat is None or cat.get("stale") or cat.get("origin") not in ("url", "file") or jobs.busy() is not None:
            return False
        games = list(cat["games"])
        if not autoupdate.due(games):
            return False
        jobs.start("auto-update", "", lambda: _auto_update_job(games))
        return True
    except LibraryError:                       # «busy»: a job started meanwhile; the next tick tries again
        return False
    except Exception:  # noqa: BLE001 - a background courtesy
        log.exception("auto-update tick failed")
        return False


def auto_update_loop(stop: threading.Event, first_s: float = 120.0, every_s: float = 3600.0) -> None:
    """A tick two minutes after the start (the page has refreshed the catalog by then), then every hour (the catalog
    in memory changes only when the page refreshes it; one try per version keeps a failing update from looping)."""
    wait = first_s
    while not stop.wait(wait):
        auto_update_tick()
        wait = every_s


def _reenable_later(gid: str) -> None:
    try:
        r = installer.wait_and_reenable(gid, stop=QUIT)
        if r is not None:
            log.info("play in English: re-enabled %s: %s", gid, r.get("ok"))
    except Exception:  # noqa: BLE001 - recover_all re-enables at the next start
        log.exception("play in English: re-enable of %s failed", gid)
    finally:
        STATE.invalidate()


def api_post(path: str, body: dict) -> dict:
    gid = str(body.get("id", ""))
    confirm = body.get("confirm_build") is True
    if path == "/api/precheck":
        return precheck(STATE.game(gid))
    if path == "/api/install":
        g = STATE.game(gid)
        return _job("install", gid, lambda: installer.install(g, confirm))
    if path == "/api/remove":
        return _job("remove", gid, lambda: installer.remove(gid))
    if path == "/api/update":
        g = STATE.game(gid)
        return _job("update", gid, lambda: installer.update(g, confirm))
    if path == "/api/repair":
        g = STATE.game(gid)
        return _job("repair", gid, lambda: installer.repair(g))
    if path == "/api/reinstall":
        g = STATE.game(gid)
        return _job("reinstall", gid, lambda: installer.reinstall(g, confirm))
    if path == "/api/verify":
        STATE.game(gid)
        r = installer.verify(gid)
        STATE.invalidate()
        return r
    if path == "/api/download":
        g = STATE.game(gid)
        folder = None
        if body.get("choose") is True:
            folder = pick_folder("اختر المجلد الذي يُحفظ فيه ملف التعريب")
            if not folder:
                return {"ok": False, "cancelled": True, "message_ar": "لم تختر مجلداً."}
        folder = folder or settings.load()["download_dir"] or str(downloads_dir())
        if not Path(folder).is_dir():                 # the folder chosen in the settings was removed or unplugged
            folder = str(downloads_dir())

        def dl():
            r = installer.download_only(g, folder)
            DOWNLOADED[gid] = r["path"]
            return r
        return _job("download", gid, dl)
    if path in ("/api/choose-folder", "/api/set-folder"):
        g = STATE.game(gid)
        folder = str(body.get("path", "")) if path == "/api/set-folder" else pick_folder("اختر مجلد اللعبة")
        if not folder:
            return {"ok": False, "cancelled": True, "message_ar": "لم تختر مجلداً."}
        r = installer.set_folder(g, folder)
        STATE.invalidate()
        return r
    if path == "/api/store-page":                       # a game not on this PC: its Steam store page
        g = STATE.game(gid)
        if g.get("store") != "steam" or not re.fullmatch(r"[0-9]{1,10}", str(g.get("appid", ""))):
            raise LibraryError("هذه اللعبة ليست من Steam.", "no_store")
        try:
            open_external(f"steam://store/{g['appid']}")          # the Steam client, when it is installed
        except OSError:
            open_external(f"https://store.steampowered.com/app/{g['appid']}/")
        return {"ok": True}
    if path == "/api/update-all":
        games = [g for g in STATE.catalog()["games"] if catalog.matches(g, "")]
        return _job("update-all", "", lambda: update_all(games))
    if path == "/api/install-all":
        games = [g for g in STATE.catalog()["games"] if catalog.matches(g, "")]
        if isinstance(body.get("ids"), list):              # «انقل تعريباتي»: only the games of the list
            want = {str(i) for i in body["ids"][:transfer.MAX_GAMES]}
            games = [g for g in games if g["id"] in want]
        return _job("install-all", "", lambda: installer.install_all(games))
    if path == "/api/restore-all":
        names = {g["id"]: g["name_ar"] for g in STATE.catalog()["games"]}
        return _job("restore-all", "", lambda: installer.restore_all(names))
    if path == "/api/ack-corrupt":
        moved = installer.acknowledge_corrupt()
        STATE.invalidate()
        return {"ok": True, "moved": moved}
    if path == "/api/disable":
        STATE.game(gid)
        return _job("disable", gid, lambda: installer.disable(gid))
    if path == "/api/enable":
        STATE.game(gid)
        return _job("enable", gid, lambda: installer.enable(gid))
    if path == "/api/rollback-version":
        g = STATE.game(gid)
        return _job("rollback-version", gid, lambda: installer.rollback_version(g, confirm))
    if path == "/api/adopt":
        g = STATE.game(gid)
        return _job("adopt", gid, lambda: installer.adopt(g))
    if path == "/api/manual-steps":
        return installer.manual_steps(STATE.game(gid))
    if path == "/api/diagnostics":
        return diagnostics.preview({g["id"]: g["name_ar"] for g in STATE.catalog()["games"]})
    if path == "/api/diagnostics-save":
        d = settings.load()["download_dir"]
        return diagnostics.save(str(body.get("token", "")), Path(d) if d else None)
    if path == "/api/open-security":                     # Windows Security → protection history (never «turn off»)
        open_external("windowsdefender://threat/")
        return {"ok": True}
    if path == "/api/open-diagnostics-folder":
        d = diagnostics.LAST_SAVED.get("dir")
        if not d or not Path(d).is_dir():
            raise LibraryError("لم نحفظ ملف تشخيص بعد.", "no_file")
        open_external(str(d))
        return {"ok": True}
    if path == "/api/open-download-folder":             # the folder of this game's last «نزّل الملف فقط»
        p = DOWNLOADED.get(gid)
        if not p or not Path(p).parent.is_dir():
            raise LibraryError("لم نجد الملف المنزّل.", "no_file")
        open_external(str(Path(p).parent))
        return {"ok": True}
    if path == "/api/open-game-folder":                 # step 2 of the manual install: the game's own folder
        loc = installer.locate(STATE.game(gid))
        if not loc or not Path(loc["dir"]).is_dir():
            raise LibraryError("لم نجد مجلد هذه اللعبة. افتحه من Steam: زر أيمن على اللعبة ← إدارة ← تصفّح الملفات المحلية.",
                               "no_game")
        open_external(str(loc["dir"]))
        return {"ok": True}
    if path == "/api/settings":
        return {"ok": True, "settings": settings.set_user(body)}
    if path == "/api/settings-folder":
        folder = pick_folder("اختر المجلد الذي تُحفظ فيه الملفات المنزّلة")
        if not folder:
            return {"ok": False, "cancelled": True, "message_ar": "لم تختر مجلداً."}
        return {"ok": True, "settings": settings.set_user({"download_dir": folder})}
    if path == "/api/storage":
        return {"ok": True, **storage.usage({g["id"]: g["name_ar"] for g in STATE.games()})}
    if path == "/api/storage-clean":
        r = storage.clean(str(body.get("kind", "")), gid)
        STATE.invalidate()
        return r
    if path == "/api/open-data-folder":
        open_external(str(storage.home()))
        return {"ok": True}
    if path == "/api/app-changes":
        return {"ok": True, "version": VERSION,
                "changes": [{"version": v, "items": list(x)} for v, x in changes.APP_CHANGES]}
    if path == "/api/app-check":                        # «تحديث البرنامج»: read the catalog again, say what is there
        return selfupdate.check(STATE.catalog(refresh=True))
    if path == "/api/app-update":
        lib = STATE.catalog().get("library")
        selfupdate._need(lib)
        return _job("app-update", "", lambda: selfupdate.download(lib))
    if path == "/api/app-update-run":
        r = selfupdate.run(STATE.catalog().get("library"), open_external)
        if r.get("started"):                 # the installer replaces our files: get out of its way
            threading.Timer(1.5, QUIT.set).start()
        return r
    if path == "/api/popular":
        return {"ok": True, **popular.with_catalog(popular.load(body.get("refresh") is True), STATE.catalog()["games"])}
    if path == "/api/export":                           # «احفظ قائمة تعريباتي»: ids, names, versions; nothing personal
        out = Path(settings.load()["download_dir"] or downloads_dir())
        r = transfer.export(STATE.catalog()["games"], installer.scan_journals()[0], out)
        open_external(str(out))
        return {"ok": True, **r}
    if path == "/api/import":                           # the list from another PC: what it would install here
        ids = transfer.parse(str(body.get("text") or ""))
        return {"ok": True, **transfer.plan(ids, STATE.catalog()["games"], installer.status)}
    if path == "/api/follow":                           # «أخبرني حين يصير معرّباً»: kept on this PC, nothing sent
        if "upcoming" in body:                          # «أخبرني حين تجهز» on a «قريباً» item: followed by its id
            return {"ok": True, **popular.follow_upcoming(_upcoming_item(str(body.get("upcoming", ""))),
                                                          body.get("on") is True)}
        return {"ok": True, "followed": popular.follow(str(body.get("name", "")), body.get("on") is True)}
    if path == "/api/arabic-status":                    # «حالة العربية في كل ألعابي»: known now, the rest fills in
        return mygames.arabic_status(STATE.catalog()["games"])
    if path == "/api/ready":                            # «تعريبات الفرق»: made by other teams, opened on their own sites
        return readygames.view()
    if path == "/api/ready-open":
        open_external(readygames.address(str(body.get("id", "")), int(body.get("n") or 0)))
        return {"ok": True}
    if path == "/api/upcoming":                         # «قريباً»: announced, nothing to download yet
        return {"ok": True, "upcoming": upcoming_view()}
    if path == "/api/notify-done":                      # a job ended while the window was minimised: one notification
        j = jobs.JOBS.get(int(body.get("job", 0) or 0))
        if j is None or j.state == "running" or getattr(j, "notified", False):
            return {"ok": False}
        j.notified = True
        r = j.result if isinstance(j.result, dict) else {}
        text = str(r.get("message_ar") or ("تمّت العملية." if j.state == "done" else "لم تكتمل العملية."))[:200]
        threading.Thread(target=news.notify, args=("مكتبة عرّبها", text), daemon=True).start()
        return {"ok": True}
    if path == "/api/news-dismiss":
        news.dismiss()
        return {"ok": True}
    if path == "/api/play-english":
        g = STATE.game(gid)
        r = installer.play_english(g, lambda appid: open_external(f"steam://run/{appid}"))
        STATE.invalidate()
        if r.get("ok"):
            threading.Thread(target=_reenable_later, args=(gid,), daemon=True).start()
        return r
    if path == "/api/request-game":
        name = str(body.get("name", "")).strip()
        if not 2 <= len(name) <= 120:
            raise LibraryError("اكتب اسم اللعبة أولاً.", "no_name")
        # the site's request page with the name filled in: no account needed (a GitHub issue only when asked for)
        url = (catalog.request_url(name, STATE.catalog().get("report_base")) if body.get("via") == "github"
               else popular.request_page(name))
        if body.get("open") is True:
            open_external(url)
        return {"ok": True, "url": url}
    if path == "/api/rate":                             # «قيّم هذا التعريب»: the site's rating page; the app sends nothing
        g = STATE.game(gid)
        jr = installer.load_journal(gid) or {}
        st = installer.status(g)
        ver = str(jr.get("version") or "")
        if st.get("state") not in RATEABLE or not ver:
            raise LibraryError("ثبّت التعريب أولاً، ثم قيّمه.", "not_installed")
        url = ratings.rate_url(g["id"], ver)
        open_external(url)
        ratings.remember(g["id"], ver)
        STATE.invalidate()
        return {"ok": True, "url": url, "version": ver}
    if path == "/api/lines":                            # «بلّغ عن سطر خاطئ»: search the installed index, on this PC only
        STATE.game(gid)
        return linereports.lines(gid, str(body.get("q") or ""))
    if path == "/api/report_line":                      # the site's report page with ids and a reason code; no text
        g = STATE.game(gid)
        st = installer.status(g)
        if st.get("state") not in RATEABLE:
            raise LibraryError("ثبّت التعريب أولاً، ثم بلّغ عن السطر.", "not_installed")
        url = linereports.report(g["id"], str(body.get("line") or ""), str(body.get("reason") or ""))
        open_external(url)
        return {"ok": True, "url": url}
    if path in ("/api/suggest_check", "/api/suggest"):   # «اقترح تصحيحاً»: checked here, never only in the page
        g = STATE.game(gid)
        if installer.status(g).get("state") not in RATEABLE:
            raise LibraryError(suggest.NOT_INSTALLED_AR, "not_installed")
        on = bool((STATE.catalog() or {}).get("suggest"))
        if path == "/api/suggest_check":
            c = suggest.check(g, body, on)
            return {k: v for k, v in c.items() if k not in ("url", "journal")}
        r = suggest.send(g, body, on, open_external)
        STATE.invalidate()
        return r
    if path == "/api/suggestions":                      # «اقتراحاتي»: kept on this PC; the fate from the installed index
        names = {x["id"]: x["name_ar"] for x in STATE.catalog().get("games", [])}
        return suggest.listing(gid, names)
    if path == "/api/suggestion_send":
        g = STATE.game(gid)
        return suggest.resend(g, int(body.get("n") or 0), open_external)
    if path == "/api/suggestion_forget":
        suggest.forget(int(body.get("n") or 0))
        STATE.invalidate()
        return {"ok": True}
    if path == "/api/heartbeat":                        # also which job runs: one the app started by itself
        j = jobs.busy()                                 # («حدّث تعريباتي وحدك») shows on the page within 10 s
        return {"ok": True, "job": j.view() if j else None}
    if path == "/api/bye":
        LIFE.gone()
        return {"ok": True}
    if path == "/api/quit":
        if jobs.busy():
            raise LibraryError("عملية جارية الآن. انتظر حتى تنتهي ثم أغلق البرنامج.", "busy")
        QUIT.set()
        return {"ok": True}
    if path == "/api/cancel":
        j = jobs.JOBS.get(int(body.get("job", 0) or 0))
        if j is not None and j.state == "running":
            j.request_cancel()
        return {"ok": True}
    if path == "/api/play":
        g = STATE.game(gid)
        loc = installer.locate(g)
        if not (loc and loc["source"] == "steam" and re.fullmatch(r"[0-9]{1,10}", g.get("appid", ""))):
            raise LibraryError("التشغيل من هنا متاح لألعاب Steam فقط.", "no_play")
        open_external(f"steam://rungameid/{g['appid']}")
        # 1.3.3: the first «العب» after an install of the translation by this version or later (its journal carries
        # "rate_prompt"; an install made by 1.3.2 or earlier is never asked): the page asks once «قيّم هذا التعريب»
        # (when the player is back from the game); nothing is sent unless the player then takes the usual rating step
        jr = installer.load_journal(gid) or {}
        ver = str(jr.get("version") or "")
        if jr.get("rate_prompt") == 1 and installer.status(g).get("state") == "installed" and \
                ratings.should_ask(g["id"], ver):
            return {"ok": True, "ask_rate": True}
        return {"ok": True}
    if path == "/api/rate_asked":                       # the one prompt was shown: never again for this game
        STATE.game(gid)
        ratings.mark_asked(gid)
        return {"ok": True}
    if path == "/api/report":
        g = STATE.game(gid)
        open_external(catalog.report_url(g, installer.load_journal(gid)))
        return {"ok": True}
    if path == "/api/open-page":
        # The ONLY page this still opens: the Library's own newer release, when the catalog gives no checked download
        # for it (an installer cannot be run unchecked). No translation's or game's page opens in a browser any more:
        # their details are shown inside the app (web/cards.js), so a game id is refused here.
        url = str(body.get("url", ""))
        lib = STATE.catalog().get("library") or {}
        if gid or not lib.get("url") or url != lib["url"] or not installer.net.allowed_url(url):
            raise LibraryError("رابط غير معروف.", "bad_link")
        open_external(url)
        return {"ok": True}
    raise LibraryError("طلب غير معروف.", "not_found")


SLOW_S = 10.0


class Handler(BaseHTTPRequestHandler):
    server_version = "ArrabhaLibrary"
    timeout = 120

    def log_message(self, fmt, *args):
        pass

    def handle_one_request(self):
        """Every request is timed: one that takes over 10 s is written to the log (and so to the diagnostics
        file), with what it was, so a «the app froze» report says where."""
        t0 = time.monotonic()
        try:
            super().handle_one_request()
        finally:
            dt = time.monotonic() - t0
            path = (getattr(self, "path", "") or "").split("?", 1)[0]
            if dt > SLOW_S and path:
                log.warning("slow request: %s %s took %.1f s", getattr(self, "command", ""), path[:80], dt)

    def _host_ok(self) -> bool:
        port = self.server.server_address[1]  # type: ignore[index]  # an (host, port) tuple: AF_INET
        if self.headers.get("Host", "") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        origin = self.headers.get("Origin")
        if self.command != "GET" and origin and origin not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
            return False
        if self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            return False
        return True

    def _token_ok(self, query: dict | None = None) -> bool:
        got = self.headers.get(TOKEN_HEADER) or ""
        if not got and query is not None:            # <img src> cannot send a header: covers only
            got = (query.get("t") or [""])[0]
        if hmac.compare_digest(got.encode(), TOKEN.encode()):
            if not self.path.startswith("/api/bye"):
                LIFE.seen()
            return True
        return False

    def _send(self, code: int, data: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if "Cache-Control" not in (extra or {}):
            self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, e: LibraryError, code: int = 409):
        self.send_json({"ok": False, "code": e.code, "message_ar": e.ar}, code)

    def do_GET(self):
        if not self._host_ok():
            return self.send_json({"ok": False, "message_ar": "مرفوض"}, 403)
        u = urlsplit(self.path)
        q = parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                return self._send(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8",
                                  {"Content-Security-Policy": CSP})
            if u.path.startswith("/static/") and u.path[8:] in STATIC:
                p = WEB / u.path[8:]
                ctype = {".js": "application/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                         ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8",
                         ".ico": "image/x-icon"}.get(p.suffix) or mimetypes.guess_type(p.name)[0] or "application/octet-stream"
                return self._send(200, p.read_bytes(), ctype)
            img = u.path.startswith(("/api/cover/", "/api/shot/", "/api/ready-pic/"))
            if u.path.startswith("/api/") and not self._token_ok(q if img else None):
                return self.send_json({"ok": False, "message_ar": "مرفوض"}, 403)
            if u.path == "/api/ping":
                return self.send_json({"ok": True, "app": "arrabha-library", "version": VERSION})
            if u.path == "/api/state":
                return self.send_json(api_state(q.get("q", [""])[0][:100], q.get("refresh", ["0"])[0] == "1"))
            m = re.fullmatch(r"/api/cover/([a-z0-9][a-z0-9-]{0,63})", u.path)
            if m:
                got = cover_for(m.group(1))
                if not got:
                    return self.send_json({"ok": False}, 404)
                return self._send(200, got[0], got[1], {"Cache-Control": "private, max-age=86400"})
            m = re.fullmatch(r"/api/ready-pic/([a-z0-9][a-z0-9-]{0,79})/(cover|wide)", u.path)
            if m:
                got = readygames.picture(m.group(1), m.group(2))
                if not got:
                    return self.send_json({"ok": False}, 404)
                return self._send(200, got[0], got[1], {"Cache-Control": "private, max-age=86400"})
            m = re.fullmatch(r"/api/shot/([a-z0-9][a-z0-9-]{0,63})/(\d)/(before|after)", u.path)
            if m:
                got = covers.get_shot(STATE.game(m.group(1)), int(m.group(2)), m.group(3))
                if not got:
                    return self.send_json({"ok": False}, 404)
                return self._send(200, got[0], got[1], {"Cache-Control": "private, max-age=86400"})
            m = re.fullmatch(r"/api/job/(\d{1,9})", u.path)
            if m:
                j = jobs.JOBS.get(int(m.group(1)))
                return self.send_json(j.view() if j else {"state": "gone"})
            return self.send_json({"ok": False, "message_ar": "غير موجود"}, 404)
        except LibraryError as e:
            return self._error(e)
        except Exception:  # noqa: BLE001 - plain Arabic, never a dropped connection or a traceback
            log.exception("GET %s failed", u.path)
            return self.send_json({"ok": False, "code": "internal", "message_ar": INTERNAL_AR}, 500)

    def do_POST(self):
        if not self._host_ok():
            return self.send_json({"ok": False, "message_ar": "مرفوض"}, 403)
        if not self._token_ok():
            return self.send_json({"ok": False, "message_ar": "مرفوض"}, 403)
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self.send_json({"ok": False, "message_ar": "مرفوض"}, 415)
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n > 64 << 10:
            return self.send_json({"ok": False, "message_ar": "طلب كبير جداً"}, 413)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self.send_json({"ok": False, "message_ar": "طلب غير صالح"}, 400)
        try:
            return self.send_json(api_post(urlsplit(self.path).path, body))
        except LibraryError as e:
            return self._error(e, 404 if e.code == "not_found" else 409)
        except OSError as e:
            log.exception("request failed")
            return self.send_json({"ok": False, "code": "os", "message_ar": "تعذّر إتمام العملية: "
                                   + (e.strerror or "خطأ في الملفات") + ". حاول مرة أخرى."}, 500)
        except Exception:  # noqa: BLE001
            log.exception("POST %s failed", self.path)
            return self.send_json({"ok": False, "code": "internal", "message_ar": INTERNAL_AR}, 500)


class AppServer(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"
    daemon_threads = True


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_server(port: int = 0) -> AppServer:
    """The self-check, recover unfinished journals, then bind 127.0.0.1:<port>."""
    try:
        health.check()
    except Exception:  # noqa: BLE001 - a courtesy: never stops the app from opening
        log.exception("self-check failed")
    STATE.recovered = installer.recover_all()
    return AppServer(("127.0.0.1", port or free_port()), Handler)
