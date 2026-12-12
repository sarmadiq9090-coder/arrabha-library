"""Arrabha Library: the safety check of a translation zip before anything is written.

Kept apart from installer.py so it can be read and tested on its own; installer re-exports these names."""
from __future__ import annotations

import stat
import zipfile

from .common import LibraryError, path_form

README = "اقرأني.txt"
MAX_FILES = 20000
MAX_TOTAL = 8 << 30
MAX_RATIO = 200


def _member_name(info: zipfile.ZipInfo) -> str:
    n = info.filename
    if not info.flag_bits & 0x800:                 # no UTF-8 flag: Python decoded cp437; try UTF-8 bytes
        try:
            n = n.encode("cp437").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return n.replace("\\", "/")


def zip_members(zf: zipfile.ZipFile, archive_size: int) -> dict[str, zipfile.ZipInfo]:
    """{rel: info} of the files to write; raises on anything unsafe. The readme at the top is skipped."""
    infos = zf.infolist()
    if len(infos) > MAX_FILES:
        raise LibraryError("ملف التعريب يحوي عدداً غير معقول من الملفات، فرفضناه.", "bad_zip", "too many files")
    out, total = {}, 0
    seen: set[str] = set()
    for i in infos:
        name = _member_name(i)
        if i.flag_bits & 0x1:
            raise LibraryError("ملف التعريب مشفّر بكلمة سر، فرفضناه.", "bad_zip", name)
        mode = i.external_attr >> 16
        if stat.S_ISLNK(mode):
            raise LibraryError("ملف التعريب يحوي رابطاً رمزياً، فرفضناه.", "bad_zip", name)
        if i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise LibraryError("ملف التعريب مضغوط بطريقة لا ندعمها، فرفضناه.", "bad_zip", f"{name}: {i.compress_type}")
        rel = name.rstrip("/") if i.is_dir() else name
        if path_form(rel):
            raise LibraryError("ملف التعريب يحوي مساراً غير آمن، فرفضناه ولم نغيّر شيئاً.", "bad_zip", name)
        if i.is_dir():
            continue
        if rel == README:
            continue
        keys = {rel.lower(), rel.upper()}          # Windows upper-cases names: lower() alone misses ς/σ, ı/I
        if keys & seen:
            raise LibraryError("ملف التعريب يحوي ملفين بالاسم نفسه، فرفضناه.", "bad_zip", name)
        seen |= keys
        if i.file_size > (1 << 20) and i.file_size > MAX_RATIO * max(1, i.compress_size):
            raise LibraryError("ملف التعريب ينتفخ عند فكّه انتفاخاً غير طبيعي، فرفضناه.", "bad_zip", name)
        total += i.file_size
        out[rel] = i
    if total > MAX_TOTAL:
        raise LibraryError("ملف التعريب كبير جداً بعد الفك، فرفضناه.", "bad_zip", str(total))
    for rel in out:                                 # "Data/x" a file and "Data/x/y" a file below it
        parts = rel.split("/")
        for k in range(1, len(parts)):
            d = "/".join(parts[:k])
            if {d.lower(), d.upper()} & seen:
                raise LibraryError("ملف التعريب يحوي ملفاً ومجلداً بالاسم نفسه، فرفضناه.", "bad_zip", rel)
    return out


# ---------------------------------------------------------------- which file types a translation may write (1.3.3)
# Programs are never written into a game folder, whatever the catalog says. Code that a game or its loader runs by
# itself is written only where the entry's kind needs it: today only the Unity route of a "copy" entry (BepInEx under
# BepInEx/, its doorstop proxy winhttp.dll at the top, the IL2CPP runtime under dotnet/). A "mod" or a "build" entry
# writes no code at all. Ren'Py (.rpy/.rpyc), RPG Maker (.js), Lua and Python: no published translation ships them, so
# they are refused until one does (that needs a new app release). Checked before anything is written (installer), and
# by tools/check_catalog.py on the entry's own file lists (docs/catalog.md, "File types").
PROGRAM_EXT = frozenset({
    ".exe", ".com", ".scr", ".pif", ".bat", ".cmd", ".msi", ".msp", ".mst", ".ps1", ".psm1", ".psd1", ".ps1xml",
    ".psc1", ".vbs", ".vbe", ".jse", ".wsf", ".wsh", ".wsc", ".hta", ".lnk", ".url", ".scf", ".reg", ".cpl", ".msc",
    ".inf", ".sys", ".drv", ".ocx", ".jar", ".application", ".appref-ms", ".gadget", ".appx", ".appxbundle", ".msix",
    ".msixbundle", ".appinstaller", ".chm", ".settingcontent-ms", ".library-ms", ".search-ms", ".xll", ".xbap",
    ".diagcab"})
CODE_EXT = frozenset({
    ".dll", ".so", ".dylib", ".asi", ".node", ".pyd", ".py", ".pyc", ".pyo", ".pyw", ".pyz", ".rpy", ".rpyc", ".rpym",
    ".rpymc", ".js", ".mjs", ".cjs", ".lua", ".luac", ".class"})
# kind -> {code extension: where it may go}; "folder/" = anywhere inside that top folder, else one exact path
CODE_PLACES: dict[str, dict[str, tuple[str, ...]]] = {
    "copy": {".dll": ("bepinex/", "dotnet/", "winhttp.dll")},
}
FILE_TYPE_AR = "ملف التعريب يحوي برنامجاً أو ملفاً من نوع لا نسمح به، فرفضناه ولم نغيّر شيئاً."


def file_ext(rel: str) -> str:
    """The last suffix of the file's name, lower-cased ('.dll'; '' without a dot)."""
    name = rel.replace("\\", "/").rsplit("/", 1)[-1].lower()
    i = name.rfind(".")
    return name[i:] if i >= 0 else ""


def file_type_problem(kind: str, paths) -> str:
    """The first of ``paths`` (relative, as written) that an entry of this install kind may not write; '' if none."""
    places = CODE_PLACES.get(kind, {})
    for rel in paths:
        ext = file_ext(rel)
        if ext in PROGRAM_EXT:
            return str(rel)
        if ext in CODE_EXT:
            low = str(rel).replace("\\", "/").lower()
            if not any(low.startswith(p) if p.endswith("/") else low == p for p in places.get(ext, ())):
                return str(rel)
    return ""


def check_file_types(kind: str, paths) -> None:
    """Raise (before any write) when the translation would put a program, or code its kind does not need, in place."""
    bad = file_type_problem(kind, paths)
    if bad:
        raise LibraryError(FILE_TYPE_AR, "file_type", bad)
