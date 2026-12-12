"""Arrabha Library: the safety check of a translation zip before anything is written.

Kept apart from installer.py so it can be read and tested on its own; installer re-exports these names."""
from __future__ import annotations

import hashlib
import stat
import zipfile

from .common import LibraryError, path_form
from .loaderpins import PINS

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
# itself is written only where the entry's kind needs it: today only the Unity route of a "copy" entry. There the
# loader (doorstop's winhttp.dll and its config at the top, BepInEx/core, BepInEx/patchers, dotnet/, the XUnity plugin
# folders) must be byte for byte one of the official releases «عرّبها» ships (loaderpins.PINS, by sha256); only a
# translator's own plugin (a .dll under BepInEx/plugins/ outside those folders) is unpinned code, covered by the
# catalog review (and by the publisher signature once it is required). A "mod" or a "build" entry writes no code.
# Ren'Py, RPG Maker, Lua, Python, Electron: no published translation ships them, so they are refused until one does
# (a new app release). Checked before anything is written into the game folder (installer), and by
# tools/check_catalog.py (docs/catalog.md, "File types").
PROGRAM_EXT = frozenset({
    ".exe", ".com", ".scr", ".pif", ".bat", ".cmd", ".msi", ".msp", ".mst", ".ps1", ".psm1", ".psd1", ".ps1xml",
    ".psc1", ".vbs", ".vbe", ".jse", ".wsf", ".wsh", ".wsc", ".wsb", ".sct", ".hta", ".lnk", ".url", ".scf", ".reg",
    ".cpl", ".msc", ".inf", ".sys", ".drv", ".ocx", ".jar", ".application", ".appref-ms", ".gadget", ".appx",
    ".appxbundle", ".msix", ".msixbundle", ".appinstaller", ".chm", ".settingcontent-ms", ".library-ms", ".search-ms",
    ".xll", ".xbap", ".diagcab", ".pyw", ".pyz", ".pyzw", ".pyc", ".iso", ".img", ".vhd", ".vhdx"})
CODE_EXT = frozenset({
    ".dll", ".so", ".dylib", ".asi", ".node", ".pyd", ".py", ".pyo", ".rpy", ".rpyc", ".rpym", ".rpymc", ".rpa",
    ".rvdata", ".rvdata2", ".rxdata", ".js", ".mjs", ".cjs", ".html", ".htm", ".asar", ".lua", ".luac", ".class"})
# DLL names Windows or a game loads from the game folder by themselves (proxy / hijack names): refused at any depth
# unless the file is a pinned loader file at its pinned path
PROXY_DLLS = frozenset({"winhttp.dll", "version.dll", "dinput8.dll", "winmm.dll", "dxgi.dll", "d3d11.dll",
                        "xinput1_3.dll", "dsound.dll"})
# copy, the Unity route: every file here (any type) must be a pinned loader file
LOADER_TOP = frozenset({"winhttp.dll", "doorstop_config.ini", ".doorstop_version"})
LOADER_DIRS = ("dotnet/", "bepinex/core/", "bepinex/patchers/")
PLUGINS = "bepinex/plugins/"
FILE_TYPE_AR = "ملف التعريب يحوي برنامجاً أو ملفاً من نوع لا نسمح به، فرفضناه ولم نغيّر شيئاً."


PINNED: dict[str, frozenset[str]] = {k.lower(): frozenset(v) for k, v in PINS.items()}
PINNED_PLUGIN_DIRS = tuple(sorted({"/".join(k.split("/")[:3]) + "/" for k in PINNED if k.startswith(PLUGINS)
                                   and k.count("/") >= 3}))


def file_ext(rel: str) -> str:
    """The last suffix of the file's name, lower-cased ('.dll'; '' without a dot)."""
    name = rel.replace("\\", "/").rsplit("/", 1)[-1]
    i = name.rfind(".")
    return name[i:].lower() if i >= 0 else ""


def _ext_forms(ext: str) -> set[str]:
    """What Windows may take the suffix for: lower, casefold and upper-then-lower ('.ſcr' upper-cases to '.SCR')."""
    return {ext.lower(), ext.casefold(), ext.upper().lower()}


def _loader_zone(low: str) -> bool:
    return low in LOADER_TOP or low.startswith(LOADER_DIRS) or low.startswith(PINNED_PLUGIN_DIRS)


def file_type_problem(kind: str, paths) -> str:
    """The first of ``paths`` (relative, as written) that an entry of this install kind may not write; '' if none.
    By name only: the pinned loader files' bytes are checked by :func:`loader_problem`."""
    for rel in paths:
        rel = str(rel)
        low = rel.replace("\\", "/").lower()
        ext = file_ext(rel)
        forms = _ext_forms(ext)
        if not ext.isascii() or forms & PROGRAM_EXT:
            return rel                                  # a suffix Windows could read as a program's
        if kind == "copy" and low in PINNED:
            continue                                    # a loader file at its own path: its bytes are checked later
        if kind == "copy" and _loader_zone(low):
            return rel                                  # the loader's own places hold the loader only
        if low.rsplit("/", 1)[-1] in PROXY_DLLS:
            return rel
        if forms & CODE_EXT and not (kind == "copy" and ".dll" in forms and low.startswith(PLUGINS)):
            return rel                                  # code, and not a translator's plugin of a copy entry
    return ""


def loader_problem(kind: str, sums: dict) -> str:
    """The first of ``sums`` ({rel: sha256}) at a pinned loader path whose bytes are not one of the official ones."""
    if kind != "copy":
        return ""
    for rel, sha in sums.items():
        want = PINNED.get(str(rel).replace("\\", "/").lower())
        if want is not None and str(sha).lower() not in want:
            return str(rel)
    return ""


def check_file_types(kind: str, paths) -> None:
    """Raise (before any write) when the translation would put a program, or code its kind does not need, in place."""
    bad = file_type_problem(kind, paths)
    if bad:
        raise LibraryError(FILE_TYPE_AR, "file_type", bad)


def check_loader(kind: str, sums: dict) -> None:
    """Raise (before any write into the game folder) when a loader file is not the official release's."""
    bad = loader_problem(kind, sums)
    if bad:
        raise LibraryError(FILE_TYPE_AR, "file_type", "not the pinned loader file: " + bad)


def zip_sums(zf: zipfile.ZipFile, members: dict[str, zipfile.ZipInfo], kind: str) -> dict[str, str]:
    """{rel: sha256} of the members at pinned loader paths (read from the zip; nothing written)."""
    out = {}
    for rel, info in members.items():
        if kind == "copy" and rel.lower() in PINNED:
            h = hashlib.sha256()
            with zf.open(info) as f:
                for blk in iter(lambda: f.read(1 << 20), b""):
                    h.update(blk)
            out[rel] = h.hexdigest()
    return out
