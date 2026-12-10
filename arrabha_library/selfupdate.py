"""The app's own update, from the catalog's "library" notice (docs/catalog.md): download the installer into the data
folder (``app-update/``), check its size and sha256, then either start it (only when the notice carries a valid
publisher signature, ``catalog.library_notice`` -> ``signed``: its download, size and sha256 then come from the
owner's key, not from the host alone) or open its folder for the user to start it.
The installer is started only by an explicit press, and the app closes itself right after."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from . import catalog, installer, jobs, net
from .common import LibraryError, home, sha256_file

log = logging.getLogger("arrabha_library")
NO_UPDATE_AR = "لا يوجد إصدار أحدث من المكتبة الآن."
NO_FILE_AR = "لم ننزّل التحديث بعد، أو حُذف. نزّله مرة أخرى."
BAD_AR = "ملف التحديث لا يطابق بصمته في الفهرس، فحذفناه ولم نشغّله."


def folder() -> Path:
    return home() / "app-update"


def target(lib: dict) -> Path:
    v = lib["version"]
    if catalog.semver(v) is None:
        raise LibraryError(NO_UPDATE_AR, "no_update")
    return folder() / f"ArrabhaLibrary-Setup-{v}.exe"


def can_run(lib: dict | None) -> bool:
    """Start the installer for the user only when the notice (and so its download, size and sha256) is signed by the
    publisher key the app embeds (``catalog.PUBLISHER_PUBKEYS``); an unsigned notice: the user starts the file."""
    return bool(lib and lib.get("signed") is True)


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
    for old in folder().glob("ArrabhaLibrary-Setup-*.exe"):
        if old.name != dst.name:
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
