"""The public catalog of Arabic translations (schema: docs/catalog.md). Network first, then the last good copy."""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from . import VERSION, ed25519, net
from .common import LibraryError, fold, home, path_form, write_json

log = logging.getLogger("arrabha_library")

DEFAULT_URL = "https://fastkiwi.app/data/arabic-games.json"
DEFAULT_REPORT_URL = "https://github.com/sarmadiq9090-coder/sarmadiq9090-coder.github.io/issues/new"
REQUEST_URL = "https://fastkiwi.app/ar/games/requests/"
SUPPORTED_VERSION = 1
MAX_CATALOG = 2 << 20            # 2 MiB
MAX_GAMES = 2000
MAX_ZIP = 4 << 30                # 4 GiB
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_DIGITS = re.compile(r"^[0-9]{1,20}$")
_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_SEMVER = re.compile(r"^(\d{1,6})\.(\d{1,6})\.(\d{1,6})$")
STORES = ("steam", "gog", "epic", "other")

NEWER_AR = "الفهرس أحدث من هذا الإصدار من البرنامج. ثبّت آخر إصدار من «مكتبة عرّبها»."
BROKEN_AR = "الفهرس تالف أو ليس بالصيغة المتوقعة."
UNAVAILABLE_AR = "تعذّر تحميل فهرس الترجمات الآن، ولا توجد نسخة سابقة محفوظة. حاول لاحقاً."


def source() -> str:
    return os.environ.get("ARRABHA_LIBRARY_CATALOG") or DEFAULT_URL


def cache_path() -> Path:
    return home() / "catalog-cache.json"


def _str(v, n=300) -> bool:
    return isinstance(v, str) and 0 < len(v.strip()) <= n


_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EPIC = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


def _optional_fields(g: dict, store: str) -> tuple[dict, str]:
    """scope, added, translator, date, lines, reviewed_pct, epic_app, gog_id, enable_ar."""
    out = {}
    scope = g.get("scope", "")
    if scope not in ("", "full", "menus"):
        return {}, "scope must be full or menus"
    out["scope"] = scope
    for k in ("added", "date"):
        v = g.get(k, "")
        if v and not (isinstance(v, str) and _DATE.match(v)):
            return {}, f"{k} must be YYYY-MM-DD"
        out[k] = v or ""
    tr = g.get("translator", "")
    if not isinstance(tr, str) or len(tr) > 80:
        return {}, "bad translator"
    out["translator"] = tr.strip()
    lines = g.get("lines")
    if lines is not None and (not isinstance(lines, int) or isinstance(lines, bool) or not 0 <= lines <= 10_000_000):
        return {}, "bad lines"
    out["lines"] = lines
    pct = g.get("reviewed_pct")
    if pct is not None and (not isinstance(pct, (int, float)) or isinstance(pct, bool) or not 0 <= pct <= 100):
        return {}, "bad reviewed_pct"
    out["reviewed_pct"] = pct
    ep = g.get("epic_app", "")
    if ep and not (isinstance(ep, str) and _EPIC.match(ep)):
        return {}, "bad epic_app"
    gog = str(g.get("gog_id", "") or "")
    if gog and not (_DIGITS.match(gog) and len(gog) <= 20):
        return {}, "bad gog_id"
    if store == "epic" and not ep:
        pass                                # an Epic entry without epic_app: found only through a chosen folder
    out["epic_app"], out["gog_id"] = ep or "", gog
    en = g.get("enable_ar", "")
    if en and not _str(en, 1000):
        return {}, "bad enable_ar"
    out["enable_ar"] = (en or "").strip()        # how to turn the Arabic on inside the game, after the install
    return out, ""


def validate_entry(g, origin: str, base_dir: Path | None) -> tuple[dict | None, str]:
    """(clean entry, '') or (None, English reason)."""
    if not isinstance(g, dict):
        return None, "not an object"
    gid = g.get("id")
    if not isinstance(gid, str) or not _ID.match(gid):
        return None, "bad id"
    for k in ("name_ar", "name_en"):
        if not _str(g.get(k), 200):
            return None, f"bad {k}"
    store = g.get("store")
    if store not in STORES:
        return None, "store must be one of " + "/".join(STORES)
    appid = str(g.get("appid", "") or "")
    if store == "steam" and (not _DIGITS.match(appid) or len(appid) > 10):
        return None, "bad appid"
    if appid and not _DIGITS.match(appid):
        return None, "bad appid"
    detect = g.get("detect", [])
    if not isinstance(detect, list) or len(detect) > 50 or \
            any(not isinstance(x, str) or path_form(x.rstrip("/")) for x in detect):
        return None, "bad detect"
    inst = g.get("install")
    if inst not in ("copy", "page"):
        return None, "install must be copy or page"
    page = g.get("page")
    if not net.allowed_url(page):
        return None, "page must be an https link on an allowed host"
    version = g.get("version", "")
    if not isinstance(version, str) or len(version) > 40:
        return None, "bad version"
    note = g.get("note_ar", "")
    if not isinstance(note, str) or len(note) > 2000:
        return None, "bad note_ar"
    out = {"id": gid, "name_ar": g["name_ar"].strip(), "name_en": g["name_en"].strip(), "store": store,
           "appid": appid, "version": version, "install": inst, "page": page, "note_ar": note,
           "detect": [x.replace("\\", "/") for x in detect]}
    shots = g.get("shots", [])
    if not isinstance(shots, list) or len(shots) > 10 or any(
            not isinstance(s, dict) or not all(net.allowed_url(s.get(k)) for k in ("before", "after"))
            or not isinstance(s.get("caption_ar", ""), str) or len(s.get("caption_ar", "")) > 200 for s in shots):
        return None, "bad shots (https images on allowed hosts only, caption_ar ≤ 200)"
    out["shots"] = [{"before": s["before"], "after": s["after"], "caption_ar": s.get("caption_ar", "")} for s in shots]
    extra, why = _optional_fields(g, store)
    if why:
        return None, why
    out.update(extra)
    cover = g.get("cover")
    if cover is not None and not net.allowed_url(cover):
        return None, "cover must be https on an allowed host"
    out["cover"] = cover or ""
    q = g.get("quality_ar", "")
    if not isinstance(q, str) or len(q) > 80:
        return None, "bad quality_ar"
    out["quality_ar"] = q
    th = g.get("toggle_hint", False)
    if not isinstance(th, bool):
        return None, "bad toggle_hint"
    out["toggle_hint"] = th
    rep = g.get("report_url", DEFAULT_REPORT_URL)
    if not net.allowed_url(rep) or urlsplit(rep).hostname != "github.com" or not urlsplit(rep).path.endswith(
            "/issues/new") or urlsplit(rep).query:
        return None, "report_url must be https://github.com/<owner>/<repo>/issues/new"
    out["report_url"] = rep
    tb = g.get("tested_builds")
    if tb is not None and (not isinstance(tb, list) or not 0 < len(tb) <= 200 or
                           any(not isinstance(x, str) or not _DIGITS.match(x) for x in tb)):
        return None, "bad tested_builds (a list of digit strings)"
    out["tested_builds"] = list(tb) if tb else []
    ki = g.get("known_issues_ar", [])
    if not isinstance(ki, list) or len(ki) > 20 or any(not _str(x, 300) for x in ki):
        return None, "bad known_issues_ar"
    out["known_issues_ar"] = [x.strip() for x in ki]
    ch = g.get("changes_ar", [])                 # what changed in this translation version («ما الجديد في التحديث»)
    if not isinstance(ch, list) or len(ch) > 20 or any(not _str(x, 300) for x in ch):
        return None, "bad changes_ar"
    out["changes_ar"] = [x.strip() for x in ch]
    bid = g.get("build_id")
    if bid is not None and not _DIGITS.match(str(bid)):
        return None, "bad build_id"
    out["build_id"] = str(bid) if bid is not None else ""
    if inst == "page":
        if "oneclick" in g:                     # 1.3.2: a page entry the app itself can install (an older app ignores it)
            why = _oneclick(g["oneclick"], out, origin, base_dir)
            if why:                             # never fatal: the entry stays a page entry («افتح صفحته»)
                log.warning("catalog entry %s: oneclick ignored: %s", gid, why)
        return out, ""
    if store == "steam" and not out["build_id"] and not out["tested_builds"]:
        return None, "a steam copy entry needs build_id or tested_builds"
    zurl = g.get("zip_url")
    if net.allowed_url(zurl):
        out["zip_url"] = zurl
    elif origin == "file" and isinstance(zurl, str) and not path_form(zurl) and base_dir is not None:
        out["zip_url"] = zurl                       # a local catalog (tests): a zip beside it, resolved inside
        out["zip_local"] = str(Path(base_dir).joinpath(*zurl.replace("\\", "/").split("/")))
    else:
        return None, "zip_url must be https on an allowed host"
    mir = g.get("mirrors", [])                  # the same zip elsewhere: tried in order when zip_url cannot be reached
    if not isinstance(mir, list) or len(mir) > 5 or any(not net.allowed_url(u) for u in mir):
        return None, "mirrors must be a list of at most 5 https URLs on allowed hosts"
    out["mirrors"] = [u for u in mir if u != out["zip_url"]]
    sha = g.get("sha256")
    if not isinstance(sha, str) or not _HEX64.match(sha):
        return None, "bad sha256"
    out["sha256"] = sha.lower()
    size = g.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_ZIP:
        return None, "bad size"
    out["size"] = size
    pats = g.get("patches", [])                 # only the changed files, from a kept version (arrabha_library/patch.py)
    if not isinstance(pats, list) or len(pats) > 5:
        return None, "patches must be a list of at most 5"
    out["patches"] = []
    for p in pats:
        if not isinstance(p, dict):
            return None, "bad patch"
        pu, pn = p.get("url"), p.get("size")
        if not all(isinstance(p.get(k), str) and _HEX64.match(p[k]) for k in ("from_sha256", "sha256")):
            return None, "bad patch sha256"
        if not isinstance(pn, int) or isinstance(pn, bool) or not 0 < pn <= size:
            return None, "bad patch size"
        q = {"from_sha256": p["from_sha256"].lower(), "sha256": p["sha256"].lower(), "size": pn, "url": pu}
        if net.allowed_url(pu):
            pass
        elif origin == "file" and isinstance(pu, str) and not path_form(pu) and base_dir is not None:
            q["local"] = str(Path(base_dir).joinpath(*pu.replace("\\", "/").split("/")))
        else:
            return None, "patch url must be https on an allowed host"
        out["patches"].append(q)
    rem = g.get("removal")
    if not isinstance(rem, dict):
        return None, "removal must be an object"
    clean = {}
    for k in ("delete", "dirs", "restore"):
        v = rem.get(k, [])
        if not isinstance(v, list) or len(v) > 100000 or any(not isinstance(x, str) or path_form(x) for x in v):
            return None, f"bad removal.{k}"
        clean[k] = [x.replace("\\", "/") for x in v]
    out["removal"] = clean
    return out, ""


# ---------------------------------------------------------------- one-click installs of page entries (1.3.2)
# "oneclick" on an entry whose "install" stays "page" (so apps up to 1.3.1, which skip any other "install" value and
# ignore unknown fields, keep showing «افتح صفحته»). Kinds (docs/catalog.md "One-click installs"):
#   mod    the zip's single folder goes into the game's own per-user mods folder, one this app knows by name
#          (KNOWN_MODS_DIRS: never a path the catalog makes up); the player then turns it on in the game's menu
#   build  the zip holds a patch over the player's OWN game file (pckbuild.py): the new file is built from it, only
#          when the file has exactly from_sha256 (one Steam build), never anything run
# An invalid "oneclick" leaves the entry a page entry (logged), never skipped.
ONECLICK_KINDS = ("mod", "build")
WRITE_KINDS = ("copy", *ONECLICK_KINDS)          # entries that write files: signatures, «غير موقّع», the cut-off
KNOWN_MODS_DIRS: dict[str, tuple[str, ...]] = {
    # as written in the catalog -> the folders under %LOCALAPPDATA% (the last one is the mods folder itself)
    "%LOCALAPPDATA%/Introversion/Prison Architect/mods": ("Introversion", "Prison Architect", "mods"),
}
BUILD_FORMATS = ("ctbar1",)
MAX_BUILD_FILE = 2 << 30
_PLAIN_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,99}$")


def _zip_source(oc: dict, origin: str, base_dir: Path | None) -> tuple[dict, str]:
    """{zip_url[, zip_local], sha256, size} of a oneclick zip, or ({}, reason). Same rules as a copy entry's zip."""
    out: dict[str, Any] = {}
    zurl = oc.get("zip_url")
    if net.allowed_url(zurl):
        out["zip_url"] = zurl
    elif origin == "file" and isinstance(zurl, str) and not path_form(zurl) and base_dir is not None:
        out["zip_url"] = zurl
        out["zip_local"] = str(Path(base_dir).joinpath(*zurl.replace("\\", "/").split("/")))
    else:
        return {}, "zip_url must be https on an allowed host"
    if str(zurl).lower().split("?", 1)[0].endswith(".exe"):
        return {}, "zip_url must not be an .exe"
    sha, size = oc.get("sha256"), oc.get("size")
    if not isinstance(sha, str) or not _HEX64.match(sha):
        return {}, "bad sha256"
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_ZIP:
        return {}, "bad size"
    out.update(sha256=sha.lower(), size=size)
    return out, ""


def _oneclick(oc, out: dict, origin: str, base_dir: Path | None) -> str:
    """Turn the clean page entry ``out`` into a "mod" or "build" entry from its raw "oneclick"; '' or the reason."""
    if not isinstance(oc, dict):
        return "not an object"
    kind = oc.get("kind")
    if kind not in ONECLICK_KINDS:
        return "kind must be one of " + "/".join(ONECLICK_KINDS)
    if out["store"] != "steam" or not out["appid"]:
        return "a steam entry only"
    src, why = _zip_source(oc, origin, base_dir)
    if why:
        return why
    spec: dict[str, Any] = {"kind": kind}
    if kind == "mod":
        md, folder, files = oc.get("mods_dir"), oc.get("folder"), oc.get("files")
        if md not in KNOWN_MODS_DIRS:
            return "mods_dir is not a mods folder this app knows"
        if not isinstance(folder, str) or not _PLAIN_NAME.match(folder) or path_form(folder):
            return "bad folder"
        if not isinstance(files, list) or not 0 < len(files) <= 10000 or any(
                not isinstance(x, str) or path_form(x) or not x.replace("\\", "/").startswith(folder + "/") for x in files):
            return "files: 1-10000 plain paths inside the folder"
        files = [x.replace("\\", "/") for x in files]
        if len({x.lower() for x in files}) != len(files):
            return "files: duplicates"
        dirs = sorted({"/".join(f.split("/")[:k]) for f in files for k in range(1, f.count("/") + 1)},
                      key=lambda d: (d.count("/"), d))
        spec.update(mods_dir=md, folder=folder)
        removal = {"delete": files, "dirs": dirs, "restore": []}
    else:
        fmt, target, member = oc.get("format"), oc.get("target"), oc.get("patch")
        if fmt not in BUILD_FORMATS:
            return "format must be one of " + "/".join(BUILD_FORMATS)
        if not isinstance(target, str) or path_form(target) or "/" in target or "\\" in target:
            return "target: a file name at the top of the game folder"
        if not isinstance(member, str) or path_form(member) or "/" in member:
            return "patch: the patch's name inside the zip"
        for k in ("from_sha256", "to_sha256"):
            if not isinstance(oc.get(k), str) or not _HEX64.match(oc[k]):
                return f"bad {k}"
        for k in ("from_size", "to_size"):
            v = oc.get(k)
            if not isinstance(v, int) or isinstance(v, bool) or not 0 < v <= MAX_BUILD_FILE:
                return f"bad {k}"
        if oc["from_sha256"].lower() == oc["to_sha256"].lower():
            return "from_sha256 equals to_sha256"
        if not out["build_id"]:
            return "a build entry needs build_id (the Steam build the patch was made from)"
        spec.update(format=fmt, target=target, patch=member, from_sha256=oc["from_sha256"].lower(),
                    to_sha256=oc["to_sha256"].lower(), from_size=oc["from_size"], to_size=oc["to_size"])
        removal = {"delete": [], "dirs": [], "restore": [target]}
    out.update(src, install=kind, oneclick=spec, mirrors=[], patches=[], removal=removal)
    return ""


def demote_to_page(e: dict) -> dict:
    """A oneclick entry back to the page entry it is for apps up to 1.3.1 («افتح صفحته»)."""
    if e.get("install") in ONECLICK_KINDS:
        for k in ("oneclick", "zip_url", "zip_local", "sha256", "size", "mirrors", "patches"):
            e.pop(k, None)
        e["install"], e["removal"] = "page", {"delete": [], "dirs": [], "restore": []}
    return e


def _top_report(data, default: str | None = DEFAULT_REPORT_URL) -> str | None:
    top = data.get("report_url") if isinstance(data, dict) else None
    if top is not None and not (isinstance(top, str) and net.allowed_url(top) and urlsplit(top).hostname == "github.com"
                                and urlsplit(top).path.endswith("/issues/new") and not urlsplit(top).query):
        log.warning("catalog report_url ignored: invalid")
        top = None
    return top or default


def suggest_format(data) -> int:
    """The catalog's top-level ``"line_suggestions": <n>``: the site's report page takes suggestions of format ``n``
    (1 = suggest.FORMAT). Absent or anything else: 0, «اقترح تصحيحاً» on an indexed line stays hidden. Apps up to
    1.2.1 ignore the key."""
    v = data.get("line_suggestions") if isinstance(data, dict) else None
    return 1 if v == 1 and not isinstance(v, bool) else 0


def request_url(name: str, base: str | None = None) -> str:
    """«اطلب تعريب لعبة»: a prefilled GitHub issue with the game-request label on the site repo."""
    title = f"طلب تعريب: {name.strip()[:120]}"
    body = "\n".join([f"اسم اللعبة: {name.strip()[:120]}", "المتجر (Steam / GOG / Epic): ", "رابط صفحة اللعبة: ",
                      "لماذا تريد تعريبها (اختياري): ", "", "(أُرسل من «مكتبة عرّبها»)"])
    return f"{base or DEFAULT_REPORT_URL}?title={quote(title, safe='')}&labels=game-request&body={quote(body, safe='')}"


def parse(data, origin: str = "url", base_dir: Path | None = None,
          remember: bool | None = None) -> tuple[list[dict], list[dict]]:
    """(valid games, skipped [{index, id, reason}]). Raises :class:`LibraryError` for a whole-catalog problem.

    With publisher keys embedded (:data:`PUBLISHER_PUBKEYS`), each RAW entry's ``signatures`` is checked first
    (:func:`sig_state`, before ``validate_entry`` rewrites anything) and the entry gets ``signed`` True / False; with
    none, nothing about signatures changes. ``remember``: keep the ids seen signed (``signed-seen.json``, the rollback
    guard); default only for the network catalog and its cache, never for a local file or tools/check_catalog.py."""
    if not isinstance(data, dict) or not isinstance(data.get("version"), int) or not isinstance(data.get("games"), list):
        raise LibraryError(BROKEN_AR, "catalog", "missing version or games")
    if data["version"] > SUPPORTED_VERSION:
        raise LibraryError(NEWER_AR, "catalog_newer", str(data["version"]))
    if data["version"] < 1:
        raise LibraryError(BROKEN_AR, "catalog", "bad version")
    games, skipped, seen = [], [], set()
    top = _top_report(data, None)                   # the catalog-wide default for entries without their own
    active = bool(PUBLISHER_PUBKEYS)                # none embedded: signatures are not looked at
    keys = trusted_keys(data)                       # a malformed embedded key verifies nothing (never "unsigned")
    if remember is None:
        remember = origin in ("url", "cache")
    memory = _SeenSigned(remember and active)
    for i, g in enumerate(data["games"][:MAX_GAMES]):
        state = sig_state(g, DOMAIN_ENTRY, keys) if active else ""
        if top and isinstance(g, dict) and "report_url" not in g:
            g = dict(g, report_url=top)
        e, why = validate_entry(g, origin, base_dir)
        if e and e["id"] in seen:
            e, why = None, "duplicate id"
        if e and state:
            e, why = memory.apply(e, state)
        if e is None:
            gid = g.get("id") if isinstance(g, dict) else None
            log.warning("catalog entry %s (%s) skipped: %s", i, gid, why)
            skipped.append({"index": i, "id": gid if isinstance(gid, str) else "", "reason": why})
            continue
        seen.add(e["id"])
        games.append(e)
    memory.save()
    return games, skipped


MAX_UPCOMING = 200
_EXPECTED = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")


def validate_upcoming(u) -> tuple[dict | None, str]:
    """(clean «قريباً» item, '') or (None, English reason). An announcement only: no download, nothing to install, so
    only the fields below are kept (whatever else an item carries is dropped, never passed to the page)."""
    if not isinstance(u, dict):
        return None, "not an object"
    uid = u.get("id")
    if not isinstance(uid, str) or not _ID.match(uid):
        return None, "bad id"
    for k in ("name_ar", "name_en"):
        if not _str(u.get(k), 200):
            return None, f"bad {k}"
    store = u.get("store")
    if store not in STORES:
        return None, "store must be one of " + "/".join(STORES)
    appid = str(u.get("appid", "") or "")
    if (store == "steam" or appid) and (not _DIGITS.match(appid) or len(appid) > 10):
        return None, "bad appid"
    note = u.get("note_ar", "")
    if not isinstance(note, str) or len(note) > 1000:
        return None, "bad note_ar"
    exp = u.get("expected", "")
    if exp and not (isinstance(exp, str) and _EXPECTED.match(exp)):
        return None, "expected must be YYYY-MM or YYYY-MM-DD"
    ep = u.get("epic_app", "")
    if ep and not (isinstance(ep, str) and _EPIC.match(ep)):
        return None, "bad epic_app"
    gog = str(u.get("gog_id", "") or "")
    if gog and not (_DIGITS.match(gog) and len(gog) <= 20):
        return None, "bad gog_id"
    return {"id": uid, "name_ar": u["name_ar"].strip(), "name_en": u["name_en"].strip(), "store": store,
            "appid": appid, "note_ar": note.strip(), "expected": exp or "", "epic_app": ep or "", "gog_id": gog}, ""


def parse_upcoming(data, game_ids=()) -> tuple[list[dict], list[dict]]:
    """The optional top-level ``upcoming`` list («قريباً»): (valid items, skipped [{index, id, reason}]). Never raises:
    a bad list only loses the announcements, never the catalog. An id that is already a real entry is dropped (it has
    arrived). Apps up to 1.2.1 ignore the key (``parse`` reads only ``games``)."""
    raw = data.get("upcoming") if isinstance(data, dict) else None
    if raw is None:
        return [], []
    if not isinstance(raw, list):
        log.warning("catalog upcoming ignored: not a list")
        return [], [{"index": -1, "id": "", "reason": "upcoming must be a list"}]
    have: set = set(game_ids)
    out: list[dict] = []
    skipped: list[dict] = []
    for i, u in enumerate(raw[:MAX_UPCOMING]):
        e, why = validate_upcoming(u)
        if e and e["id"] in {x["id"] for x in out}:
            e, why = None, "duplicate id"
        if e is None:
            uid = u.get("id") if isinstance(u, dict) else None
            log.warning("catalog upcoming %s (%s) skipped: %s", i, uid, why)
            skipped.append({"index": i, "id": uid if isinstance(uid, str) else "", "reason": why})
            continue
        if e["id"] not in have:
            out.append(e)
    return out, skipped


def _upcoming(data, games: list[dict]) -> list[dict]:
    return parse_upcoming(data, [g["id"] for g in games])[0]


def skipped_note_ar(skipped: list[dict]) -> str:
    """The plain Arabic line for entries skipped because of their signature ('' when none was)."""
    reasons = {s.get("reason") for s in skipped or []}
    out = []
    if reasons & {REASON_BAD_SIG, REASON_ROLLBACK, REASON_SEEN_SIGNED}:
        out.append(SIG_BAD_AR)
    if REASON_UNSIGNED in reasons:
        out.append(UNSIGNED_HIDDEN_AR)
    return " ".join(out)


def semver(v) -> tuple | None:
    m = _SEMVER.match(str(v or ""))
    return tuple(int(x) for x in m.groups()) if m else None


MAX_SETUP = 300 << 20            # the app's own installer: at most 300 MiB


def library_notice(data, ours: str) -> dict | None:
    """The catalog's optional "library": {version, url, sha256, download, size, changes_ar}: returned only when valid
    and newer than ``ours``. A banner links to ``url``; with ``download`` + ``sha256`` + ``size`` the app can also
    download the installer itself and check it (docs/catalog.md)."""
    lib = data.get("library") if isinstance(data, dict) else None
    if not isinstance(lib, dict):
        return None
    state = sig_state(lib, DOMAIN_LIBRARY, trusted_keys(data)) if PUBLISHER_PUBKEYS else ""
    if state == "bad":                        # a signature that does not match: the whole notice is ignored
        log.warning("catalog library notice ignored: its publisher signature does not verify")
        return None
    v, url, sha = lib.get("version"), lib.get("url"), lib.get("sha256", "")
    if semver(v) is None or not net.allowed_url(url) or (sha and not (isinstance(sha, str) and _HEX64.match(sha))):
        log.warning("catalog library notice ignored: invalid")
        return None
    new, cur = semver(v), semver(ours)
    if new is None or cur is None or new <= cur:
        return None
    out: dict[str, Any] = {"version": v, "url": url, "sha256": (sha or "").lower(), "download": "", "size": 0, "changes_ar": [],
                           "signed": state == "ok"}      # selfupdate.can_run: only a publisher-signed notice starts it
    dl, size = lib.get("download", ""), lib.get("size")
    if dl or size is not None:                # all three or nothing: a download without its size + sha256 is ignored
        if (net.allowed_url(dl) and str(dl).lower().split("?", 1)[0].endswith(".exe") and sha
                and isinstance(size, int) and not isinstance(size, bool) and 0 < size <= MAX_SETUP):
            out["download"], out["size"] = dl, size
        else:
            log.warning("catalog library download ignored: needs an https .exe on an allowed host, sha256 and size")
    ch = lib.get("changes_ar")
    if isinstance(ch, list):
        out["changes_ar"] = [c.strip() for c in ch[:20] if _str(c, 300)]
    return out


# ---------------------------------------------------------------- publisher signatures (docs/catalog.md)
# Arrabha's «انشر» signs each entry on the owner's PC (Ed25519, raw RFC 8032): "signatures": [{"key": <16 hex, a hint>,
# "ed25519": <base64 of 64 bytes>}] (at most 4) over a domain tag + the canonical JSON of the object without its
# "signatures" (sorted keys, "," / ":" with no spaces, UTF-8, ASCII keys, no floats / null, integers within +-2**53:
# byte-identical to arrabha/signing.py and the site's tools/catalog-signatures.mjs). One valid signature by a trusted
# key is enough. Trusted = the keys below + keys a trusted key vouches for in the catalog's top-level "keys"
# ("next-key" statements, a planned rotation).
# EMPTY = signatures are not looked at at all: every entry shows and installs exactly as before (no badge).
# The public key comes from: python -m arrabha.signing export-public (on the owner's PC; never a private key here).
PUBLISHER_PUBKEYS: tuple[str, ...] = ()
# The cut-off (the first release after every copy entry is signed): an unsigned copy entry is then not shown.
REQUIRE_SIGNED = False
DOMAIN_ENTRY = b"arrabha-catalog-entry-v1\n"
DOMAIN_LIBRARY = b"arrabha-library-release-v1\n"
DOMAIN_NEXT_KEY = b"arrabha-next-key-v1\n"
SIG_FIELD = "signatures"
MAX_PUB_SIGS = 4
MAX_KEY_STATEMENTS = 4
_SAFE_INT = 2 ** 53
SIG_BAD_AR = "تجاهلنا تعريباً لأن توقيعه لا يطابق محتواه."
UNSIGNED_HIDDEN_AR = "لم نعرض تعريباً غير موقّع."
REASON_BAD_SIG = "signature does not verify"
REASON_UNSIGNED = "unsigned (signatures are required)"
REASON_SEEN_SIGNED = "unsigned, but this id was seen signed before"
REASON_ROLLBACK = "older than a version already seen signed"
_VNUM = re.compile(r"^\d{1,9}(\.\d{1,9}){0,9}$")


def _canon_ok(v) -> bool:
    if isinstance(v, (bool, str)):
        return True
    if isinstance(v, int):
        return -_SAFE_INT < v < _SAFE_INT
    if isinstance(v, list):
        return all(_canon_ok(x) for x in v)
    if isinstance(v, dict):
        return all(isinstance(k, str) and k.isascii() and _canon_ok(x) for k, x in v.items())
    return False                                    # float, None, anything else: not signable


def _canonical(obj) -> bytes:
    """The canonical bytes (raises ValueError for what the publisher never signs)."""
    if not _canon_ok(obj):
        raise ValueError("not signable")
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _b64_exact(s, n: int) -> bytes | None:
    try:
        b = base64.b64decode(s, validate=True) if isinstance(s, str) else b""
    except ValueError:
        return None
    return b if len(b) == n else None


def _embedded_keys() -> list[bytes]:
    out = []
    for k in PUBLISHER_PUBKEYS:
        b = _b64_exact(k, ed25519.KEY_LEN)
        if b is None:
            log.error("PUBLISHER_PUBKEYS: %r is not a base64 32-byte key", str(k)[:60])
        else:
            out.append(b)
    return out


def key_id(pub: bytes) -> str:
    return hashlib.sha256(bytes(pub)).hexdigest()[:16]


def sig_state(raw, domain: bytes, keys: list[bytes] | None = None) -> str:
    """"ok" (a valid signature by one of ``keys``, default the embedded ones), "unsigned" (no ``signatures`` field) or
    "bad" (present but not valid: wrong key, changed content, malformed, more than 4). Never raises."""
    try:
        if not isinstance(raw, dict):
            return "bad"
        if SIG_FIELD not in raw:
            return "unsigned"
        sigs = raw[SIG_FIELD]
        if not isinstance(sigs, list) or not 0 < len(sigs) <= MAX_PUB_SIGS:
            return "bad"
        msg = domain + _canonical({k: v for k, v in raw.items() if k != SIG_FIELD})
        keys = _embedded_keys() if keys is None else keys
        for s in sigs:
            sig = _b64_exact(s.get("ed25519"), ed25519.SIG_LEN) if isinstance(s, dict) else None
            if sig is not None and any(ed25519.verify(k, msg, sig) for k in keys):
                return "ok"
        return "bad"
    except Exception:  # noqa: BLE001 - never a crash for a hostile catalog: not verified
        return "bad"


def trusted_keys(data) -> list[bytes]:
    """The embedded keys + the "next" keys of valid next-key statements (top-level ``keys``) signed by a trusted key.
    [] when no (valid) key is embedded."""
    keys = _embedded_keys()
    if not keys:
        return []
    stmts = data.get("keys") if isinstance(data, dict) else None
    stmts = stmts[:MAX_KEY_STATEMENTS] if isinstance(stmts, list) else []
    changed = True
    while changed:
        changed = False
        for st in stmts:
            if not isinstance(st, dict) or st.get("type") != "next-key":
                continue
            new = _b64_exact(st.get("next"), ed25519.KEY_LEN)
            if new is None or new in keys or st.get("next_id") != key_id(new):
                continue
            if sig_state(st, DOMAIN_NEXT_KEY, keys) == "ok":
                keys.append(new)
                changed = True
    return keys


def _vkey(v) -> tuple | None:
    """A version as numbers for the rollback guard ("1.01.03" -> (1, 1, 3)); None when not plain digits and dots."""
    v = str(v or "")
    return tuple(int(x) for x in v.split(".")) if _VNUM.match(v) else None


def seen_path() -> Path:
    return home() / "signed-seen.json"


class _SeenSigned:
    """``signed-seen.json``: {id: the highest version seen with a valid signature}. An id in it is never shown unsigned
    again, and a signed version older than it is refused (rollback guard). ``on`` False: read nothing, write nothing.
    A damaged file is read as empty (logged); nothing here ever raises."""

    def __init__(self, on: bool):
        self.on, self.data, self.dirty = on, {}, False
        if not on:
            return
        try:
            d = json.loads(seen_path().read_text(encoding="utf-8"))
            if isinstance(d, dict):
                self.data = {k: v for k, v in d.items() if isinstance(k, str) and isinstance(v, str)}
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            log.warning("signed-seen.json unreadable, starting empty: %s", e)

    def apply(self, e: dict, state: str) -> tuple[dict | None, str]:
        gid, copy = e["id"], e["install"] in WRITE_KINDS        # mod / build write files too
        if state == "bad":
            return None, REASON_BAD_SIG
        if state == "unsigned":
            if copy and REQUIRE_SIGNED and e["install"] in ONECLICK_KINDS and gid not in self.data:
                e, copy = demote_to_page(e), False      # still its page, as for apps up to 1.3.1
            if copy and REQUIRE_SIGNED:
                return None, REASON_UNSIGNED
            if gid in self.data:
                return None, REASON_SEEN_SIGNED
            if copy:
                e["signed"] = False                 # «غير موقّع» (a page entry installs nothing: no mark)
            return e, ""
        new, old = _vkey(e.get("version")), _vkey(self.data.get(gid))
        if new is not None and old is not None and new < old:
            return None, REASON_ROLLBACK
        e["signed"] = True
        if self.on and (gid not in self.data or (new is not None and (old is None or new > old))):
            self.data[gid] = str(e.get("version") or "")
            self.dirty = True
        return e, ""

    def save(self) -> None:
        if self.on and self.dirty:
            try:
                write_json(seen_path(), self.data)
            except OSError as e:
                log.warning("signed-seen.json not saved: %s", e)


# ---------------------------------------------------------------- signature (docs/catalog.md, "Signature")
# The owner's Ed25519 public keys (base64, 32 bytes) the catalog must be signed with: more than one only while a key
# is rotated. EMPTY = no signature is required (a network catalog is trusted on its host and TLS alone).
# Make keys with: python tools/catalog_key.py new
CATALOG_PUBKEYS: tuple[str, ...] = ()
MAX_SIG = 1024                   # the .sig: up to 4 base64 lines (one per key during a rotation)
SIG_TIMEOUT = 10
SIG_AR = "تعذّر التحقق من توقيع الفهرس، فلم نعتمد أي شيء جديد منه."
SIG_NONE_AR = "تعذّر التحقق من توقيع الفهرس، ولا توجد نسخة سابقة موثوقة محفوظة. حاول لاحقاً."


def signature_required() -> bool:
    """Any configured key, even a malformed one (that then verifies nothing): never fail open."""
    return bool(CATALOG_PUBKEYS)


def _pubkeys() -> list[bytes]:
    keys = []
    for k in CATALOG_PUBKEYS:
        try:
            b = base64.b64decode(k, validate=True)
        except (ValueError, TypeError):
            b = b""
        if len(b) == ed25519.KEY_LEN:
            keys.append(b)
        else:
            log.error("CATALOG_PUBKEYS: %r is not a base64 32-byte key", str(k)[:60])
    return keys


def sig_url(src: str) -> str:
    """``<catalog URL>.sig`` (the query string, if any, is kept after it)."""
    return urlsplit(src)._replace(path=urlsplit(src).path + ".sig").geturl()


def check_signature(raw: bytes, sig_text) -> bool:
    """True when a line of ``sig_text`` (the .sig file: base64 of a 64-byte Ed25519 signature per line, at most 4)
    signs the EXACT bytes ``raw`` with one of :data:`CATALOG_PUBKEYS`."""
    if isinstance(sig_text, (bytes, bytearray)):
        try:
            sig_text = bytes(sig_text).decode("ascii")
        except UnicodeDecodeError:
            return False
    if not isinstance(sig_text, str) or len(sig_text) > MAX_SIG:
        return False
    lines = [x.strip() for x in sig_text.splitlines() if x.strip()]
    if not 0 < len(lines) <= 4:
        return False
    keys = _pubkeys()
    for line in lines:
        try:
            sig = base64.b64decode(line, validate=True)
        except ValueError:
            continue
        if len(sig) == ed25519.SIG_LEN and any(ed25519.verify(k, raw, sig) for k in keys):
            return True
    return False


NO_CACHE = {"Cache-Control": "no-cache", "Pragma": "no-cache"}


def fresh_url(src: str) -> str:
    """``src`` with a cache-busting query: GitHub Pages' CDN keeps a copy up to 10 minutes (max-age=600), and a
    new query is a new cache key there, so a translation published a minute ago is seen now, not in 10 minutes."""
    u = urlsplit(src)
    q = (u.query + "&" if u.query else "") + f"t={int(time.time())}"
    return u._replace(query=q).geturl()


def _fetch(src: str) -> tuple[bytes, str]:
    """The catalog's raw bytes and, when signatures are required, its verified .sig text. A missing or invalid
    signature is a failed fetch (LibraryError ``signature``): nothing new is trusted. Both reads skip the CDN's
    copy (:func:`fresh_url` + no-cache headers); the cache file keeps ``src`` itself."""
    raw = net.fetch_bytes(fresh_url(src), MAX_CATALOG, timeout=20, headers=NO_CACHE)
    if not signature_required():
        return raw, ""
    try:
        sig = net.fetch_bytes(fresh_url(sig_url(src)), MAX_SIG, timeout=SIG_TIMEOUT, headers=NO_CACHE).decode("ascii")
    except (LibraryError, UnicodeDecodeError) as e:
        raise LibraryError(SIG_AR, "signature", f"no signature: {e}"[:300]) from e
    if not check_signature(raw, sig):
        raise LibraryError(SIG_AR, "signature", "the signature does not match the catalog")
    return raw, sig


def _write_cache(src: str, raw: bytes, sig: str, now: str) -> None:
    """The exact bytes + their signature, so the copy is verified again whenever it is read."""
    write_json(cache_path(), {"fetched_at": now, "url": src, "raw": base64.b64encode(raw).decode("ascii"),
                              "sig": sig})


def _read_cache() -> tuple[dict, object]:
    """(cache record, catalog data). The saved bytes are re-verified when signatures are required (a tampered or
    unsigned copy raises LibraryError ``signature``); an old cache with only "data" is read only when they are not."""
    c = json.loads(cache_path().read_text(encoding="utf-8"))
    if not isinstance(c, dict):
        raise TypeError("cache is not an object")
    if "raw" in c:
        raw = base64.b64decode(c["raw"], validate=True)
        if signature_required() and not check_signature(raw, c.get("sig")):
            raise LibraryError(SIG_AR, "signature", "the cached catalog's signature does not verify")
        return c, _decode(raw)
    if signature_required():
        raise LibraryError(SIG_AR, "signature", "the cached catalog has no signature")
    return c, c["data"]


def _decode(raw: bytes):
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as e:
        raise LibraryError(BROKEN_AR, "catalog", str(e)[:200]) from e


def load(src: str | None = None) -> dict:
    """{games, skipped, origin: url|file|cache, updated, warning_ar, error_ar}. Never raises."""
    src = src or source()
    try:
        return _load(src)
    except Exception:  # noqa: BLE001 - a surprise becomes the plain "unavailable" state
        log.exception("catalog load failed")
        return {"games": [], "skipped": [], "origin": "", "updated": "", "warning_ar": "", "error_ar": UNAVAILABLE_AR,
                "source": src, "library": None, "upcoming": []}


def _load(src: str) -> dict:
    res: dict[str, Any] = {"games": [], "skipped": [], "origin": "", "updated": "", "warning_ar": "", "error_ar": "",
           "source": src,
           "library": None, "upcoming": []}
    if src.lower().startswith(("https://", "http://")):
        try:
            raw, sig = _fetch(src)
            data = _decode(raw)
            games, skipped = parse(data, "url")
            now = time.strftime("%Y-%m-%d %H:%M")
            _write_cache(src, raw, sig, now)
            res.update(games=games, skipped=skipped, origin="url", updated=now, library=library_notice(data, VERSION),
                       report_base=_top_report(data), warning_ar=skipped_note_ar(skipped), upcoming=_upcoming(data, games),
                       suggest=suggest_format(data))
            return res
        except LibraryError as e:
            log.warning("catalog fetch failed: %s", e)
            why = e.ar
        try:
            c, data = _read_cache()
            games, skipped = parse(data, "cache")
            res.update(games=games, skipped=skipped, origin="cache", updated=str(c.get("fetched_at", "")),
                       library=library_notice(data, VERSION), upcoming=_upcoming(data, games),
                       suggest=suggest_format(data),
                       warning_ar=f"{why} نعرض آخر نسخة محفوظة من الفهرس. {skipped_note_ar(skipped)}".strip())
        except (OSError, ValueError, KeyError, TypeError, LibraryError) as e:
            if isinstance(e, LibraryError) and e.code == "signature":
                log.warning("catalog cache refused: %s", e)
            res["error_ar"] = why if why == NEWER_AR else SIG_NONE_AR if why == SIG_AR else UNAVAILABLE_AR
        return res
    p = Path(src)
    try:
        raw = p.read_bytes()
        if len(raw) > MAX_CATALOG:
            raise LibraryError(BROKEN_AR, "catalog", "too big")
        sigp = p.with_name(p.name + ".sig")             # a local catalog (tests, demos) is checked only when signed
        if signature_required() and sigp.is_file() and not check_signature(raw, sigp.read_bytes()[:MAX_SIG + 1]):
            raise LibraryError(SIG_AR, "signature", str(sigp))
        data = _decode(raw)
        games, skipped = parse(data, "file", p.parent)
        res.update(games=games, skipped=skipped, origin="file", library=library_notice(data, VERSION),
                   warning_ar=skipped_note_ar(skipped), upcoming=_upcoming(data, games), suggest=suggest_format(data),
                   updated=time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime)))
    except OSError:
        res["error_ar"] = UNAVAILABLE_AR
    except LibraryError as e:
        res["error_ar"] = e.ar
    return res


def load_cached(src: str | None = None) -> dict | None:
    """The last good network copy, without any network (first paint). None for a local catalog or no cache."""
    src = src or source()
    if not src.lower().startswith("https://"):
        return None
    try:
        c, data = _read_cache()
        games, skipped = parse(data, "cache")
    except (OSError, ValueError, KeyError, TypeError, LibraryError) as e:
        if isinstance(e, LibraryError) and e.code == "signature":
            log.warning("catalog cache refused: %s", e)
        return None
    return {"games": games, "skipped": skipped, "origin": "cache", "updated": str(c.get("fetched_at", "")),
            "warning_ar": skipped_note_ar(skipped), "error_ar": "", "source": src, "library": library_notice(data, VERSION),
            "stale": True, "upcoming": _upcoming(data, games),
            "suggest": suggest_format(data)}


def matches(game: dict, q: str) -> bool:
    q = fold(q)
    if not q:
        return True
    return q in fold(game.get("name_ar", "")) or q in fold(game.get("name_en", "")) or q in fold(game.get("id", ""))


def report_url(game: dict, installed: dict | None = None, wrong: str = "", right: str = "", why: str = "") -> str:
    """A prefilled GitHub new-issue link: game name, id, translation version, build id and an empty template (or, from
    «اقترح تصحيحاً», the line as the player sees it, his correction and its reason: suggest.py has checked them).
    Never a path, a user name or anything about the PC."""
    j = installed or {}
    title = f"خطأ في ترجمة {game['name_ar']} ({game['name_en']})"
    body = "\n".join([
        f"اللعبة: {game['name_ar']} / {game['name_en']}",
        f"المعرّف: {game['id']}",
        f"نسخة التعريب: {j.get('version') or game.get('version', '')}",
        f"build_id: {j.get('build_id') or game.get('build_id', '')}",
        *([f"سبب الاقتراح: {why}"] if why else []),
        "",
        *(["النص الخاطئ:", wrong, "", "الصواب:", right] if wrong or right else ["النص الخاطئ:", "", "الصواب:", ""]),
    ])
    return f"{game['report_url']}?title={quote(title, safe='')}&body={quote(body, safe='')}"
