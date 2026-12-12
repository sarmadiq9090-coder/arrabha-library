"""The app's own update, from the catalog's "library" notice (docs/catalog.md): download the installer into the data
folder (``app-update/``), check its size and sha256, then either start it or open its folder for the user to start it.

It is started by the app (1.3.2, :func:`can_run`) when the notice carries a valid publisher signature
(``catalog.library_notice`` -> ``signed``), or, while the app embeds no publisher key, when its download is this
app's OWN installer on the project's official releases (:data:`OFFICIAL`: the Library repo's GitHub release of
exactly that version) and the file matches the notice's size and sha256. Anything else: the folder is opened.
This is the one exe the app ever starts (a translation's file never is), only after an explicit press, checked again
right before, and the app closes itself right after. :func:`check` is «تحقّق من وجود إصدار أحدث»."""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

from . import catalog, installer, jobs, net
from .common import LibraryError, home, sha256_file

log = logging.getLogger("arrabha_library")
NO_UPDATE_AR = "لا يوجد إصدار أحدث من المكتبة الآن."
NO_FILE_AR = "لم ننزّل التحديث بعد، أو حُذف. نزّله مرة أخرى."
BAD_AR = "ملف التحديث لا يطابق بصمته في الفهرس، فحذفناه ولم نشغّله."
LATEST_AR = "لديك أحدث إصدار ({version})."
NEWER_AR = "يوجد إصدار جديد {version}."
OFFLINE_AR = "تعذّر التحقق من وجود إصدار أحدث الآن (هل الإنترنت مقطوع؟). لم نغيّر شيئاً، وحاول لاحقاً."
# the Library's own releases: https://github.com/<owner>/arrabha-library/releases/download/v<X.Y.Z>/ArrabhaLibrary-Setup-<X.Y.Z>.exe
OFFICIAL = re.compile(r"^https://github\.com/sarmadiq9090-coder/arrabha-library/releases/download/"
                      r"v(\d{1,6}\.\d{1,6}\.\d{1,6})/ArrabhaLibrary-Setup-(\d{1,6}\.\d{1,6}\.\d{1,6})\.exe$")


def folder() -> Path:
    return home() / "app-update"


def target(lib: dict) -> Path:
    v = lib["version"]
    if catalog.semver(v) is None:
        raise LibraryError(NO_UPDATE_AR, "no_update")
    return folder() / f"ArrabhaLibrary-Setup-{v}.exe"


def official(lib: dict | None) -> bool:
    """The download is this app's own installer of exactly the notice's version, on the Library's GitHub releases."""
    m = OFFICIAL.match(str((lib or {}).get("download") or ""))
    return bool(m and m.group(1) == m.group(2) == (lib or {}).get("version"))


def can_run(lib: dict | None) -> bool:
    """Start the checked installer for the user: a notice signed by the publisher key the app embeds
    (``catalog.PUBLISHER_PUBKEYS``), or, while no key is embedded, an :func:`official` download. Else the user
    starts the file. (The size and sha256 are checked before either, every time.)"""
    if not isinstance(lib, dict):
        return False
    return lib.get("signed") is True or (not catalog.PUBLISHER_PUBKEYS and official(lib))


def check(cat: dict) -> dict:
    """«تحديث البرنامج» → the answer for a catalog just read again from the network: {ok, latest, version,
    message_ar[, library]}. A cached or failed catalog: ok False, «تعذّر التحقق…» (nothing changed)."""
    from . import VERSION
    if cat.get("origin") not in ("url", "file") or cat.get("error_ar"):
        return {"ok": False, "code": "network", "message_ar": OFFLINE_AR}
    lib = cat.get("library")
    if not lib:
        return {"ok": True, "latest": True, "version": VERSION, "message_ar": LATEST_AR.format(version=VERSION)}
    return {"ok": True, "latest": False, "version": lib["version"], "library": lib, "can_run": can_run(lib),
            "message_ar": NEWER_AR.format(version=lib["version"])}


def _need(lib: dict | None) -> dict:
    if not lib or not lib.get("download") or not lib.get("sha256") or not lib.get("size"):
        raise LibraryError(NO_UPDATE_AR, "no_update")
    return lib


def ready(lib: dict | None) -> bool:
    """The installer of ``lib`` is already downloaded and checked."""
    try:
        lib = _need(lib)
        p = target(lib)
        return p.is_file() and p.stat().st_size == lib["size"] and sha256_file(p) == lib["sha256"]
    except (OSError, LibraryError):
        return False


def download(lib: dict | None) -> dict:
    """The job: the installer into app-update/ (older ones removed), size and sha256 checked."""
    lib = _need(lib)
    dst = target(lib)
    folder().mkdir(parents=True, exist_ok=True)
    keep = {dst.name, dst.name + ".part", dst.name + ".part.json"}     # a cut download of this version resumes
    for old in folder().glob("ArrabhaLibrary-Setup-*"):            # older versions, and their cut downloads
        if old.name not in keep and old.is_file():
            old.unlink(missing_ok=True)
    if not ready(lib):
        installer._need_space(folder(), lib["size"] * 2)
        jobs.step("download")
        net.fetch_file(lib["download"], dst, lib["size"], lib["sha256"])
        jobs.step("verify")
        if not ready(lib):
            dst.unlink(missing_ok=True)
            raise LibraryError(BAD_AR, "sha256")
    return {"ok": True, "app_update": True, "can_run": can_run(lib), "path": str(dst),
            "message_ar": "نزّلنا الإصدار " + lib["version"] + " وتحققنا من بصمته."}


def start_installer(path: Path) -> None:
    """Patched in tests. Only ever the checked installer in app-update/."""
    os.startfile(str(path))  # noqa: S606 - a file whose sha256 the signed notice gave, after an explicit press


def run(lib: dict | None, open_folder) -> dict:
    """Start the checked installer (signed notice), else open its folder. Checked again right before."""
    lib = _need(lib)
    if jobs.busy() is not None:
        raise LibraryError("عملية جارية الآن. انتظر حتى تنتهي.", "busy")
    p = target(lib)
    if not p.is_file():
        raise LibraryError(NO_FILE_AR, "no_file")
    if not ready(lib):
        p.unlink(missing_ok=True)
        raise LibraryError(BAD_AR, "sha256")
    if can_run(lib):
        start_installer(p)
        log.info("app update %s started", lib["version"])
        return {"ok": True, "started": True}
    open_folder(str(p.parent))
    return {"ok": True, "started": False, "file": p.name}
