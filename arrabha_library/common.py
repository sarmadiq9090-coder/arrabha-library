"""Shared helpers: the data folder, path checks, hashing, durable writes, search normalisation."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import unicodedata
from pathlib import Path

FILE_ATTRIBUTE_REPARSE_POINT = 0x400
# Windows device names: refused as any path part, with or without an extension (CON, NUL.txt, COM1, LPT9.dat ...)
_DEVICE = re.compile(r"^(con|prn|aux|nul|conin\$|conout\$|com[0-9¹²³]|lpt[0-9¹²³])(\..*)?$", re.IGNORECASE)
_BAD_CHARS = set('<>:"|?*') | {chr(c) for c in range(32)}


class LibraryError(RuntimeError):
    """A refusal or failure the user sees: ``ar`` is the Arabic text, ``code`` a short machine reason."""

    def __init__(self, ar: str, code: str = "error", detail: str = ""):
        super().__init__(f"{code}: {detail or ar}")
        self.ar = ar
        self.code = code
        self.detail = detail


def home() -> Path:
    """%LOCALAPPDATA%\\ArrabhaLibrary (``ARRABHA_LIBRARY_HOME`` overrides it: tests). Read at call time."""
    env = os.environ.get("ARRABHA_LIBRARY_HOME")
    if env:
        p = Path(env)
    else:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        p = Path(base) / "ArrabhaLibrary"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _known_downloads() -> Path | None:
    """Windows' own Downloads folder (FOLDERID_Downloads): right even when the user moved it (OneDrive, D:\\)."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]
        fid = GUID(0x374DE290, 0x123F, 0x4565, (ctypes.c_ubyte * 8)(0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B))
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(fid), 0, None, ctypes.byref(out)) != 0:
            return None
        try:
            return Path(out.value) if out.value else None
        finally:
            ctypes.windll.ole32.CoTaskMemFree(out)
    except (OSError, AttributeError, ValueError):
        return None


def downloads_dir() -> Path:
    """Where «نزّل الملف فقط» and the diagnostics file go by default: the real Downloads folder, created when it
    is missing; the Desktop or the home folder as a last resort. Never a folder that does not exist."""
    user = Path(os.environ.get("USERPROFILE") or Path.home())
    for p in (_known_downloads(), user / "Downloads"):
        if p is None:
            continue
        try:
            p.mkdir(parents=True, exist_ok=True)
            if p.is_dir():
                return p
        except OSError:
            continue
    for p in (user / "Desktop", user):
        if p.is_dir():
            return p
    return home()


def path_form(rel) -> str:
    """'' when ``rel`` is a plain relative path Windows opens exactly as written; else the English reason."""
    r = str(rel).replace("\\", "/")
    if not r or r.startswith("/") or ":" in r:
        return f"not a plain relative path: {rel}"
    for x in r.split("/"):
        if x in ("", ".", ".."):
            return f"not a plain relative path: {rel}"
        if x.endswith((".", " ")):
            return f"a path part ending in a dot or a space: {rel}"
        if "~" in x:
            return f"a short (8.3) name or a tilde in the path: {rel}"
        # "CON .txt": Windows before 11 drops the spaces before an extension and opens the device
        if _DEVICE.match(x) or _DEVICE.match(x.split(".", 1)[0].rstrip(" ")) or any(c in _BAD_CHARS for c in x):
            return f"a reserved name or character in the path: {rel}"
        if len(x.encode("utf-8")) > 240:            # NTFS / ext4 allow 255, less our ".arrabha-tmp" suffix
            return f"a path part longer than 240 bytes: {rel}"
    if len(r.encode("utf-8")) > 1000:
        return f"a path longer than 1000 bytes: {rel}"
    return ""


def norm_rel(rel: str) -> str:
    return str(rel).replace("\\", "/")


def is_reparse(p: Path) -> bool:
    """A symlink, junction or any other reparse point."""
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT)


def safe_dst(root: Path, rel: str) -> Path:
    """The destination of one write or delete under ``root`` after every check, right before it is touched: a plain
    path form, no link / junction anywhere from ``root`` down, the real parent inside the real root, and the resolved
    relative path equal to the one written. Raises :class:`LibraryError`; reads only."""
    why = path_form(rel)
    if why:
        raise LibraryError("مسار غير آمن في ملفات التعريب، لم نغيّر شيئاً.", "unsafe_path", why)
    root = Path(root)
    if is_reparse(root):
        raise LibraryError("مجلد اللعبة رابط أو اختصار (junction)، لا نكتب فيه.", "unsafe_path", str(root))
    parts = norm_rel(rel).split("/")
    cur = root
    for x in parts:
        cur = cur / x
        try:
            link = is_reparse(cur)
        except NotADirectoryError:              # a file where a folder is needed: nothing below it (as on Windows)
            break
        except OSError as e:
            raise LibraryError("مسار في مجلد اللعبة لا يمكن فحصه، لم نغيّر شيئاً.", "unsafe_path", f"{rel}: {e}") from e
        if link:
            raise LibraryError("في مجلد اللعبة رابط أو اختصار (junction)، لا نكتب عبره.", "unsafe_path", rel)
    dst = root.joinpath(*parts)
    real_root = os.path.normcase(os.path.realpath(root))
    real_parent = os.path.normcase(os.path.realpath(dst.parent))
    try:
        inside = os.path.commonpath([real_root, real_parent]) == real_root
    except ValueError:
        inside = False
    if not inside:
        raise LibraryError("مسار خارج مجلد اللعبة، لم نغيّر شيئاً.", "unsafe_path", rel)
    sub = os.path.relpath(real_parent, real_root).replace("\\", "/")
    real_rel = dst.name if sub == "." else f"{sub}/{dst.name}"
    if real_rel.lower() != "/".join(parts).lower():
        raise LibraryError("مسار يشير إلى مكان آخر، لم نغيّر شيئاً.", "unsafe_path", f"{rel} -> {real_rel}")
    return dst


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def write_durable(p: Path, text: str) -> None:
    """Write ``text`` to ``p`` via a temp file, fsync, then an atomic replace."""
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)


def write_json(p: Path, obj) -> None:
    write_durable(p, json.dumps(obj, ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- search
_DIACRITICS = re.compile("[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ؤ": "و", "ئ": "ي", "ى": "ي", "ة": "ه", "ء": ""})


def fold(text: str) -> str:
    """Search form: NFKC, case-folded, Arabic diacritics / tatweel removed, hamza and alef forms unified."""
    t = unicodedata.normalize("NFKC", str(text or ""))
    t = _DIACRITICS.sub("", t).translate(_FOLD).casefold()
    return re.sub(r"\s+", " ", t).strip()


# ---------------------------------------------------------------- Windows' path length limit
MAX_PATH_CHARS = 259                     # MAX_PATH (260) minus the terminating NUL
LONG_PATH_AR = ("مسار أحد ملفات التعريب أطول مما يسمح به ويندوز ({n} حرفاً، والحد {limit}). انقل اللعبة إلى مجلد "
                "أقصر (مثل D:\\Games) أو فعّل «المسارات الطويلة» في ويندوز، ثم أعد المحاولة.")


def long_paths_enabled() -> bool:
    """Windows' «LongPathsEnabled» (off by default): only then may a file path be longer than 259 characters.
    Elsewhere (tests on Linux) there is no such limit."""
    if os.name != "nt":
        return True
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as k:
            return winreg.QueryValueEx(k, "LongPathsEnabled")[0] == 1
    except OSError:
        return False


def path_too_long(p: Path, rel: str) -> LibraryError | None:
    """The error to raise when ``p`` failed only because Windows refuses its length (not an antivirus)."""
    n = len(str(p))
    if n > MAX_PATH_CHARS and not long_paths_enabled():
        return LibraryError(LONG_PATH_AR.format(n=n, limit=MAX_PATH_CHARS), "path_too_long", rel)
    return None
