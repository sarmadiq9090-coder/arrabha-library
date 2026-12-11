"""A cover for a game with no Steam / catalog picture: the game's own exe icon (its largest size) as a PNG. Read only:
the exe is opened as a resource file (LOAD_LIBRARY_AS_DATAFILE | AS_IMAGE_RESOURCE: never run, no code of it loaded),
only for games found on this PC, and the PNG is cached in covers/ next to the other pictures (redone when the exe
changes). The icon's bytes are decoded here in Python (a PNG icon is served as it is, after the magic check; a DIB
icon of 1/4/8/24/32 bits is converted), so no GDI handle is ever created."""
from __future__ import annotations

import json
import logging
import os
import re
import struct
import sys
import threading
import zlib
from pathlib import Path

from .common import home, write_json

log = logging.getLogger("arrabha_library")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
CAP = 1 << 20                       # the same 1 MB as a downloaded cover
MAX_DIB_SIDE = 512
SKIP = re.compile(r"unins|crash|redist|vc_?redist|dxsetup|directx|dotnet|setup|install|easyanticheat|eac_|beservice|"
                  r"battleye|cleanup|update|report|helper|prereq|ue4prereq|vcrun|physx|oalinst|touchup|cefsharp|"
                  r"python|java|unitycrash", re.IGNORECASE)
_LOCK = threading.Lock()


def _alnum(s: str) -> str:
    return re.sub(r"[^0-9a-z]+", "", s.lower())


def main_exe(game_dir: Path, detect=()) -> Path | None:
    """The exe that most likely carries the game's icon: an exe named in the catalog's ``detect``, else a top-level exe
    named like the folder, else the largest top-level exe that is not an installer / crash handler / runtime, else the
    same one or two folders down (Unreal's Binaries/Win64)."""
    game_dir = Path(game_dir)
    for x in detect or ():
        if str(x).lower().endswith(".exe"):
            p = game_dir.joinpath(*str(x).split("/"))
            if p.is_file():
                return p
    for depth in (1, 2, 3):
        exes = []
        try:
            for root, dirs, files in os.walk(game_dir):
                level = len(Path(root).relative_to(game_dir).parts)
                if level >= depth - 1:
                    dirs[:] = []
                exes += [Path(root) / f for f in files if f.lower().endswith(".exe") and not SKIP.search(f)]
                if len(exes) > 200:
                    break
        except (OSError, ValueError):
            return None
        if exes:
            want = _alnum(game_dir.name)
            same = [p for p in exes if want and _alnum(p.stem) == want]
            if same:
                return same[0]
            try:
                return max(exes, key=lambda p: p.stat().st_size)
            except OSError:
                return None
    return None


# ---------------------------------------------------------------- the icon resource (Windows)
def read_icon_resource(exe: Path) -> bytes | None:
    """The bytes of the largest RT_ICON of the exe's first RT_GROUP_ICON, or None. Patched in tests."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes as wt
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.LoadLibraryExW.restype = ctypes.c_void_p
    k32.LoadLibraryExW.argtypes = [wt.LPCWSTR, wt.HANDLE, wt.DWORD]
    k32.FreeLibrary.argtypes = [ctypes.c_void_p]
    k32.FindResourceW.restype = ctypes.c_void_p
    k32.FindResourceW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    k32.SizeofResource.restype = wt.DWORD
    k32.SizeofResource.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    k32.LoadResource.restype = ctypes.c_void_p
    k32.LoadResource.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    k32.LockResource.restype = ctypes.c_void_p
    k32.LockResource.argtypes = [ctypes.c_void_p]
    proc_t = ctypes.WINFUNCTYPE(wt.BOOL, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    k32.EnumResourceNamesW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, proc_t, ctypes.c_void_p]
    rt_icon, rt_group = ctypes.c_void_p(3), ctypes.c_void_p(14)

    h = k32.LoadLibraryExW(str(exe), None, 0x00000002 | 0x00000020)   # AS_DATAFILE | AS_IMAGE_RESOURCE: never executed
    if not h:
        return None
    try:
        first: list = []

        def on_name(_h, _t, name, _l):
            v = name or 0
            # an integer id (MAKEINTRESOURCE) or a string name; copy the string now, the pointer dies after the call
            first.append(v if v >> 16 == 0 else ctypes.wstring_at(v))
            return False
        k32.EnumResourceNamesW(h, rt_group, proc_t(on_name), None)
        if not first:
            return None
        name = first[0]
        buf = ctypes.create_unicode_buffer(name) if isinstance(name, str) else None    # kept alive until the lookups end
        key = ctypes.c_void_p(name) if buf is None else ctypes.cast(buf, ctypes.c_void_p)

        def res(name_ptr, kind) -> bytes | None:
            r = k32.FindResourceW(h, name_ptr, kind)
            if not r:
                return None
            n = k32.SizeofResource(h, r)
            g = k32.LoadResource(h, r)
            p = k32.LockResource(g) if g else None
            return ctypes.string_at(p, n) if p and 0 < n <= 4 * CAP else None
        group = res(key, rt_group)
        nid = best_entry(group or b"")
        return res(ctypes.c_void_p(nid), rt_icon) if nid else None
    finally:
        k32.FreeLibrary(h)


def best_entry(group: bytes) -> int | None:
    """The RT_ICON id of the largest image in a GRPICONDIR (width 0 = 256; then the most bits per pixel)."""
    if len(group) < 6:
        return None
    _res, kind, count = struct.unpack_from("<HHH", group, 0)
    best, best_key = None, (-1, -1)
    for i in range(min(count, 64)):
        off = 6 + 14 * i
        if off + 14 > len(group):
            break
        w, h, _colors, _r, _planes, bits, _size, nid = struct.unpack_from("<BBBBHHIH", group, off)
        k = ((w or 256) * (h or 256), bits)
        if k > best_key:
            best, best_key = nid, k
    return best if kind == 1 else None


# ---------------------------------------------------------------- DIB → PNG (pure Python)
def _png(w: int, h: int, rgba: bytes) -> bytes:
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    rows = b"".join(b"\x00" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))
    return (PNG_MAGIC + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def dib_to_png(dib: bytes) -> bytes | None:
    """An icon image in DIB form (BITMAPINFOHEADER, XOR bits, AND mask) as a PNG, or None when it is not one."""
    if len(dib) < 40:
        return None
    hs, w, h2, _planes, bpp, comp, _sz, _x, _y, used, _imp = struct.unpack_from("<IiiHHIIiiII", dib, 0)
    h = abs(h2) // 2
    if hs < 40 or comp not in (0, 3) or not (0 < w <= MAX_DIB_SIDE and 0 < h <= MAX_DIB_SIDE) or bpp not in (1, 4, 8, 24, 32):
        return None
    pal_n = (used or (1 << bpp)) if bpp <= 8 else 0
    off = hs + (12 if comp == 3 and hs == 40 else 0)
    pal = dib[off:off + 4 * pal_n]
    off += 4 * pal_n
    stride = ((w * bpp + 31) // 32) * 4
    mstride = ((w + 31) // 32) * 4
    xor, mask = dib[off:off + stride * h], dib[off + stride * h:off + stride * h + mstride * h]
    if len(xor) < stride * h:
        return None
    out = bytearray(w * h * 4)
    any_alpha = False
    for y in range(h):
        src = h - 1 - y                                  # bottom-up rows
        row = xor[src * stride:(src + 1) * stride]
        for x in range(w):
            if bpp == 32:
                b, g, r, a = row[4 * x:4 * x + 4]
                any_alpha |= a != 0
            elif bpp == 24:
                b, g, r = row[3 * x:3 * x + 3]
                a = 255
            else:
                bit = x * bpp
                idx = (row[bit >> 3] >> (8 - bpp - (bit & 7))) & ((1 << bpp) - 1)
                if 4 * idx + 3 > len(pal):
                    return None
                b, g, r = pal[4 * idx:4 * idx + 3]
                a = 255
            o = 4 * (y * w + x)
            out[o:o + 4] = bytes((r, g, b, a))
    if not (bpp == 32 and any_alpha) and len(mask) >= mstride * h:   # transparency from the AND mask
        for y in range(h):
            mrow = mask[(h - 1 - y) * mstride:(h - y) * mstride]
            for x in range(w):
                if mrow[x >> 3] >> (7 - (x & 7)) & 1:
                    out[4 * (y * w + x) + 3] = 0
    return _png(w, h, bytes(out))


def icon_png(exe: Path) -> bytes | None:
    try:
        data = read_icon_resource(exe)
    except (OSError, ValueError, AttributeError, TypeError) as e:
        log.info("exe icon: %s", e)
        return None
    if not data:
        return None
    if data[:8] == PNG_MAGIC:
        return data if len(data) <= CAP else None
    try:
        return dib_to_png(data)
    except (struct.error, ValueError, IndexError):
        return None


# ---------------------------------------------------------------- cached cover
def cover(key: str, game_dir: Path, detect=()) -> tuple[bytes, str] | None:
    """(png, "image/png") from the game's exe, cached in covers/<key>--icon.png until the exe changes; or None."""
    exe = main_exe(Path(game_dir), detect)
    if exe is None:
        return None
    try:
        st = exe.stat()
    except OSError:
        return None
    sig = {"exe": exe.name, "size": st.st_size, "mtime": int(st.st_mtime)}
    d = home() / "covers"
    meta_p, png_p = d / f"{key}--icon.json", d / f"{key}--icon.png"
    with _LOCK:
        try:
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
            if meta.get("sig") == sig:
                if not meta.get("ok"):
                    return None
                data = png_p.read_bytes()
                if data[:8] == PNG_MAGIC:
                    return data, "image/png"
        except (OSError, ValueError, AttributeError):
            pass
    data = icon_png(exe)
    with _LOCK:
        try:
            d.mkdir(parents=True, exist_ok=True)
            if data:
                tmp = png_p.with_name(png_p.name + ".tmp")
                tmp.write_bytes(data)
                tmp.replace(png_p)
            write_json(meta_p, {"sig": sig, "ok": bool(data)})
        except OSError:
            pass
    return (data, "image/png") if data else None
