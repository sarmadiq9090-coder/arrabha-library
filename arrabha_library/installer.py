"""Install / remove a translation in a Steam game folder, journaled so every change can be undone.

Home layout (``common.home()``):
  journals/<id>.json     what we did: added files (+ the sha256 we wrote), replaced files (backup + original sha256 +
                         the sha256 we wrote), folders we created; state installing | installed | removing
  backups/<id>/<rel>     the original of every file we replaced
  downloads/<id>.zip     the verified download (deleted after a successful install)
  staging/<id>/          the zip extracted and hashed, before anything in the game folder is touched
  corrupt/               unreadable journals, kept (never deleted) after the user acknowledged them
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import threading
import time
import zipfile
from pathlib import Path

from . import catalog, jobs, net, pckbuild, steam, stores, zstd
from .common import LibraryError, home, is_reparse, path_form, path_too_long, safe_dst, sha256_file, write_json
from .zipcheck import (  # noqa: F401 - re-exported
    MAX_FILES,
    MAX_RATIO,
    MAX_TOTAL,
    README,
    _member_name,
    check_file_types,
    check_loader,
    zip_members,
    zip_sums,
)

log = logging.getLogger("arrabha_library")

TMP_SUFFIX = ".arrabha-tmp"
SIZE_MARGIN = 64 << 10                 # download cap = catalog size + 64 KiB
SPACE_MARGIN = 32 << 20
LOCK = threading.Lock()                # one install / remove at a time (the server is threaded)
_after_file = None                     # tests: called after each file written (a crash simulation)

UPDATED_AR = "تحدّثت اللعبة: أزل التعريب ثم أعد تثبيته"
REVERTED_AR = "أعاد Steam ملفات اللعبة إلى الأصل"
UNKNOWN_AR = ("هذه الملفات استبدلها تعريب ثُبّت يدوياً ولا نملك أصلها، فتركناها: {files}. لإرجاعها اطلب من Steam "
              "«التحقق من سلامة ملفات اللعبة».")
HAND_AR = "يبدو أن التعريب مثبّت يدوياً"
COMPAT_AR = {True: "متوافق مع نسختك", False: "غير مجرَّب على نسختك", None: "نسخة اللعبة غير معروفة"}
KEPT_AR = ("إن غيّر تحديثٌ للعبة أو أنت أحد ملفاتها بعد التثبيت، نتركه كما هو ونخبرك باسمه. وهذه هي الملفات التي "
           "تركناها: {files}. لإرجاع اللعبة إلى أصلها تماماً افتح Steam واطلب «التحقق من سلامة ملفات اللعبة».")
CORRUPT_AR = ("وجدنا سجلّ تثبيت تالفاً لا نستطيع قراءته ({files}). أوقفنا التثبيت والإزالة للأمان. "
              "اضغط «فهمت» لنحفظه جانباً ونتابع؛ وبعدها يُنصح بطلب «التحقق من سلامة ملفات اللعبة» من Steam.")


def _files(paths) -> str:
    """File names for an Arabic sentence, each isolated so a Latin path never scrambles the line (FSI ... PDI)."""
    return "، ".join(f"⁨{x}⁩" for x in paths)


# ---------------------------------------------------------------- folders
def _dir(name: str) -> Path:
    p = home() / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def journal_path(gid: str) -> Path:
    return _dir("journals") / f"{gid}.json"


def backup_root(gid: str) -> Path:
    return home() / "backups" / gid


# ---------------------------------------------------------------- journals
STATES_PLAY = ("playing_english",)          # disabled for one English session; re-enabled after the game exits
STATES = ("installing", "installed", "removing", "disabling", "disabled", "enabling", "playing_english")


def stash_root(gid: str) -> Path:
    return home() / "stash" / gid


def versions_root(gid: str) -> Path:
    return home() / "versions" / gid


def _need_state(j: dict | None, want: str = "installed") -> dict:
    if j is None:
        raise LibraryError("التعريب غير مثبّت بواسطة هذا البرنامج.", "not_installed")
    if j["state"] == "disabled" and want != "disabled":
        raise LibraryError("التعريب معطَّل الآن. فعّله أولاً.", "disabled")
    if j["state"] != want:
        if want == "disabled":
            raise LibraryError("التعريب ليس معطَّلاً.", "not_disabled")
        raise LibraryError("عملية سابقة لم تكتمل لهذه اللعبة. أغلق البرنامج وافتحه من جديد ليكملها.", "unfinished")
    return j
def _valid_journal(j) -> bool:
    try:
        return (isinstance(j, dict) and j.get("format") == 1 and j.get("state") in STATES
                and isinstance(j.get("game_dir"), str) and isinstance(j.get("added"), dict)
                and isinstance(j.get("replaced"), dict) and isinstance(j.get("dirs"), list)
                and all(isinstance(v, str) for v in j["added"].values())
                and all(isinstance(v, dict) and {"backup", "sha256", "written"} <= set(v) for v in j["replaced"].values())
                and all(not path_form(r) for r in [*j["added"], *j["replaced"], *j["dirs"]]))
    except (TypeError, AttributeError):
        return False


def scan_journals() -> tuple[dict, list[str]]:
    """({id: journal}, [names of corrupt journal files])."""
    good, bad = {}, []
    for p in sorted(_dir("journals").glob("*.json")):
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            j = None
        if _valid_journal(j) and j.get("id") == p.stem:
            good[p.stem] = j
        else:
            bad.append(p.name)
    return good, bad


def corrupt_journals() -> list[str]:
    return scan_journals()[1]


def _refuse_if_blocked() -> None:
    bad = corrupt_journals()
    if bad:
        raise LibraryError(CORRUPT_AR.format(files=_files(bad)), "journal_corrupt", ",".join(bad))


def acknowledge_corrupt() -> list[str]:
    """Move every corrupt journal into corrupt/ (kept, never deleted). Returns the moved names."""
    with LOCK:
        moved = []
        dst = _dir("corrupt")
        for name in corrupt_journals():
            src = journal_path(Path(name).stem)
            target = dst / f"{name}.{time.strftime('%Y%m%d-%H%M%S')}"
            os.replace(src, target)
            moved.append(name)
        return moved


def load_journal(gid: str) -> dict | None:
    return scan_journals()[0].get(gid)


def _save(j: dict) -> None:
    j["time"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    write_json(journal_path(j["id"]), j)


def _fsync_copy(src: Path, dst: Path) -> None:
    with open(src, "rb") as a, open(dst, "wb") as b:
        shutil.copyfileobj(a, b, 1 << 20)
        b.flush()
        os.fsync(b.fileno())


# ---------------------------------------------------------------- antivirus: detect, never evade
AV_AR = ("يبدو أن برنامج الحماية حذف أو منع ملفاً من التعريب ({file}). قد يظن برنامج الحماية خطأً أن الملف فيروس. "
         "هذا طبيعي. يمكنك استرجاعه من سجل الحماية في «أمان Windows» ثم الضغط على «أعد المحاولة».")
RETRY_DELAYS = (0.5, 1.0, 2.0)               # a file locked by a scan: three more tries before failing
_sleep = time.sleep                          # patched in tests
WIN_SHARING = (32, 33)                       # ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION
WIN_VIRUS = 225                              # ERROR_VIRUS_INFECTED


def av_events_file() -> Path:
    return home() / "av-events.json"


def av_events() -> list[dict]:
    try:
        d = json.loads(av_events_file().read_text(encoding="utf-8"))
        return [x for x in d if isinstance(x, dict)] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _av(gid: str, rel: str, kind: str, detail: str = "", j: dict | None = None) -> LibraryError:
    """Record the event (file NAME only) and return the plain Arabic error for the card."""
    name = rel.rsplit("/", 1)[-1]
    ev = {"time": time.strftime("%Y-%m-%d %H:%M"), "id": gid, "file": name, "kind": kind}
    try:
        write_json(av_events_file(), (av_events() + [ev])[-50:])
    except OSError:
        pass
    if j is not None:
        j.setdefault("av_events", []).append(ev)
    log.warning("antivirus? %s %s: %s %s", gid, name, kind, detail[:200])
    return LibraryError(AV_AR.format(file=_files([name])), "antivirus", f"{kind}: {name}")


def _write_checked(src: Path, dst: Path, sha: str, gid: str, rel: str, j: dict | None = None) -> None:
    """temp copy, verify, replace, then check the file is still there with its sha256. A lock (a scan in progress) is
    retried 3 times, 0.5 / 1 / 2 s apart. A blocked or vanished file is an antivirus event."""
    tmp = dst.with_name(dst.name + TMP_SUFFIX)
    for delay in (*RETRY_DELAYS, None):
        try:
            _fsync_copy(src, tmp)
            if sha256_file(tmp) != sha:
                tmp.unlink(missing_ok=True)
                raise LibraryError("فشل التحقق من ملف بعد نسخه.", "verify", rel)
            os.replace(tmp, dst)
            break
        except LibraryError:
            raise
        except FileNotFoundError as e:
            _unlink_quiet(tmp)
            if not dst.parent.is_dir():
                raise
            raise (path_too_long(tmp, rel) or _av(gid, rel, "vanished", str(e), j)) from e
        except OSError as e:
            _unlink_quiet(tmp)
            long = path_too_long(tmp, rel)
            if long is not None and getattr(e, "winerror", None) in (3, 206):   # path not found / name too long
                raise long from e
            if getattr(e, "winerror", None) == WIN_VIRUS:
                raise _av(gid, rel, "blocked", str(e), j) from e
            locked = isinstance(e, PermissionError) or getattr(e, "winerror", None) in WIN_SHARING
            if not locked:
                raise
            if delay is None:
                raise _av(gid, rel, "locked", str(e), j) from e
            _sleep(delay)
    still_there(dst, sha, gid, rel, j)


def still_there(dst: Path, sha: str, gid: str, rel: str, j: dict | None = None) -> None:
    try:
        ok = dst.is_file() and sha256_file(dst) == sha
    except OSError:
        ok = False
    if not ok:
        raise _av(gid, rel, "vanished", "missing after write", j)


def _unlink_quiet(p: Path) -> None:
    try:
        p.unlink(missing_ok=True)
    except OSError:
        pass


def _space(path: Path) -> int:
    p = Path(path)
    while not p.exists() and p.parent != p:
        p = p.parent
    return shutil.disk_usage(p).free


def _need_space(path: Path, need: int) -> None:
    if _space(path) < need + SPACE_MARGIN:
        mb = (need + SPACE_MARGIN) >> 20
        raise LibraryError(f"لا توجد مساحة كافية على القرص ({path.anchor}). نحتاج نحو {mb} ميغابايت.", "no_space",
                           str(path))


# ---------------------------------------------------------------- where the game is
NO_BUILD_AR = "لا يمكن التحقق من نسخة اللعبة"


def paths_file() -> Path:
    return home() / "paths.json"


def chosen_paths() -> dict:
    try:
        d = json.loads(paths_file().read_text(encoding="utf-8"))
        return {k: v for k, v in d.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def detect_ok(game: dict, folder: Path) -> bool:
    """Every "detect" path exists in ``folder`` (a trailing / = a folder). No "detect": a folder cannot be checked."""
    det = game.get("detect") or []
    if not det:
        return False
    for x in det:
        p = Path(folder).joinpath(*x.rstrip("/").split("/"))
        if not (p.is_dir() if x.endswith("/") else p.exists()):   # no slash: a file or a folder (site catalog style)
            return False
    return True


def set_folder(game: dict, folder: str) -> dict:
    """The user's choice of the game folder (non-Steam installs): checked with "detect", saved in paths.json."""
    if game.get("install") != "copy":
        raise LibraryError("لا يمكن تثبيت هذا التعريب من المكتبة بعد.", "page_only")
    p = Path(str(folder or ""))
    if p.is_absolute() and stores.in_protected_store(p):   # Game Pass / Microsoft Store: the automatic detection's words
        raise LibraryError(stores.GAMEPASS_AR, "gamepass", str(p))
    if not p.is_absolute() or not p.is_dir() or is_reparse(p) or p.parent == p:
        raise LibraryError("هذا ليس مجلداً صالحاً للعبة.", "bad_folder", str(folder))
    if not detect_ok(game, p):
        raise LibraryError("هذا المجلد لا يبدو مجلد هذه اللعبة (لم نجد ملفاتها المعروفة). اختر المجلد الذي فيه "
                           "ملف تشغيل اللعبة.", "detect_failed", str(p))
    with LOCK:
        d = chosen_paths()
        d[game["id"]] = str(p)
        write_json(paths_file(), d)
    return {"ok": True, "folder": str(p)}


def locate(game: dict) -> dict | None:
    """{dir, buildid, source: steam|manual} or None. Steam first; then the folder the user chose (re-checked)."""
    if game.get("store") == "steam" and game.get("appid"):
        f = steam.find_game(game["appid"])
        if f:
            return {"dir": Path(f["dir"]), "buildid": f["buildid"], "source": "steam"}
    if kind(game) in catalog.ONECLICK_KINDS:           # Steam copies only (the build / mods folder of that copy)
        return None
    f = stores.find(game)
    if f:
        return {"dir": f["dir"], "buildid": "", "source": f["source"]}
    c = chosen_paths().get(game["id"])
    if c and Path(c).is_dir() and not is_reparse(Path(c)) and not stores.in_protected_store(c) and detect_ok(game, Path(c)):
        return {"dir": Path(c), "buildid": "", "source": "manual"}
    return None


def _check_steam(j_or_loc: dict) -> bool:
    return j_or_loc.get("source", "steam") == "steam"


def _play_dir(j: dict) -> Path:
    """The game's own folder, for the process checks: the journal's root, except for a mod (its root is the game's
    settings folder; the game folder is kept as ``play_dir``)."""
    return Path(j.get("play_dir") or j["game_dir"])


# ---------------------------------------------------------------- one-click kinds (catalog "oneclick", 1.3.2)
ONE_AR = "هذا متاح للتعريبات التي تُنسخ ملفاتها فقط."
FIRST_RUN_AR = ("لم نجد مجلد إعدادات اللعبة بعد. شغّل اللعبة من Steam مرة واحدة ثم أغلقها (هذا يصنع مجلد إعداداتها)، "
                "ثم عد إلى هنا.")
MOD_THERE_AR = ("في مجلد الإضافات الخاص باللعبة مجلد باسم {folder} لم نضعه نحن (ربما ثبّتّه بيدك). احذفه بنفسك من "
                "{path} ثم أعد الفحص، أو اتركه كما هو.")
WRONG_BUILD_AR = ("نسخة اللعبة عندك لا تطابق النسخة التي صُنع لها هذا التعريب (Steam build {build})، فلم نغيّر شيئاً. "
                  "إن كان في اللعبة تعريب قديم أو تعديل: في Steam اختر خصائص ← الملفات المثبّتة ← التحقق من سلامة "
                  "ملفات اللعبة، ثم أعد المحاولة. وإن حدّث المطوّر اللعبة فانتظر نسخة جديدة من التعريب.")
BUILT_THERE_AR = ("التعريب مثبّت في اللعبة بمثبّته الخاص (لا بهذا البرنامج). لإزالته شغّل ذلك المثبّت مرة أخرى، أو في "
                  "Steam اختر خصائص ← الملفات المثبّتة ← التحقق من سلامة ملفات اللعبة.")
BUILT_AR = "تم تثبيت التعريب: بنينا ملف اللغة من نسختك وحفظنا نسخة احتياطية من الملف الأصلي."
MOD_DONE_AR = "وضعنا الإضافة في مجلد الإضافات الخاص باللعبة. بقيت خطوة واحدة داخل اللعبة لتظهر العربية."
BAD_PATCH_AR = "ملف التعريب لا يطابق ما يذكره الفهرس، فرفضناه ولم نغيّر شيئاً."


def kind(game: dict) -> str:
    return str(game.get("install") or "")


def mods_base() -> Path:
    """%LOCALAPPDATA% for the games' own per-user mods folders. ``ARRABHA_LIBRARY_MODS_BASE`` replaces it (tests and
    real checks on a copy: never the player's own folder). Read at call time."""
    env = os.environ.get("ARRABHA_LIBRARY_MODS_BASE")
    return Path(env or os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local"))


def mod_root(game: dict) -> tuple[Path, str]:
    """(the game's settings folder, the mods folder's name) for a mod entry: only a folder the app knows by name
    (catalog.KNOWN_MODS_DIRS), never one the catalog makes up. The journal's root is the settings folder, so a mods
    folder we had to create is ours to remove again."""
    parts = catalog.KNOWN_MODS_DIRS[game["oneclick"]["mods_dir"]]
    return mods_base().joinpath(*parts[:-1]), parts[-1]


_SHA_CACHE: dict[tuple[str, int, int], str] = {}


def _cached_sha(p: Path) -> str:
    """sha256 of a (large) game file, remembered by path, size and time: the card states do not re-read it."""
    st = p.stat()
    key = (str(p), st.st_size, st.st_mtime_ns)
    if key not in _SHA_CACHE:
        if len(_SHA_CACHE) > 64:
            _SHA_CACHE.clear()
        _SHA_CACHE[key] = sha256_file(p)
    return _SHA_CACHE[key]


def _one_status(game: dict, loc: dict, base: dict) -> dict:
    """The state of a mod / build entry not installed by this app (read only)."""
    oc = game["oneclick"]
    if kind(game) == "mod":
        root, mods = mod_root(game)
        if not root.is_dir() or is_reparse(root):
            return {**base, "state": "first_run", "message_ar": FIRST_RUN_AR}
        there = root / mods / oc["folder"]
        if there.exists():
            return {**base, "state": "elsewhere",
                    "message_ar": MOD_THERE_AR.format(folder=_files([oc["folder"]]), path=_files([str(root / mods)]))}
        if build_match(game, loc) is False:
            return {**base, "state": "build_differs", "game_build": loc["buildid"],
                    "catalog_build": "، ".join(game.get("tested_builds") or [game.get("build_id", "")])}
        return {**base, "state": "ready"}
    pck = Path(loc["dir"]) / oc["target"]
    wrong = {**base, "state": "wrong_build", "message_ar": WRONG_BUILD_AR.format(build=game.get("build_id", ""))}
    try:
        if not pck.is_file() or is_reparse(pck):
            return wrong
        size = pck.stat().st_size
        if size == oc["to_size"] and _cached_sha(pck) == oc["to_sha256"]:
            return {**base, "state": "elsewhere", "message_ar": BUILT_THERE_AR}
    except OSError:
        return wrong
    if size != oc["from_size"]:
        return wrong
    return {**base, "state": "ready"}                    # its sha256 is checked by the precheck and the install


def _refuse_one(game_or_j: dict, what: str = "") -> None:
    if (game_or_j.get("install") or "copy") in catalog.ONECLICK_KINDS:
        raise LibraryError(what or ONE_AR, "not_for_kind")


# ---------------------------------------------------------------- state for the page
def build_match(game: dict, loc: dict | None) -> bool | None:
    """True / False when the game's build can be compared with the catalog ("tested_builds" when given, else
    "build_id"); None when it cannot (no appmanifest, no build in the catalog)."""
    if not loc or loc.get("source") != "steam" or not loc.get("buildid"):
        return None
    tb = game.get("tested_builds") or []
    if tb:
        return loc["buildid"] in tb
    if game.get("build_id"):
        return loc["buildid"] == game["build_id"]
    return None


def hand_installed(game: dict, loc: dict | None) -> bool:
    """Every catalog "removal.delete" file is already in the game folder, and no journal of ours."""
    dl = (game.get("removal") or {}).get("delete") or []
    if not loc or not dl or kind(game) in catalog.ONECLICK_KINDS:
        return False
    try:
        return all(safe_dst(Path(loc["dir"]), r).is_file() for r in dl)
    except LibraryError:
        return False


OTHER_MODS_AR = "في مجلد اللعبة تعديلات أخرى ({dirs}). أزلها أولاً أو تحقّق من سلامة ملفات اللعبة في Steam، ثم أعد المحاولة."


def other_mods(game: dict, loc: dict | None) -> list[str]:
    """Top-level folders the translation brings (removal.dirs without '/', e.g. BepInEx, dotnet) that are already in
    the game folder while we have no journal and it is not this translation installed by hand: someone else's mods."""
    if not loc or load_journal(game["id"]) is not None or hand_installed(game, loc) or \
            kind(game) in catalog.ONECLICK_KINDS:
        return []
    root = Path(loc["dir"])
    out = []
    for d in (game.get("removal") or {}).get("dirs", []):
        if "/" not in d:
            try:
                if safe_dst(root, d).exists():
                    out.append(d)
            except LibraryError:
                pass
    for name in LOADERS:                        # other mod loaders / proxy dlls / doorstop: not ours (no journal)
        try:
            if name not in out and (root / name).exists():
                out.append(name)
        except OSError:
            pass
    return out


LOADERS = ("BepInEx", "MelonLoader", "winhttp.dll", "version.dll", "dinput8.dll", "doorstop_config.ini",
           ".doorstop_version")


def previous_version(gid: str, current: str) -> dict | None:
    """The kept zip of the previous translation version: {version, path, meta} or None."""
    root = versions_root(gid)
    for m in sorted(root.glob("*.json")) if root.is_dir() else []:
        try:
            meta = json.loads(m.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        z = m.with_suffix(".zip")
        if isinstance(meta, dict) and meta.get("version") != current and z.is_file():
            return {"version": meta.get("version", ""), "path": z, "meta": meta}
    return None


def status(game: dict) -> dict:
    """{state, ...} for one catalog entry. Read only."""
    if game["install"] == "page":
        return {"state": "page"}
    j = load_journal(game["id"])
    loc = locate(game)
    base = {"source": loc["source"] if loc else "", "can_play": bool(loc and loc["source"] == "steam")}
    if kind(game) in catalog.ONECLICK_KINDS:
        base["oneclick"] = kind(game)             # the page offers install, remove, check and update only
    if loc:
        m = build_match(game, loc)
        if game.get("tested_builds"):
            base["compat"] = {True: "ok", False: "untested", None: "unknown"}[m]
            base["compat_ar"] = COMPAT_AR[m]
        if loc["source"] == "manual":
            base["build_note_ar"] = NO_BUILD_AR
    if j is not None:
        if j["state"] in ("disabled", "playing_english"):
            return {**base, "state": j["state"], "installed_version": j.get("version", "")}
        if j["state"] != "installed":
            return {**base, "state": "unfinished"}
        out = {**base, "state": "installed", "installed_version": j.get("version", ""), "kind": j.get("kind", "")}
        prev = previous_version(game["id"], j.get("version", ""))
        if prev:
            out["previous_version"] = prev["version"]
        if loc and j.get("build_id") and loc["buildid"] and loc["buildid"] != j["build_id"]:
            out.update(state="game_updated", message_ar=UPDATED_AR)
        else:
            try:
                v = verify(game["id"], quick=True)
            except (OSError, LibraryError):
                v = None
            if v and (v["reverted"] or v["missing"]):
                out.update(state="reverted", message_ar=REVERTED_AR)
            elif v and not v["ok"]:
                out.update(check_ar=v["message_ar"])
        republished = bool(j.get("zip_sha256") and game.get("sha256") and j["zip_sha256"] != game["sha256"])
        if j.get("version") != game.get("version") or republished:
            out["update_available"] = True
            if loc and build_match(game, loc) is False:
                out.update(update_build_differs=True, game_build=loc["buildid"],
                           catalog_build="، ".join(game.get("tested_builds") or [game.get("build_id", "")]))
        return out
    if kind(game) in catalog.ONECLICK_KINDS:
        if not loc or loc["source"] != "steam":
            return {**base, "state": "no_game", "can_choose": False}
        return _one_status(game, loc, base)
    if not loc:
        out = {**base, "state": "no_game", "can_choose": bool(game.get("detect"))}
        try:
            gp = stores.gamepass_dir(game)
        except OSError:
            gp = ""
        if gp:                                # a Game Pass / Microsoft Store copy: said, never installed into
            out.update(stores.gamepass_info(game, gp))
        return out
    if hand_installed(game, loc):
        return {**base, "state": "hand_installed", "message_ar": HAND_AR}
    mods = other_mods(game, loc)
    if mods:
        return {**base, "state": "other_mods", "message_ar": OTHER_MODS_AR.format(dirs="، ".join(mods))}
    if build_match(game, loc) is False:
        return {**base, "state": "build_differs", "game_build": loc["buildid"],
                "catalog_build": "، ".join(game.get("tested_builds") or [game.get("build_id", "")])}
    return {**base, "state": "ready"}


# ---------------------------------------------------------------- install
def _obtain_zip(game: dict, patched: bool = True) -> Path:
    """The verified zip: rebuilt from a kept version + a patch when the catalog offers one (``patched``), else the
    whole zip (a local file, or downloaded with its mirrors)."""
    cap = game["size"] + SIZE_MARGIN
    jobs.step("download")
    built = _try_patch(game) if patched else None
    if built is not None:
        return built
    local = game.get("zip_local")
    if local:
        p = Path(local)
        if not p.is_file():
            raise LibraryError("ملف التعريب غير موجود.", "missing_zip", local)
        if p.stat().st_size > cap:
            raise LibraryError(net.BIG_AR, "too_big", str(p.stat().st_size))
        if sha256_file(p) != (game.get("file_sha256") or game["sha256"]):    # a kept rebuilt zip: its own file sum
            raise LibraryError("ملف التعريب لا يطابق البصمة (sha256) في الفهرس، فرفضناه ولم نغيّر شيئاً.", "sha256")
        jobs.progress(p.stat().st_size, p.stat().st_size)
        return p
    if not net.allowed_url(game.get("zip_url", "")):
        raise LibraryError(net.HOST_AR, "host", str(game.get("zip_url"))[:200])
    dl = _dir("downloads")
    _need_space(dl, cap * 2)
    urls = [game["zip_url"]] + [u for u in game.get("mirrors") or [] if net.allowed_url(u)]
    for n, url in enumerate(urls):
        try:
            return net.fetch_file(url, dl / f"{game['id']}.zip", cap, game["sha256"])
        except LibraryError as e:
            # a mirror is tried only when this host could not be reached / answered with an error; a file that
            # does not match its sha256 (or a cancel) is never "fixed" by downloading it elsewhere
            if e.code not in ("network", "http") or n == len(urls) - 1:
                raise
            log.warning("download of %s from %s failed (%s): trying mirror %d", game["id"], url, e.code, n + 1)
            jobs.note(MIRROR_AR)
    raise LibraryError("تعذّر التنزيل.", "network")


MIRROR_AR = "تعذّر التنزيل من الرابط الأول، نجرب رابطاً احتياطياً…"


def _kept_by_sha(gid: str) -> dict[str, tuple[Path, str]]:
    """The kept zips of this game: {catalog sha256: (zip, the file's own sha256)}."""
    out = {}
    root = versions_root(gid)
    for m in sorted(root.glob("*.json")) if root.is_dir() else []:
        try:
            meta = json.loads(m.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        z = m.with_suffix(".zip")
        if isinstance(meta, dict) and isinstance(meta.get("sha256"), str) and z.is_file():
            out[meta["sha256"]] = (z, meta.get("file_sha256") or meta["sha256"])
    return out


def _try_patch(game: dict) -> Path | None:
    """Only the changed files (catalog ``patches``) when the version a patch starts from is kept here; the new zip is
    rebuilt and every file checked (arrabha_library/patch.py). None = download the whole zip as usual."""
    from . import patch
    kept = _kept_by_sha(game["id"]) if game.get("patches") else {}
    for p in game.get("patches") or []:
        k = kept.get(p["from_sha256"])
        if k is None:
            continue
        dl = _dir("downloads")
        try:
            if sha256_file(k[0]) != k[1]:
                continue
            _need_space(dl, p["size"] + 2 * game["size"])
            if p.get("local"):
                src = Path(p["local"])
                if sha256_file(src) != p["sha256"]:
                    raise LibraryError("patch sha256", "sha256")
            else:
                src = net.fetch_file(p["url"], dl / f"{game['id']}.patch.zip", p["size"] + SIZE_MARGIN, p["sha256"])
            out = patch.build(k[0], src, dl / f"{game['id']}.built.zip")
            if not p.get("local"):
                src.unlink(missing_ok=True)
            jobs.note(PATCH_AR.format(got=_mb(p["size"]), full=_mb(game["size"])))
            log.info("%s: rebuilt from a kept version + a %d-byte patch", game["id"], p["size"])
            return out
        except LibraryError as e:
            if e.code in ("cancelled", "no_space"):
                raise
            log.warning("patch for %s not used (%s: %s): the whole zip instead", game["id"], e.code, e.detail)
        except OSError as e:
            log.warning("patch for %s not used (%s): the whole zip instead", game["id"], e)
    return None


PATCH_AR = "نزّلنا التغييرات فقط ({got} بدل {full})، وتحققنا من كل ملف."


def _mb(n: int) -> str:
    return f"{n / 1048576:.1f} ميغابايت" if n < 10 << 20 else f"{n // 1048576} ميغابايت"


def _parents(rel: str) -> list[str]:
    parts = rel.split("/")[:-1]
    return ["/".join(parts[:k]) for k in range(1, len(parts) + 1)]


def install(game: dict, confirm_build: bool = False) -> dict:
    with LOCK:
        return _install(game, confirm_build)


def _declared_only(game: dict, members) -> None:
    declared = {x.lower() for x in game["removal"]["delete"] + game["removal"]["restore"]}
    extra = sorted(r for r in members if r.lower() not in declared)
    if extra:
        raise LibraryError("ملف التعريب يحوي ملفات غير مذكورة في الفهرس، فرفضناه.", "undeclared", ",".join(extra[:20]))


def _precheck_zip(game: dict, zpath: Path) -> None:
    """The verified zip's own checks, read only (nothing extracted): the zip safety rules, every file declared, the
    file types and the pinned loader files (1.3.3). An update runs them before the installed version is removed."""
    import zlib
    if kind(game) == "build":
        check_file_types("build", [game["oneclick"]["target"]])
        _read_patch(game, zpath)
        return
    try:
        with zipfile.ZipFile(zpath) as zf:
            members = zip_members(zf, zpath.stat().st_size)
            _declared_only(game, members)
            check_file_types(kind(game), members)
            check_loader(kind(game), zip_sums(zf, members, kind(game)))
    except (zipfile.BadZipFile, zlib.error, EOFError) as e:
        raise LibraryError("ملف التعريب تالف.", "bad_zip", str(e)) from e


def _extract(game: dict, with_zip: bool = False):
    """Obtain + verify the zip, check every member, extract into staging/<id>; returns (staging, {rel: sha256})."""
    import zlib
    zpath = _obtain_zip(game)
    jobs.step("verify")
    staging = _dir("staging") / game["id"]
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        with zipfile.ZipFile(zpath) as zf:
            members = zip_members(zf, zpath.stat().st_size)
            _declared_only(game, members)
            check_file_types(kind(game), members)           # 1.3.3: no program, code only where the kind needs it
            _need_space(staging, sum(i.file_size for i in members.values()))
            written = {}
            for rel, info in members.items():
                dst = staging.joinpath(*rel.split("/"))
                try:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info) as a, open(dst, "wb") as b:
                        shutil.copyfileobj(a, b, 1 << 20)
                    written[rel] = sha256_file(dst)
                except OSError as e:
                    long = path_too_long(dst, rel)
                    if long is not None and (isinstance(e, FileNotFoundError) or getattr(e, "winerror", None) in (3, 206)):
                        raise long from e                      # Windows' length limit, not an antivirus
                    if getattr(e, "winerror", None) == WIN_VIRUS or isinstance(e, (PermissionError, FileNotFoundError)):
                        raise _av(game["id"], rel, "blocked", str(e)) from e
                    raise
            check_loader(kind(game), written)               # 1.3.3: the loader files are the official ones (bytes)
    except (zipfile.BadZipFile, zlib.error, EOFError) as e:      # a broken deflate stream is not a BadZipFile
        shutil.rmtree(staging, ignore_errors=True)
        raise LibraryError("ملف التعريب تالف.", "bad_zip", str(e)) from e
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return (staging, written, zpath) if with_zip else (staging, written)


def _install(game: dict, confirm_build: bool) -> dict:
    _refuse_if_blocked()
    if kind(game) == "build":
        return _install_build(game)
    if kind(game) not in ("copy", "mod"):
        raise LibraryError("لا يمكن تثبيت هذا التعريب من المكتبة بعد.", "page_only")
    gid = game["id"]
    j = load_journal(gid)
    if j is not None:
        if j["state"] in ("installed", "disabled"):
            raise LibraryError("التعريب مثبّت مسبقاً. أزله أولاً إن أردت إعادة تثبيته.", "already_installed")
        raise LibraryError("عملية سابقة لم تكتمل لهذه اللعبة. أعد تشغيل البرنامج ليكملها أولاً.", "unfinished")
    loc = locate(game)
    if not loc:
        raise LibraryError("لم نجد هذه اللعبة على هذا الحاسوب. حدّد مجلدها أولاً.", "no_game")
    if build_match(game, loc) is False and not confirm_build:
        raise LibraryError("نسخة اللعبة عندك تختلف عن النسخة التي جُرّب عليها التعريب. "
                           "إن أردت المتابعة فأكّد ذلك أولاً.", "build_mismatch",
                           f"game {loc['buildid']} catalog {game.get('tested_builds') or game.get('build_id')}")
    mods = other_mods(game, loc)
    if mods:
        raise LibraryError(OTHER_MODS_AR.format(dirs="، ".join(mods)), "other_mods", ",".join(mods))
    play_dir = Path(loc["dir"])                 # the game itself: the process checks
    game_dir, prefix = play_dir, ""             # where the files go (the journal's root)
    if kind(game) == "mod":
        if loc["source"] != "steam":
            raise LibraryError("لم نجد هذه اللعبة في Steam على هذا الحاسوب.", "no_game")
        st = _one_status(game, loc, {})
        if st["state"] in ("first_run", "elsewhere"):
            raise LibraryError(st["message_ar"], st["state"])
        game_dir, mods_name = mod_root(game)
        prefix = mods_name + "/"
    steam.refuse_if_running(play_dir, _check_steam(loc))
    staging, staged, zpath = _extract(game, with_zip=True)
    written = {prefix + rel: sha for rel, sha in staged.items()}   # mod: "<folder>/..." goes to "mods/<folder>/..."

    try:
        # plan: what is on disk NOW decides added vs replaced (a file we do not own is always backed up)
        added, replaced, dirs = {}, {}, []
        for rel in written:
            for d in _parents(rel):
                p = safe_dst(game_dir, d)
                if p.exists() and not p.is_dir():
                    raise LibraryError("في مجلد اللعبة ملف بدل مجلد يحتاجه التعريب، فلم نغيّر شيئاً.", "conflict", d)
                if not p.exists() and d not in dirs:
                    dirs.append(d)
            dst = safe_dst(game_dir, rel)
            if dst.is_dir():
                raise LibraryError("في مجلد اللعبة مجلد بدل ملف يحتاجه التعريب، فلم نغيّر شيئاً.", "conflict", rel)
            if dst.exists():
                replaced[rel] = {"sha256": sha256_file(dst), "written": written[rel]}
            else:
                added[rel] = written[rel]
        broot = backup_root(gid)
        if broot.exists():                     # left by an acknowledged corrupt journal: keep it aside, never delete
            os.replace(broot, broot.with_name(f"{gid}.old-{time.strftime('%Y%m%d-%H%M%S')}"))
        need_backup = sum(safe_dst(game_dir, r).stat().st_size for r in replaced)
        _need_space(game_dir, sum((staging / r[len(prefix):]).stat().st_size for r in written))
        _need_space(home(), need_backup)
        steam.refuse_if_running(play_dir, _check_steam(loc))      # again: the download may have taken minutes
        jobs.step("backup")
        # 1) backups, each verified
        for rel, rec in replaced.items():
            b = broot.joinpath(*rel.split("/"))
            b.parent.mkdir(parents=True, exist_ok=True)
            _fsync_copy(safe_dst(game_dir, rel), b)
            if sha256_file(b) != rec["sha256"]:
                raise LibraryError("تعذّر حفظ نسخة احتياطية سليمة، فلم نغيّر شيئاً.", "backup", rel)
            rec["backup"] = str(b)
        # 2) the journal, durable, before the first change in the game folder
        j = {"format": 1, "id": gid, "state": "installing", "game_dir": str(game_dir), "appid": game.get("appid", ""),
             "source": loc["source"], "build_id": loc["buildid"], "catalog_build_id": game["build_id"], "version": game.get("version", ""),
             "zip_sha256": game["sha256"], "kind": "installed", "added": added, "replaced": replaced, "dirs": dirs,
             "name_ar": game.get("name_ar", ""), "name_en": game.get("name_en", ""), "rate_prompt": 1}
        if kind(game) == "mod":
            j.update(install="mod", play_dir=str(play_dir))
        _save(j)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        if not journal_path(gid).exists():
            shutil.rmtree(backup_root(gid), ignore_errors=True)
        raise

    # 3) the writes
    jobs.step("install")
    try:
        for d in dirs:
            p = safe_dst(game_dir, d)
            if not p.exists():
                p.mkdir()
        for n, rel in enumerate(written, 1):
            _write_checked(staging.joinpath(*rel[len(prefix):].split("/")), safe_dst(game_dir, rel), written[rel],
                           gid, rel, j)
            if _after_file:
                _after_file(n)
        for rel, sha in written.items():           # once more at the end: a scanner may remove a file a bit later
            still_there(safe_dst(game_dir, rel), sha, gid, rel, j)
    except Exception as e:  # noqa: BLE001 - an ordinary failure: undo now (a crash is undone at the next start)
        if j.get("av_events"):
            _save(j)
        res = rollback(j)
        shutil.rmtree(staging, ignore_errors=True)
        if isinstance(e, LibraryError):
            e.ar += " أرجعنا اللعبة إلى ما كانت عليه." if res["ok"] else " " + res["message_ar"]
            raise
        why = "تعذّر نسخ ملفات التعريب (قد يكون ملف مقفلاً). "
        raise LibraryError(why + ("أرجعنا اللعبة إلى ما كانت عليه." if res["ok"] else res["message_ar"]),
                           "write", f"{type(e).__name__}: {e}") from e
    j["state"] = "installed"
    _save(j)
    shutil.rmtree(staging, ignore_errors=True)
    if kind(game) == "copy":
        try:
            _keep_version(game, zpath)
        except OSError as e:                    # a courtesy for «ارجع للنسخة السابقة»; never fails the install
            log.warning("could not keep the zip of %s %s: %s", gid, game.get("version"), e)
    if not game.get("zip_local"):
        (home() / "downloads" / f"{gid}.zip").unlink(missing_ok=True)
    if kind(game) == "mod":
        return {"ok": True, "added": len(added), "replaced": len(replaced), "message_ar": MOD_DONE_AR}
    return {"ok": True, "added": len(added), "replaced": len(replaced),
            "message_ar": "تم تثبيت التعريب. شغّل اللعبة من Steam كالمعتاد." if loc["source"] == "steam" else
            "تم تثبيت التعريب. شغّل اللعبة كالمعتاد."}


def _read_patch(game: dict, zpath: Path) -> pckbuild.Patch:
    """The verified zip's patch (the only file used from it; nothing in it is ever run), checked against the catalog."""
    oc = game["oneclick"]
    try:
        with zipfile.ZipFile(zpath) as zf:
            members = zip_members(zf, zpath.stat().st_size)
            extra = sorted(r for r in members if r != oc["patch"] and not r.upper().endswith("LICENSE.TXT"))
            if extra or oc["patch"] not in members:
                raise LibraryError("ملف التعريب يحوي ملفات غير مذكورة في الفهرس، فرفضناه.", "undeclared",
                                   ",".join(extra[:20]) or "no patch")
            if members[oc["patch"]].file_size > pckbuild.MAX_PLAIN:
                raise LibraryError(BAD_PATCH_AR, "bad_patch", "patch too large")
            raw = zf.read(members[oc["patch"]])
        p = pckbuild.load(raw)
    except (zipfile.BadZipFile, EOFError, OSError, ValueError) as e:
        if isinstance(e, LibraryError):
            raise
        raise LibraryError("ملف التعريب تالف.", "bad_zip", str(e)) from e
    if (p.orig_sha, p.orig_size, p.target_sha, p.target_size) != (
            oc["from_sha256"], oc["from_size"], oc["to_sha256"], oc["to_size"]):
        raise LibraryError(BAD_PATCH_AR, "bad_patch", "patch header differs from the catalog")
    return p


def _install_build(game: dict) -> dict:
    """«ثبّت التعريب» for a build entry: what the published installer does, in the app. The game file must be exactly
    the one the patch was made from (from_sha256): anything else is refused before any write, with no "install
    anyway". The new file is built in memory and checked (to_sha256); then, like any install: the original backed up
    and checked, the journal written, the file replaced through a checked temp copy, rolled back on any failure."""
    gid, oc = game["id"], game["oneclick"]
    check_file_types("build", [oc["target"]])          # 1.3.3: the one file written must not be a program
    if load_journal(gid) is not None:
        raise LibraryError("التعريب مثبّت مسبقاً. أزله أولاً إن أردت إعادة تثبيته.", "already_installed")
    loc = locate(game)
    if not loc or loc["source"] != "steam":
        raise LibraryError("لم نجد هذه اللعبة في Steam على هذا الحاسوب.", "no_game")
    game_dir, rel = Path(loc["dir"]), oc["target"]
    wrong = LibraryError(WRONG_BUILD_AR.format(build=game.get("build_id", "")), "wrong_build")
    pck = safe_dst(game_dir, rel)
    if not pck.is_file() or pck.stat().st_size not in (oc["from_size"], oc["to_size"]):
        raise wrong
    steam.refuse_if_running(game_dir, _check_steam(loc))
    jobs.step("verify")
    cur = sha256_file(pck)
    if cur == oc["to_sha256"]:
        raise LibraryError(BUILT_THERE_AR, "elsewhere")
    if cur != oc["from_sha256"]:
        raise wrong
    zpath = _obtain_zip(game)                          # sha256-checked, allowed hosts only
    jobs.step("verify")
    patch = _read_patch(game, zpath)
    staging = _dir("staging") / gid
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        _need_space(staging, oc["to_size"] + oc["from_size"])
        _need_space(game_dir, oc["to_size"])
        orig = pck.read_bytes()
        try:
            built = pckbuild.build(orig, patch, lambda d, n: jobs.progress(d, n))
        except (pckbuild.PatchError, zstd.ZstdError) as e:   # the file changed meanwhile, or a decoding fault
            log.warning("build of %s refused: %s", gid, e)
            raise wrong from e
        del orig
        new = staging / pck.name
        with open(new, "wb") as f:
            f.write(built)
            f.flush()
            os.fsync(f.fileno())
        del built
        if sha256_file(new) != oc["to_sha256"]:
            raise LibraryError("فشل التحقق من ملف بعد نسخه.", "verify", rel)
        steam.refuse_if_running(game_dir, _check_steam(loc))  # again: building took a while
        jobs.step("backup")
        broot = backup_root(gid)
        if broot.exists():                     # left by an acknowledged corrupt journal: keep it aside, never delete
            os.replace(broot, broot.with_name(f"{gid}.old-{time.strftime('%Y%m%d-%H%M%S')}"))
        _need_space(home(), oc["from_size"])
        b = broot.joinpath(*rel.split("/"))
        b.parent.mkdir(parents=True, exist_ok=True)
        _fsync_copy(pck, b)
        if sha256_file(b) != oc["from_sha256"]:
            raise LibraryError("تعذّر حفظ نسخة احتياطية سليمة، فلم نغيّر شيئاً.", "backup", rel)
        j = {"format": 1, "id": gid, "state": "installing", "game_dir": str(game_dir), "appid": game.get("appid", ""),
             "source": loc["source"], "build_id": loc["buildid"], "catalog_build_id": game["build_id"],
             "version": game.get("version", ""), "zip_sha256": game["sha256"], "kind": "installed", "install": "build",
             "added": {}, "replaced": {rel: {"sha256": oc["from_sha256"], "written": oc["to_sha256"], "backup": str(b)}},
             "dirs": [], "name_ar": game.get("name_ar", ""), "name_en": game.get("name_en", ""), "rate_prompt": 1}
        _save(j)                                        # durable, before the game folder is touched
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        if not journal_path(gid).exists():
            shutil.rmtree(backup_root(gid), ignore_errors=True)
        raise
    jobs.step("install")
    try:
        _write_checked(new, pck, oc["to_sha256"], gid, rel, j)
        if _after_file:
            _after_file(1)
        still_there(pck, oc["to_sha256"], gid, rel, j)
    except Exception as e:  # noqa: BLE001 - an ordinary failure: undo now (a crash is undone at the next start)
        if j.get("av_events"):
            _save(j)
        res = rollback(j)
        shutil.rmtree(staging, ignore_errors=True)
        if isinstance(e, LibraryError):
            e.ar += " أرجعنا اللعبة إلى ما كانت عليه." if res["ok"] else " " + res["message_ar"]
            raise
        raise LibraryError("تعذّر كتابة ملف التعريب (قد يكون مقفلاً). " + (
            "أرجعنا اللعبة إلى ما كانت عليه." if res["ok"] else res["message_ar"]), "write", f"{type(e).__name__}: {e}") from e
    j["state"] = "installed"
    _save(j)
    shutil.rmtree(staging, ignore_errors=True)
    if not game.get("zip_local"):
        (home() / "downloads" / f"{gid}.zip").unlink(missing_ok=True)
    return {"ok": True, "added": 0, "replaced": 1, "message_ar": BUILT_AR}


# ---------------------------------------------------------------- undo (rollback of an install, or a removal)
def _needs_restore(game_dir: Path, rel: str, rec: dict) -> bool:
    """A replaced file is put back when it is ours (or missing); left when it is the original or someone changed it."""
    if rec.get("unknown"):                      # an adopted translation: the original was never ours to keep
        return False
    dst = safe_dst(game_dir, rel)
    if not dst.exists():
        return True
    cur = sha256_file(dst)
    return cur == rec["written"] and cur != rec["sha256"]


def preflight_backups(j: dict) -> list[str]:
    """Relative paths whose needed backup is missing or damaged (empty = every needed backup is sound)."""
    game_dir = Path(j["game_dir"])
    bad = []
    for rel, rec in j["replaced"].items():
        if not _needs_restore(game_dir, rel, rec):
            continue
        b = Path(rec.get("backup", ""))
        try:
            ok = b.is_file() and sha256_file(b) == rec["sha256"]
        except OSError:
            ok = False
        if not ok:
            bad.append(rel)
    return bad


def _undo(j: dict) -> dict:
    """Delete our added files (only if unchanged), put back replaced files, remove our empty folders. Never raises
    for one file: {ok, kept, failed}."""
    game_dir = Path(j["game_dir"])
    kept, failed, unknown = [], [], []
    for rel in list(j["added"]) + list(j["replaced"]):
        try:
            d = safe_dst(game_dir, rel)
            d.with_name(d.name + TMP_SUFFIX).unlink(missing_ok=True)
        except (OSError, LibraryError):
            pass
    for rel, sha in j["added"].items():
        try:
            dst = safe_dst(game_dir, rel)
            if not dst.exists():
                continue
            if sha256_file(dst) == sha:
                dst.unlink()
            else:
                kept.append(rel)
        except (OSError, LibraryError) as e:
            log.warning("undo: could not delete %s: %s", rel, e)
            failed.append(rel)
    for rel, rec in j["replaced"].items():
        if rec.get("unknown"):
            unknown.append(rel)
            continue
        try:
            dst = safe_dst(game_dir, rel)
            if dst.exists():
                cur = sha256_file(dst)
                if cur == rec["sha256"]:
                    continue
                if cur != rec["written"]:
                    kept.append(rel)
                    continue
            b = Path(rec["backup"])
            if sha256_file(b) != rec["sha256"]:
                failed.append(rel)
                continue
            tmp = dst.with_name(dst.name + TMP_SUFFIX)
            _fsync_copy(b, tmp)
            if sha256_file(tmp) != rec["sha256"]:
                tmp.unlink(missing_ok=True)
                failed.append(rel)
                continue
            os.replace(tmp, dst)
        except (OSError, LibraryError) as e:
            log.warning("undo: could not restore %s: %s", rel, e)
            failed.append(rel)
    for d in sorted(j["dirs"], key=lambda x: x.count("/"), reverse=True):
        try:
            p = safe_dst(game_dir, d)
            if p.is_dir() and not any(p.iterdir()):
                p.rmdir()
        except (OSError, LibraryError):
            pass
    return {"ok": not failed, "kept": kept, "failed": failed, "unknown": unknown}


def _finish(j: dict, res: dict) -> dict:
    if res["failed"]:
        _save(j)                                       # keep the journal and the backups: try again later
        res["message_ar"] = ("تعذّر إرجاع بعض الملفات ({files}). أبقينا السجلّ والنسخ الاحتياطية؛ "
                             "أغلق اللعبة وSteam ثم حاول مرة أخرى.").format(files=_files(res["failed"][:10]))
        return res
    journal_path(j["id"]).unlink(missing_ok=True)
    shutil.rmtree(backup_root(j["id"]), ignore_errors=True)
    shutil.rmtree(stash_root(j["id"]), ignore_errors=True)
    res["message_ar"] = KEPT_AR.format(files=_files(res["kept"][:20])) if res["kept"] else ""
    if res.get("unknown"):
        res["message_ar"] = (res["message_ar"] + " " + UNKNOWN_AR.format(files=_files(res["unknown"][:20]))).strip()
    return res


def rollback(j: dict) -> dict:
    return _finish(j, _undo(j))


def remove(gid: str) -> dict:
    with LOCK:
        r = _remove(gid)
        if r.get("ok"):
            shutil.rmtree(versions_root(gid), ignore_errors=True)
        return r


def _remove(gid: str) -> dict:
    if True:
        _refuse_if_blocked()
        j = load_journal(gid)
        if j is None:
            raise LibraryError("التعريب غير مثبّت بواسطة هذا البرنامج.", "not_installed")
        if j["state"] not in ("installed", "disabled", "removing", "playing_english"):
            raise LibraryError("عملية سابقة لم تكتمل لهذه اللعبة. أغلق البرنامج وافتحه من جديد ليكملها.", "unfinished")
        game_dir = Path(j["game_dir"])
        if not game_dir.is_dir():
            raise LibraryError("لم نجد مجلد اللعبة. هل أزلت اللعبة من Steam؟", "no_game")
        steam.refuse_if_running(_play_dir(j), _check_steam(j))
        bad = preflight_backups(j)
        if bad:
            raise LibraryError(f"بعض النسخ الاحتياطية مفقودة أو تالفة ({_files(bad[:10])})، فلم نغيّر شيئاً. اطلب من Steam "
                               "«التحقق من سلامة ملفات اللعبة» لإرجاعها.",
                               "backup_bad", ",".join(bad))
        j["state"] = "removing"
        _save(j)
        res = _finish(j, _undo(j))
        if res["ok"]:
            res["message_ar"] = ("أُزيل التعريب وعادت اللعبة إلى أصلها. " + res["message_ar"]).strip()
        return res


RECOVER_WAIT_AR = ("انقطعت عملية سابقة للعبة «{name}» ولم نُكملها الآن لأن {why}. أغلق اللعبة (وانتظر انتهاء أي تحديث لها في "
                   "Steam) ثم أغلق البرنامج وافتحه من جديد لنكملها؛ أبقينا السجلّ والنسخ الاحتياطية كما هي.")
RECOVER_WHY_AR = {"steam_running": "برنامج Steam يعمل الآن", "game_running": "اللعبة تعمل الآن",
                  "steam_busy": "برنامج Steam يحدّث هذه اللعبة الآن",
                  "tasklist": "تعذّر التحقق من أن اللعبة مغلقة"}
NO_FOLDER_AR = "لم نجد مجلد اللعبة (هل القرص مفصول؟)، فأبقينا السجلّ لنكمل حين يعود."
UPDATE_MARK = "pending.json"           # in update-snap/<id>/: written before an update removes the old version


def _recovery_blocked(gid: str, j: dict, check_steam: bool) -> dict | None:
    """None when the game (and Steam, when asked) is closed; else the result that skips this recovery for now."""
    try:
        steam.refuse_if_running(_play_dir(j), check_steam)
        return None
    except LibraryError as e:
        log.warning("recovery of %s postponed: %s", gid, e)
        name = j.get("name_ar") or _files([gid])
        return {"id": gid, "ok": False, "failed": [], "kept": [], "code": e.code,
                "message_ar": RECOVER_WAIT_AR.format(name=name, why=RECOVER_WHY_AR.get(e.code, e.ar))}


def _recover_update(gid: str, snap: Path, good: dict, bad: list[str]) -> dict | None:
    """An update cut off after it began removing the old version: if the new version never got installed, the
    previous one is put back from the snapshot. None when there is nothing to report."""
    j = good.get(gid)
    if j is not None or f"{gid}.json" in bad:
        if j is not None and j["state"] in ("installed", "disabled", "playing_english"):
            shutil.rmtree(snap, ignore_errors=True)      # the new version got in (or the user's choice since stands)
        return None                                      # an unfinished / corrupt journal goes first: next start
    try:
        old = json.loads((snap / "journal.json").read_text(encoding="utf-8"))["journal"]
        if not (_valid_journal(old) and old.get("id") == gid):
            raise ValueError("bad snapshot journal")
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.error("update snapshot of %s unreadable, dropped: %s", gid, e)
        shutil.rmtree(snap, ignore_errors=True)
        return {"id": gid, "ok": False, "failed": [], "kept": [], "message_ar":
                "انقطع تحديث التعريب وتعذّر إرجاع النسخة السابقة؛ اللعبة على أصلها، ويمكنك تثبيت التعريب من جديد."}
    if not Path(old["game_dir"]).is_dir():
        return {"id": gid, "ok": False, "failed": [], "kept": [], "message_ar": NO_FOLDER_AR}
    blocked = _recovery_blocked(gid, old, _check_steam(old))
    if blocked:
        return blocked
    try:
        _reapply(snap)
    except Exception as e:  # noqa: BLE001 - never stops the start; the game goes back to its original
        log.error("update of %s cut off; could not put the previous translation back: %s", gid, e)
        j2 = load_journal(gid)
        if j2 is None or rollback(j2)["ok"]:
            shutil.rmtree(snap, ignore_errors=True)
        return {"id": gid, "ok": False, "failed": [], "kept": [], "message_ar":
                "انقطع تحديث التعريب وتعذّر إرجاع النسخة السابقة؛ اللعبة على أصلها، ويمكنك تثبيت التعريب من جديد."}
    shutil.rmtree(snap, ignore_errors=True)
    log.warning("update of %s was cut off: previous version %s put back", gid, old.get("version"))
    return {"id": gid, "ok": True, "failed": [], "kept": [], "message_ar":
            "انقطع تحديث التعريب، فأرجعنا النسخة السابقة كما كانت."}


def recover_all() -> list[dict]:
    """At startup: an install cut off half-way is rolled back; a removal cut off half-way is finished; an update cut
    off between removing the old version and installing the new one puts the old one back. Nothing is written while
    the game (or Steam, as for an install) runs: that journal waits for the next start. Corrupt journals are left in
    place (they block writes until acknowledged)."""
    out = []
    with LOCK:
        good, _bad = scan_journals()
        for gid, j in good.items():
            if j["state"] in ("installed", "disabled"):
                continue
            if j["state"] == "playing_english":                    # the app was closed during the English session
                if Path(j["game_dir"]).is_dir() and not steam.game_running(Path(j["game_dir"])):
                    try:
                        res = _reenable(j)
                    except (OSError, LibraryError) as e:
                        res = {"ok": False, "message_ar": getattr(e, "ar", "تعذّر إعادة تفعيل التعريب.")}
                    res["id"] = gid
                    out.append(res)
                continue
            if not Path(j["game_dir"]).is_dir():                  # drive unplugged / game moved: keep the journal
                log.warning("unfinished %s of %s: game folder not found, kept for later", j["state"], gid)
                out.append({"id": gid, "ok": False, "failed": [], "kept": [], "message_ar": NO_FOLDER_AR})
                continue
            # disable / enable may run with Steam open (play in English); an install / removal may not
            blocked = _recovery_blocked(gid, j, j["state"] not in ("disabling", "enabling") and _check_steam(j))
            if blocked:
                out.append(blocked)
                continue
            if j["state"] in ("disabling", "enabling"):           # finish what was started: each step repeats safely
                try:
                    res = _disable_steps(j) if j["state"] == "disabling" else _enable_steps(j)
                except (OSError, LibraryError) as e:
                    res = {"ok": False, "failed": [str(e)], "message_ar": getattr(e, "ar", "تعذّر إكمال العملية.")}
                res["id"] = gid
                out.append(res)
                continue
            res = rollback(j)
            res["id"] = gid
            log.warning("recovered unfinished %s of %s: %s", j["state"], gid, res)
            out.append(res)
        snaps = home() / "update-snap"
        if snaps.is_dir():
            good, bad = scan_journals()                          # after the rollbacks above
            for snap in sorted(snaps.iterdir()):
                if (snap / UPDATE_MARK).is_file():
                    rec = _recover_update(snap.name, snap, good, bad)
                    if rec is not None:
                        out.append(rec)
        shutil.rmtree(home() / "staging", ignore_errors=True)
    return out


# ---------------------------------------------------------------- download only (manual install)
def _readme(zpath: Path) -> str:
    try:
        with zipfile.ZipFile(zpath) as zf:
            for i in zf.infolist():
                if _member_name(i) == README and not i.is_dir() and i.file_size <= (256 << 10):
                    return zf.read(i).decode("utf-8-sig", "replace")
    except (OSError, zipfile.BadZipFile):
        pass
    return ""


def chosen_download_folders() -> list[str]:
    try:
        d = json.loads((home() / "download-folders.json").read_text(encoding="utf-8"))
        return [x for x in d if isinstance(x, str)] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _remember_download_folder(folder: Path) -> None:
    """Only so the diagnostics file can hide it."""
    d = chosen_download_folders()
    if str(folder) not in d:
        try:
            write_json(home() / "download-folders.json", (d + [str(folder)])[-20:])
        except OSError:
            pass


def default_downloads() -> Path:
    return Path(os.environ.get("USERPROFILE") or Path.home()) / "Downloads"


def download_only(game: dict, folder: str | None = None) -> dict:
    """Download + verify the zip exactly like an install, then save it in ``folder`` (default: Downloads). Nothing is
    extracted and the game is never touched. Returns {ok, path, readme_ar}."""
    if game.get("install") != "copy":
        raise LibraryError("لا يمكن تثبيت هذا التعريب من المكتبة بعد.", "page_only")
    dest = Path(folder) if folder else default_downloads()
    if not dest.is_dir() or is_reparse(dest):
        raise LibraryError("المجلد المختار غير موجود.", "bad_folder", str(dest))
    if folder:
        _remember_download_folder(dest)
    zpath = _obtain_zip(game, patched=False)          # the user's copy: the published file itself
    base = f"{game['id']}-{game.get('version') or 'arabic'}"
    base = "".join(c if c.isalnum() or c in "-._" else "_" for c in base)
    target = dest / f"{base}.zip"
    n = 2
    while target.exists():
        target = dest / f"{base} ({n}).zip"
        n += 1
    tmp = target.with_name(target.name + ".part")
    _fsync_copy(zpath, tmp)
    if sha256_file(tmp) != game["sha256"]:
        tmp.unlink(missing_ok=True)
        raise LibraryError("فشل التحقق من الملف بعد حفظه.", "verify")
    os.replace(tmp, target)
    if not game.get("zip_local"):
        zpath.unlink(missing_ok=True)
    return {"ok": True, "path": str(target), "readme_ar": _readme(target),
            "message_ar": f"حُفظ الملف في: {target}"}


# ---------------------------------------------------------------- verify and repair
_HASHES: dict[str, tuple[int, int, str]] = {}     # path -> (size, mtime_ns, sha256): the card states only


def _quick_sha(p: Path) -> str:
    """sha256 of ``p``, re-hashed only when its size or modification time changed since the last time: every page
    refresh re-checks every installed translation, which must not re-read hundreds of MB each time. The explicit
    «افحص التعريب» always re-reads everything."""
    st = p.stat()
    key = str(p)
    hit = _HASHES.get(key)
    if hit and hit[0] == st.st_size and hit[1] == st.st_mtime_ns:
        return hit[2]
    sha = sha256_file(p)
    if len(_HASHES) > 50000:
        _HASHES.clear()
    _HASHES[key] = (st.st_size, st.st_mtime_ns, sha)
    return sha


def verify(gid: str, quick: bool = False) -> dict:
    """Re-hash the files we wrote. {ok, missing / changed (added files), reverted (replaced files back to their
    original: Steam verify), update_changed (replaced files now something else: reported, never touched)}.
    ``quick`` (the card states): a file whose size and time did not change since its last hash is not re-read."""
    digest = _quick_sha if quick else sha256_file
    j = _need_state(load_journal(gid))
    game_dir = Path(j["game_dir"])
    missing: list[str] = []
    changed: list[str] = []
    reverted: list[str] = []
    upd: list[str] = []
    for rel, sha in j["added"].items():
        p = safe_dst(game_dir, rel)
        if not p.is_file():
            missing.append(rel)
        elif digest(p) != sha:
            changed.append(rel)
    for rel, rec in j["replaced"].items():
        p = safe_dst(game_dir, rel)
        if not p.is_file():
            missing.append(rel)
            continue
        cur = digest(p)
        if cur == rec["written"]:
            continue
        (reverted if cur == rec["sha256"] and not rec.get("unknown") else upd).append(rel)
    ok = not (missing or changed or reverted or upd)
    parts = []
    if reverted:
        parts.append("أعاد Steam بعض ملفات اللعبة إلى الأصل: " + _files(reverted[:10]))
    if missing:
        parts.append("ملفات ناقصة: " + _files(missing[:10]))
    if changed:
        parts.append("ملفات تغيّرت: " + _files(changed[:10]))
    if upd:
        parts.append("ملفات للعبة تغيّرت (ربما بتحديث للعبة) ولن نلمسها: " + _files(upd[:10]))
    msg = "التعريب سليم: كل الملفات كما ثبّتناها." if ok else "؛ ".join(parts) + "."
    out = {"ok": ok, "missing": missing, "changed": changed, "reverted": reverted, "update_changed": upd,
           "repairable": bool(missing or changed or reverted), "message_ar": msg}
    if missing:                       # Steam never deletes a file it does not know: likely the antivirus
        out["antivirus"] = True
        out["antivirus_ar"] = AV_AR.format(file=_files([m.rsplit("/", 1)[-1] for m in missing[:5]]))
    return out


def _expected(j: dict, rel: str) -> str:
    return j["added"][rel] if rel in j["added"] else j["replaced"][rel]["written"]


def repair(game: dict) -> dict:
    """Re-download, verify and rewrite only the missing / changed ADDED files; update the journal."""
    _refuse_one(game)
    with LOCK:
        _refuse_if_blocked()
        gid = game["id"]
        j = _need_state(load_journal(gid))
        if j.get("zip_sha256") != game.get("sha256"):
            raise LibraryError("في الفهرس نسخة أحدث من التعريب: استعمل «حدّث» بدل الإصلاح.", "version_changed")
        game_dir = Path(j["game_dir"])
        steam.refuse_if_running(game_dir, _check_steam(j))
        v = verify(gid)
        targets = v["missing"] + v["changed"] + v["reverted"]
        if not targets:
            v["fixed"] = []
            return v
        staging, written = _extract(game)
        try:
            for rel in targets:
                if written.get(rel) != _expected(j, rel):
                    raise LibraryError("ملف التعريب المنزَّل لا يطابق ما ثبّتناه سابقاً.", "verify", rel)
            for rel in targets:
                for d in _parents(rel):
                    p = safe_dst(game_dir, d)
                    if not p.exists() and d not in j["dirs"]:
                        j["dirs"].append(d)
            _save(j)                                    # new folders recorded before they are made
            jobs.step("install")
            for rel in targets:
                for d in _parents(rel):
                    p = safe_dst(game_dir, d)
                    if not p.exists():
                        p.mkdir()
                try:
                    _write_checked(staging.joinpath(*rel.split("/")), safe_dst(game_dir, rel), _expected(j, rel),
                                   gid, rel, j)
                except LibraryError:
                    _save(j)
                    raise
            _save(j)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        out = verify(gid)
        out["fixed"] = targets
        out["message_ar"] = f"أصلحنا {len(targets)} ملف. " + ("" if out["ok"] else out["message_ar"])
        return out


# ---------------------------------------------------------------- translation update
def _snapshot(j: dict, snap: Path) -> None:
    shutil.rmtree(snap, ignore_errors=True)
    snap.mkdir(parents=True)
    if backup_root(j["id"]).is_dir():
        shutil.copytree(backup_root(j["id"]), snap / "backups")
    game_dir = Path(j["game_dir"])
    have = {}
    for rel, sha in [*j["added"].items(), *((r, x["written"]) for r, x in j["replaced"].items())]:
        p = safe_dst(game_dir, rel)
        if p.is_file() and sha256_file(p) == sha:
            b = snap.joinpath("files", *rel.split("/"))
            b.parent.mkdir(parents=True, exist_ok=True)
            _fsync_copy(p, b)
            have[rel] = sha
    write_json(snap / "journal.json", {"journal": j, "files": have})


def _reapply(snap: Path) -> None:
    """Put the previous translation back from a snapshot (journaled like an install: a crash rolls back)."""
    s = json.loads((snap / "journal.json").read_text(encoding="utf-8"))
    j, have = s["journal"], s["files"]
    game_dir = Path(j["game_dir"])
    if journal_path(j["id"]).exists():                 # a live journal owns backups/<id>: never replaced from here
        raise LibraryError("عملية أخرى لم تكتمل لهذه اللعبة.", "unfinished")
    if (snap / "backups").is_dir():
        shutil.rmtree(backup_root(j["id"]), ignore_errors=True)
        shutil.copytree(snap / "backups", backup_root(j["id"]))
    j["state"] = "installing"
    _save(j)
    for d in j["dirs"]:
        p = safe_dst(game_dir, d)
        if not p.exists():
            p.mkdir()
    for rel, sha in have.items():
        dst = safe_dst(game_dir, rel)
        tmp = dst.with_name(dst.name + TMP_SUFFIX)
        _fsync_copy(snap.joinpath("files", *rel.split("/")), tmp)
        if sha256_file(tmp) != sha:
            tmp.unlink(missing_ok=True)
            raise LibraryError("فشل التحقق من ملف بعد نسخه.", "verify", rel)
        os.replace(tmp, dst)
    j["state"] = "installed"
    _save(j)


def update(game: dict, confirm_build: bool = False) -> dict:
    """Remove the installed translation, install the catalog's version; if the install fails, the previous
    translation is put back."""
    with LOCK:
        res = _update(game, confirm_build)
        res["message_ar"] = f"حُدّث التعريب إلى النسخة {game.get('version', '')}. " + res.get("message_ar", "")
        return res


def _update(game: dict, confirm_build: bool) -> dict:
    """Everything that can fail without touching the game comes first (build check, download, sha256): a network
    failure leaves the installed version exactly as it was. Then: remove the old, install the new from the verified
    file; if that install fails and undid itself, the old translation is put back from a snapshot. If it could not undo
    itself (its journal is still there) nothing more is done here: recover_all finishes it at the next start."""
    _refuse_if_blocked()
    gid = game["id"]
    j = _need_state(load_journal(gid))
    old_version = j.get("version", "")
    game_dir = Path(j["game_dir"])
    if not game_dir.is_dir():
        raise LibraryError("لم نجد مجلد اللعبة. هل أزلت اللعبة من Steam؟", "no_game")
    steam.refuse_if_running(_play_dir(j), _check_steam(j))
    if kind(game) not in catalog.WRITE_KINDS:
        raise LibraryError("لا يمكن تثبيت هذا التعريب من المكتبة بعد.", "page_only")
    if (j.get("install") or "copy") != kind(game):
        raise LibraryError("تغيّرت طريقة تثبيت هذا التعريب. أزله ثم ثبّته من جديد.", "kind_changed")
    loc = locate(game)
    if build_match(game, loc) is False and not confirm_build:
        raise LibraryError("نسخة اللعبة عندك تختلف عن النسخة التي جُرّب عليها التعريب. "
                           "إن أردت المتابعة فأكّد ذلك أولاً. لم نغيّر شيئاً.", "build_mismatch")
    bad = preflight_backups(j)
    if bad:
        raise LibraryError(f"بعض النسخ الاحتياطية مفقودة أو تالفة ({_files(bad[:10])})، فلم نغيّر شيئاً.", "backup_bad", ",".join(bad))
    zpath = _obtain_zip(game)                       # download + sha256: the game is not touched yet
    downloaded = not game.get("zip_local")
    try:
        _precheck_zip(game, zpath)                  # 1.3.3: a refused file type never costs the installed version
    except BaseException:
        if downloaded:
            zpath.unlink(missing_ok=True)
        raise
    new = dict(game, zip_local=str(zpath))
    snap = _dir("update-snap") / gid
    _snapshot(j, snap)
    # durable marker before the removal: a crash from here on puts the old version back at the next start
    write_json(snap / UPDATE_MARK, {"id": gid, "from": old_version, "to": game.get("version", "")})
    keep_snap = False
    try:
        r = _remove(gid)
        if not r["ok"]:                             # some old files could not be put back (held by an antivirus or an
            keep_snap = True                        # anti-cheat): the journal stays «removing»; the next start finishes
            raise LibraryError(                     # the removal (recover_all), then puts this version back from the snap
                f"فشل التحديث: تعذّر إزالة النسخة السابقة كاملة ({_files(r['failed'][:10])}). أغلق اللعبة وSteam، "
                "ثم أغلق البرنامج وافتحه من جديد: نُكمل إزالتها ثم نُرجعها كما كانت.", "update_incomplete",
                ",".join(r["failed"]))
        try:
            res = _install(new, True)               # the build question was answered above
        except Exception as e:
            ar = e.ar if isinstance(e, LibraryError) else "تعذّر تثبيت النسخة الجديدة."
            if journal_path(gid).exists():          # the failed install could not undo itself: never touch its backups
                keep_snap = True                    # recover_all rolls it back, then puts the old version back
                raise LibraryError(f"فشل التحديث: {ar} أغلق البرنامج وافتحه من جديد ليُكمل إرجاع اللعبة.",
                                   getattr(e, "code", "update_failed"), str(e)) from e
            try:
                _reapply(snap)
                back = "أرجعنا التعريب السابق كما كان."
            except Exception as e2:  # noqa: BLE001
                log.error("update: could not put the previous translation back: %s", e2)
                back = "وتعذّر إرجاع التعريب السابق؛ اللعبة على أصلها، ويمكنك تثبيت التعريب من جديد."
            raise LibraryError(f"فشل التحديث: {ar} {back}", getattr(e, "code", "update_failed"), str(e)) from e
        if kind(game) == "copy":
            _prune_versions(gid, {old_version, game.get("version", "")})
        return res
    finally:
        if not keep_snap:
            shutil.rmtree(snap, ignore_errors=True)
        if downloaded:
            zpath.unlink(missing_ok=True)


# ---------------------------------------------------------------- kept versions («ارجع للنسخة السابقة»)
def _vname(version: str) -> str:
    return "".join(c if c.isalnum() or c in "._-" else "_" for c in (version or "unversioned"))[:60]


def _keep_version(game: dict, zpath: Path) -> None:
    """The verified zip of an installed version, with what is needed to install it again offline."""
    root = versions_root(game["id"])
    root.mkdir(parents=True, exist_ok=True)
    name = _vname(game.get("version", ""))
    z = root / (name + ".zip")
    fsha = sha256_file(zpath)                      # == sha256, or a zip rebuilt from a patch (checked file by file)
    if not (z.is_file() and sha256_file(z) == fsha):
        tmp = z.with_name(z.name + ".tmp")
        _fsync_copy(zpath, tmp)
        if sha256_file(tmp) != fsha:
            tmp.unlink(missing_ok=True)
            raise OSError("kept zip does not verify")
        os.replace(tmp, z)
    meta = {k: game.get(k) for k in ("id", "name_ar", "name_en", "store", "appid", "build_id", "tested_builds",
                                     "version", "install", "sha256", "size", "removal", "page")}
    if fsha != game["sha256"]:
        meta["file_sha256"] = fsha
    write_json(root / (name + ".json"), meta)


def _prune_versions(gid: str, keep: set[str]) -> None:
    """One previous version only: every kept zip but ``keep`` (the version left and the one now installed) goes."""
    root = versions_root(gid)
    names = {_vname(v) for v in keep}
    for p in list(root.glob("*")) if root.is_dir() else []:
        if p.suffix in (".zip", ".json") and p.stem not in names:
            p.unlink(missing_ok=True)


def rollback_version(game: dict, confirm_build: bool = False) -> dict:
    """«ارجع للنسخة السابقة»: the update path in reverse, offline, from the kept and re-verified zip; on failure the
    current version is put back. The kept version's own tested builds are checked against the game's build: a known
    mismatch needs ``confirm_build``."""
    _refuse_one(game)
    with LOCK:
        j = _need_state(load_journal(game["id"]))
        prev = previous_version(game["id"], j.get("version", ""))
        if prev is None:
            raise LibraryError("لا توجد نسخة سابقة محفوظة من هذا التعريب.", "no_previous")
        meta = prev["meta"]
        if sha256_file(prev["path"]) != (meta.get("file_sha256") or meta.get("sha256")):
            raise LibraryError("النسخة السابقة المحفوظة تالفة، فلم نغيّر شيئاً.", "sha256")
        loc = locate(game)
        kept = {"tested_builds": meta.get("tested_builds"), "build_id": meta.get("build_id")}   # never the catalog's
        if build_match(kept, loc) is False and not confirm_build:
            raise LibraryError("نسخة اللعبة عندك تختلف عن النسخة التي جُرّبت عليها نسخة التعريب السابقة ({v}). "
                               "إن أردت المتابعة فأكّد ذلك أولاً. لم نغيّر شيئاً.".format(v=_files([prev["version"]])),
                               "build_differs",
                               f"game {(loc or {}).get('buildid')} kept {meta.get('tested_builds') or meta.get('build_id')}")
        old = dict(game, **{k: v for k, v in meta.items() if v is not None},
                   zip_local=str(prev["path"]), zip_url=prev["path"].name, patches=[])   # the kept zip as it is
        res = _update(old, True)                 # the build question was answered above
        res["message_ar"] = f"رجعنا إلى نسخة التعريب {prev['version']}. " + res.get("message_ar", "")
        return res


# ---------------------------------------------------------------- disable / enable (no download, no uninstall)
def _move_verified(src: Path, dst: Path, sha: str) -> None:
    """Copy ``src`` to ``dst`` (temp + fsync + verify + replace), then delete ``src``."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + TMP_SUFFIX)
    _fsync_copy(src, tmp)
    if sha256_file(tmp) != sha:
        tmp.unlink(missing_ok=True)
        raise LibraryError("فشل التحقق من ملف بعد نسخه.", "verify", str(dst.name))
    os.replace(tmp, dst)
    src.unlink()


def _disable_steps(j: dict) -> dict:
    """Our files go to stash/<id>/, the replaced originals come back from the backup. Each step can run again."""
    game_dir = Path(j["game_dir"])
    stash = stash_root(j["id"])
    kept, failed = [], []
    for rel, sha in j["added"].items():
        try:
            dst, st = safe_dst(game_dir, rel), stash.joinpath(*rel.split("/"))
            if dst.is_file() and sha256_file(dst) == sha:
                if st.is_file() and sha256_file(st) == sha:
                    dst.unlink()
                else:
                    _move_verified(dst, st, sha)
            elif dst.exists():
                kept.append(rel)
            elif not (st.is_file() and sha256_file(st) == sha):
                kept.append(rel)                 # gone from the game and not in the stash: nothing to keep
        except (OSError, LibraryError) as e:
            log.warning("disable: %s: %s", rel, e)
            failed.append(rel)
    for rel, rec in j["replaced"].items():
        try:
            dst, st = safe_dst(game_dir, rel), stash.joinpath(*rel.split("/"))
            cur = sha256_file(dst) if dst.is_file() else ""
            if rec.get("unknown") or (cur and cur not in (rec["written"], rec["sha256"])):
                kept.append(rel)
                continue
            if cur == rec["written"]:
                if not (st.is_file() and sha256_file(st) == rec["written"]):
                    st.parent.mkdir(parents=True, exist_ok=True)
                    tmp = st.with_name(st.name + TMP_SUFFIX)
                    _fsync_copy(dst, tmp)
                    if sha256_file(tmp) != rec["written"]:
                        raise LibraryError("فشل التحقق من ملف بعد نسخه.", "verify", rel)
                    os.replace(tmp, st)
                b = Path(rec["backup"])
                tmp = dst.with_name(dst.name + TMP_SUFFIX)
                _fsync_copy(b, tmp)
                if sha256_file(tmp) != rec["sha256"]:
                    tmp.unlink(missing_ok=True)
                    raise LibraryError("النسخة الاحتياطية تالفة.", "backup_bad", rel)
                os.replace(tmp, dst)
        except (OSError, LibraryError) as e:
            log.warning("disable: %s: %s", rel, e)
            failed.append(rel)
    for d in sorted(j["dirs"], key=lambda x: x.count("/"), reverse=True):
        try:
            p = safe_dst(game_dir, d)
            if p.is_dir() and not any(p.iterdir()):
                p.rmdir()
        except (OSError, LibraryError):
            pass
    if failed:
        _save(j)
        return {"ok": False, "kept": kept, "failed": failed,
                "message_ar": f"تعذّر تعطيل بعض الملفات ({_files(failed[:10])}). أغلق اللعبة وSteam ثم حاول مرة أخرى."}
    j["state"] = "disabled"
    j["disabled_kept"] = kept
    _save(j)
    msg = "عُطّل التعريب: اللعبة الآن بلغتها الأصلية، وملفات التعريب محفوظة لتفعيلها متى شئت دون تنزيل."
    if kept:
        msg += " " + KEPT_AR.format(files=_files(kept[:20]))
    return {"ok": True, "kept": kept, "failed": [], "message_ar": msg}


def _enable_steps(j: dict) -> dict:
    game_dir = Path(j["game_dir"])
    stash = stash_root(j["id"])
    kept, failed = [], []
    for d in j["dirs"]:
        p = safe_dst(game_dir, d)
        if not p.exists():
            p.mkdir()
    for rel, sha in [*j["added"].items(), *((r, x["written"]) for r, x in j["replaced"].items())]:
        try:
            dst, st = safe_dst(game_dir, rel), stash.joinpath(*rel.split("/"))
            rec = j["replaced"].get(rel)
            cur = sha256_file(dst) if dst.is_file() else ""
            if cur == sha:
                continue
            if cur and (rec is None or cur != rec["sha256"]):
                kept.append(rel)                 # someone else's file is there now: never overwritten
                continue
            if not st.is_file():
                if rel in j.get("disabled_kept", []):
                    continue
                failed.append(rel)
                continue
            for par in _parents(rel):
                q = safe_dst(game_dir, par)
                if not q.exists():
                    q.mkdir()
            tmp = dst.with_name(dst.name + TMP_SUFFIX)
            _fsync_copy(st, tmp)
            if sha256_file(tmp) != sha:
                tmp.unlink(missing_ok=True)
                failed.append(rel)
                continue
            os.replace(tmp, dst)
        except (OSError, LibraryError) as e:
            log.warning("enable: %s: %s", rel, e)
            failed.append(rel)
    if failed:
        _save(j)
        return {"ok": False, "kept": kept, "failed": failed,
                "message_ar": f"تعذّر تفعيل بعض الملفات ({_files(failed[:10])}). أغلق اللعبة وSteam ثم حاول مرة أخرى."}
    j["state"] = "installed"
    j.pop("disabled_kept", None)
    _save(j)
    shutil.rmtree(stash, ignore_errors=True)
    msg = "فُعّل التعريب من جديد."
    if kept:
        msg += " " + KEPT_AR.format(files=_files(kept[:20]))
    return {"ok": True, "kept": kept, "failed": [], "message_ar": msg}


def _stash_bad(j: dict) -> list[str]:
    stash = stash_root(j["id"])
    bad = []
    for rel, sha in [*j["added"].items(), *((r, x["written"]) for r, x in j["replaced"].items() if not x.get("unknown"))]:
        st = stash.joinpath(*rel.split("/"))
        if rel in j.get("disabled_kept", []):
            continue
        try:
            if not (st.is_file() and sha256_file(st) == sha):
                bad.append(rel)
        except OSError:
            bad.append(rel)
    return bad


def disable(gid: str) -> dict:
    """«عطّل التعريب»."""
    with LOCK:
        _refuse_if_blocked()
        j = _need_state(load_journal(gid))
        _refuse_one(j)
        game_dir = Path(j["game_dir"])
        if not game_dir.is_dir():
            raise LibraryError("لم نجد مجلد اللعبة. هل أزلت اللعبة من Steam؟", "no_game")
        steam.refuse_if_running(game_dir, _check_steam(j))
        bad = preflight_backups(j)
        if bad:
            raise LibraryError(f"بعض النسخ الاحتياطية مفقودة أو تالفة ({_files(bad[:10])})، فلم نغيّر شيئاً.", "backup_bad", ",".join(bad))
        j["state"] = "disabling"
        _save(j)
        return _disable_steps(j)


def play_english(game: dict, launch) -> dict:
    """«العب بالإنجليزية هذه المرة»: disable (Steam may stay open: only the game must be closed), mark the journal
    playing_english, launch the game with ``launch(appid)``. The caller then runs :func:`wait_and_reenable`; if the
    app is closed meanwhile, recover_all re-enables at the next start."""
    _refuse_one(game)
    with LOCK:
        _refuse_if_blocked()
        j = _need_state(load_journal(game["id"]))
        _refuse_one(j)
        game_dir = Path(j["game_dir"])
        if not game_dir.is_dir():
            raise LibraryError("لم نجد مجلد اللعبة. هل أزلت اللعبة من Steam؟", "no_game")
        if j.get("source", "steam") != "steam" or not str(game.get("appid", "")).isdigit():
            raise LibraryError("هذا متاح لألعاب Steam فقط.", "no_play")
        steam.refuse_if_running(game_dir, False)
        bad = preflight_backups(j)
        if bad:
            raise LibraryError(f"بعض النسخ الاحتياطية مفقودة أو تالفة ({_files(bad[:10])})، فلم نغيّر شيئاً.", "backup_bad", ",".join(bad))
        j["state"] = "disabling"
        _save(j)
        r = _disable_steps(j)
        if not r["ok"]:
            return r
        j = _need_state(load_journal(game["id"]), "disabled")
        j["state"] = "playing_english"
        _save(j)
    try:
        launch(game["appid"])
    except Exception as e:  # noqa: BLE001 - no steam:// handler, a blocked URI ...: never leave it disabled
        log.warning("play in English: launch of %s failed: %s", game["id"], e)
        back = "تعذّر إعادة تفعيل التعريب الآن؛ اضغط «فعّل» أو أعد فتح البرنامج ليُعاد تلقائياً."
        with LOCK:
            cur = load_journal(game["id"])
            try:
                if cur is None or cur["state"] != "playing_english" or _reenable(cur)["ok"]:
                    back = "أعدنا تفعيل التعريب كما كان."
            except (OSError, LibraryError) as e2:  # the journal stays: enable / recover_all finishes it
                log.warning("play in English: re-enable of %s failed: %s", game["id"], e2)
        raise LibraryError(f"تعذّر تشغيل اللعبة من Steam. {back}", "launch_failed",
                           f"{type(e).__name__}: {e}") from e
    return {"ok": True, "message_ar": "شغّلنا اللعبة بالإنجليزية. سنعيد تفعيل التعريب تلقائياً بعد أن تغلقها."}


def _reenable(j: dict) -> dict:
    j["state"] = "enabling"
    _save(j)
    r = _enable_steps(j)
    if r["ok"]:
        r["message_ar"] = "أعدنا تفعيل التعريب بعد جلسة اللعب بالإنجليزية. " + r["message_ar"]
    return r


def wait_and_reenable(gid: str, appear_s: float = 180, poll_s: float = 3, stop=None) -> dict | None:
    """Wait for the game to start (up to ``appear_s``), then to exit; then re-enable. None if nothing to do."""
    j = load_journal(gid)
    if not j or j["state"] != "playing_english":
        return None
    game_dir = Path(j["game_dir"])
    waited = 0.0
    while waited < appear_s and not steam.game_running(game_dir):
        if stop is not None and stop.is_set():
            return None
        _sleep(poll_s)
        waited += poll_s
    while steam.game_running(game_dir):
        if stop is not None and stop.is_set():
            return None
        _sleep(poll_s)
    with LOCK:
        j = load_journal(gid)
        if not j or j["state"] != "playing_english":
            return None
        return _reenable(j)


def enable(gid: str) -> dict:
    """«فعّل»: back from the stash, every file checked; no download."""
    with LOCK:
        _refuse_if_blocked()
        j = load_journal(gid)
        if j is not None and j.get("state") == "playing_english":
            steam.refuse_if_running(Path(j["game_dir"]), False)
            return _reenable(j)
        j = _need_state(j, "disabled")
        _refuse_one(j)
        game_dir = Path(j["game_dir"])
        if not game_dir.is_dir():
            raise LibraryError("لم نجد مجلد اللعبة. هل أزلت اللعبة من Steam؟", "no_game")
        steam.refuse_if_running(game_dir, _check_steam(j))
        bad = _stash_bad(j)
        if bad:
            raise LibraryError(f"بعض ملفات التعريب المحفوظة مفقودة أو تالفة ({_files(bad[:10])})، فلم نغيّر شيئاً. أزل التعريب "
                               "ثم ثبّته من جديد.", "stash_bad", ",".join(bad))
        j["state"] = "enabling"
        _save(j)
        return _enable_steps(j)


# ---------------------------------------------------------------- adopt a hand-installed translation
def manual_steps(game: dict) -> dict:
    """«اعرض خطوات الإزالة اليدوية»: from the catalog's removal lists."""
    rem = game.get("removal") or {}
    steps = ["أغلق اللعبة وSteam."]
    if rem.get("delete"):
        steps.append("احذف هذه الملفات من مجلد اللعبة: " + _files(rem["delete"]))
    if rem.get("dirs"):
        steps.append("احذف هذه المجلدات إن صارت فارغة: " + _files(rem["dirs"]))
    if rem.get("restore"):
        steps.append("هذه الملفات استبدلها التعريب: " + _files(rem["restore"]) +
                     ". لإرجاعها افتح Steam ← مكتبتك ← اللعبة ← خصائص ← الملفات المثبّتة ← «التحقق من سلامة ملفات اللعبة».")
    else:
        steps.append("للتأكد افتح Steam ← اللعبة ← خصائص ← الملفات المثبّتة ← «التحقق من سلامة ملفات اللعبة».")
    return {"ok": True, "steps_ar": steps}


def adopt(game: dict) -> dict:
    """«تبنَّ التعريب»: download + verify the zip; the game's files that match it become ours (journal kind
    "adopted"). Originals of replaced files cannot be backed up: recorded as unknown (removal leaves them)."""
    _refuse_one(game)
    with LOCK:
        _refuse_if_blocked()
        gid = game["id"]
        if load_journal(gid) is not None:
            raise LibraryError("التعريب مثبّت بواسطة هذا البرنامج.", "already_installed")
        loc = locate(game)
        if not loc or not hand_installed(game, loc):
            raise LibraryError("لم نجد تعريباً مثبّتاً يدوياً في مجلد اللعبة.", "not_hand_installed")
        game_dir = Path(loc["dir"])
        steam.refuse_if_running(game_dir, _check_steam(loc))
        staging, written = _extract(game)
        try:
            restore = {x.lower() for x in game["removal"]["restore"]}
            added, replaced, other = {}, {}, []
            for rel, sha in written.items():
                p = safe_dst(game_dir, rel)
                if not (p.is_file() and sha256_file(p) == sha):
                    other.append(rel)
                elif rel.lower() in restore:
                    replaced[rel] = {"backup": "", "sha256": "", "written": sha, "unknown": True}
                else:
                    added[rel] = sha
            if not added and not replaced:
                raise LibraryError("ملفات اللعبة لا تطابق هذا التعريب، فلم نتبنَّه.", "adopt_mismatch")
            j = {"format": 1, "id": gid, "state": "installed", "kind": "adopted", "game_dir": str(game_dir),
                 "appid": game.get("appid", ""), "source": loc["source"], "build_id": loc["buildid"],
                 "catalog_build_id": game.get("build_id", ""), "version": game.get("version", ""),
                 "zip_sha256": game["sha256"], "added": added, "replaced": replaced,
                 "dirs": [d for d in game["removal"].get("dirs", []) if safe_dst(game_dir, d).is_dir()],
                 "not_matching": other}
            _save(j)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        msg = ("تبنّينا التعريب: صار البرنامج يعرف ملفاته. انتبه: لا نملك أصل الملفات التي استبدلها التثبيت اليدوي، "
               "فالإزالة تحذف الملفات المضافة فقط؛ ولإرجاع الباقي استعمل في Steam «التحقق من سلامة ملفات اللعبة».")
        if other:
            msg += " ملفات لا تطابق هذا التعريب ولم نتبنَّها: " + _files(other[:10]) + "."
        return {"ok": True, "added": len(added), "replaced": len(replaced), "not_matching": other, "message_ar": msg}


def reinstall(game: dict, confirm_build: bool = False) -> dict:
    """«أعد تثبيت التعريب» after Steam put files back: the game's build changed → the update path (remove +
    install, previous state back on failure); else repair (only missing / reverted / changed files we wrote)."""
    j = _need_state(load_journal(game["id"]))
    if kind(game) in catalog.ONECLICK_KINDS:          # remove + install again (each journaled), the update path
        return update(game, confirm_build)
    loc = locate(game)
    if loc and j.get("build_id") and loc["buildid"] and loc["buildid"] != j["build_id"] or \
            j.get("zip_sha256") != game.get("sha256"):
        return update(game, confirm_build)
    return repair(game)


# ---------------------------------------------------------------- all games
def install_all(games: list[dict]) -> dict:
    """«ثبّت كل تعريبات ألعابي»: every found game whose translation is not installed and whose build matches,
    one after the other; stops at the first refusal. {ok, results: [{id, ok, message_ar}], skipped}."""
    results, skipped = [], []
    for g in games:
        if g.get("install") != "copy":
            continue
        st = status(g)
        if st["state"] == "build_differs":
            skipped.append({"id": g["id"], "message_ar": f"{g['name_ar']}: نسخة اللعبة مختلفة، ثبّته من بطاقته بعد التأكيد."})
        if st["state"] != "ready":
            continue
        try:
            r = install(g)
            results.append({"id": g["id"], "ok": True, "message_ar": f"{g['name_ar']}: {r['message_ar']}"})
        except LibraryError as e:
            results.append({"id": g["id"], "ok": False, "message_ar": f"{g['name_ar']}: {e.ar}"})
            return {"ok": False, "stopped": True, "results": results, "skipped": skipped}
    return {"ok": True, "stopped": False, "results": results, "skipped": skipped}


def restore_all(names: dict | None = None) -> dict:
    """«أزل كل التعريبات» / the uninstaller's --restore-all: every installed translation removed with the same
    verified removal; one failing game (running, a missing backup) never stops the others; corrupt journals are
    reported. {ok, results: [{id, ok, message_ar}]}."""
    names = names or {}
    results = []
    recover_all()                                     # unfinished installs first
    good, bad = scan_journals()
    for gid in good:
        label = names.get(gid, gid)
        try:
            r = remove(gid)
            results.append({"id": gid, "ok": bool(r.get("ok")), "message_ar": f"{label}: {r.get('message_ar', '')}"})
        except LibraryError as e:
            results.append({"id": gid, "ok": False, "message_ar": f"{label}: لم يُزل التعريب. {e.ar}"})
        except OSError as e:
            results.append({"id": gid, "ok": False, "message_ar": f"{label}: لم يُزل التعريب ({e.strerror or e})."})
    for name in bad:
        results.append({"id": name, "ok": False, "message_ar": CORRUPT_AR.format(files=name)})
    return {"ok": all(r["ok"] for r in results), "results": results}
