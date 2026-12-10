"""«مساحة التخزين»: what the app keeps in its data folder, and the safe clean-ups.

Kept on purpose (never offered for deletion here): the backups of the game's original files and the disabled
translations' files (``backups/``, ``stash/``): the removal needs them, and they go away with the translation.
Offered: the download cache (``downloads/``: zips left by an interrupted download), the picture cache (``covers/``),
the kept translation zips (``versions/<id>``: only «ارجع للنسخة السابقة» needs them) and a downloaded update
of the app (``app-update/``). Nothing is deleted while an install, removal or update is running."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from . import installer, jobs
from .common import LibraryError, home

BUSY_AR = "عملية جارية الآن. انتظر حتى تنتهي ثم نظّف."
CLEAN_KINDS = ("downloads", "covers", "versions", "app_update")


def size_of(p: Path) -> int:
    """Bytes under ``p`` (links are not followed; unreadable entries count 0)."""
    if not p.exists():
        return 0
    if p.is_file():
        try:
            return p.stat().st_size
        except OSError:
            return 0
    total = 0
    for root, _dirs, files in os.walk(p, followlinks=False):
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return total


def usage(names: dict[str, str] | None = None) -> dict:
    """{folder, total, rows: [{kind, label_ar, bytes, clean, why_ar, id?}]}. Every row is read from disk now."""
    names = names or {}
    h = home()
    rows = []
    good, _bad = installer.scan_journals()
    for gid in sorted(good):
        b = size_of(installer.backup_root(gid)) + size_of(installer.stash_root(gid))
        if b:
            rows.append({"kind": "backups", "id": gid, "bytes": b, "clean": False,
                         "label_ar": "النسخة الاحتياطية لملفات «" + names.get(gid, gid) + "» الأصلية",
                         "why_ar": "نحتاجها لإزالة التعريب وإرجاع اللعبة كما كانت. تُحذف وحدها حين تزيل التعريب."})
    vroot = h / "versions"
    if vroot.is_dir():
        for d in sorted(vroot.iterdir()):
            b = size_of(d)
            if b and d.is_dir():
                rows.append({"kind": "versions", "id": d.name, "bytes": b, "clean": True,
                             "label_ar": "نسخ محفوظة من ملف تعريب «" + names.get(d.name, d.name) + "»",
                             "why_ar": "يحتاجها «ارجع للنسخة السابقة» فقط. إن حذفتها فلن تستطيع الرجوع إلى نسخة "
                                       "سابقة من هذا التعريب، ويبقى التعريب المثبّت كما هو."})
    for kind, folder, label, why in (
            ("downloads", "downloads", "ملفات تنزيل لم تكتمل", "نعيد تنزيل ما يلزم عند الحاجة."),
            ("covers", "covers", "صور الألعاب المحفوظة", "نعيد تحميلها من الإنترنت عند فتح المكتبة."),
            ("app_update", "app-update", "تحديث منزّل لمكتبة عرّبها", "يمكنك تنزيله مرة أخرى من شريط التحديث.")):
        b = size_of(h / folder)
        if b:
            rows.append({"kind": kind, "bytes": b, "clean": True, "label_ar": label, "why_ar": why})
    other = size_of(h) - sum(r["bytes"] for r in rows)
    if other > 0:
        rows.append({"kind": "other", "bytes": other, "clean": False, "label_ar": "سجلّات البرنامج وإعداداته",
                     "why_ar": "صغيرة، ويحتاجها البرنامج ليعمل."})
    return {"folder": str(h), "total": sum(r["bytes"] for r in rows), "rows": rows}


def clean(kind: str, gid: str = "") -> dict:
    """Delete one cache (see the module doc). Refused while a job runs."""
    if kind not in CLEAN_KINDS:
        raise LibraryError("طلب غير معروف.", "bad_kind")
    if jobs.busy() is not None or not installer.LOCK.acquire(blocking=False):
        raise LibraryError(BUSY_AR, "busy")
    try:
        h = home()
        if kind == "versions":
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", gid or ""):
                raise LibraryError("طلب غير معروف.", "bad_id")
            target = h / "versions" / gid
        else:
            target = h / {"downloads": "downloads", "covers": "covers", "app_update": "app-update"}[kind]
        freed = size_of(target)
        shutil.rmtree(target, ignore_errors=True)
        left = size_of(target)
        return {"ok": left == 0, "freed": freed - left,
                "message_ar": "حرّرنا " + mb(freed - left) + "." if left == 0
                else "حذفنا بعض الملفات؛ بعضها مستعمل الآن. أغلق البرنامج وافتحه ثم حاول مرة أخرى."}
    finally:
        installer.LOCK.release()


def mb(n: int) -> str:
    if n >= 1048576:
        return f"{n / 1048576:.1f} ميغابايت"
    return f"{max(1, round(n / 1024))} كيلوبايت"
