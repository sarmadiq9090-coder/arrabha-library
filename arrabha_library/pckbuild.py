"""«ابنِ ملف اللغة من نسختك» (install kind ``build``, docs/catalog.md "One-click installs"): a translation published
as a patch over the player's OWN game file, never the game's files themselves. Format ``ctbar1`` is the one the
published Click the Button installer embeds (the same bytes, published beside it as a plain data file); this module
does what that installer does, in the app, without running anything:

* the game file must have exactly the sha256 the patch was made from (one Steam build); anything else is refused
  before a single write;
* the compressed entries the patch copies from are decoded from the player's file (RSCC zstd blocks, compressed
  GDScript), each decoded buffer checked against its sha256 in the patch;
* the copy / literal operations build the new file in memory, checked against the patch's target sha256.

The caller (installer.py) then backs up the original, journals and writes, like any other install.

Patch (raw deflate of): ``CTBAR1\\0\\0``, orig sha256 (32) + orig size (int64), target sha256 (32) + target size
(int64), source count (int32), per source: offset (int64), size (uint32), kind (uint32: 1 RSCC, 2 GDSC), decoded length
(uint32), sha256 (32); op count (int32); ops: ``C`` offset (int64) length (int32) = copy from the "virtual" input (the
original file followed by every decoded source), ``L`` length (int32) + bytes = literal."""
from __future__ import annotations

import hashlib
import struct
import zlib
from dataclasses import dataclass, field

from . import zstd

MAGIC = b"CTBAR1\x00\x00"
MAX_PLAIN = 64 << 20              # the inflated patch (today ~0.3 MiB)
MAX_TARGET = 2 << 30              # the built game file
MAX_SOURCES = 10000


class PatchError(ValueError):
    pass


@dataclass
class Patch:
    plain: bytes = b""
    orig_sha: str = ""
    orig_size: int = 0
    target_sha: str = ""
    target_size: int = 0
    sources: list[tuple[int, int, int, int, str]] = field(default_factory=list)   # off, size, kind, length, sha256
    ops_start: int = 0
    op_count: int = 0


def inflate(raw: bytes) -> bytes:
    """The patch file as published: raw deflate (no zlib header), at most :data:`MAX_PLAIN` once inflated."""
    try:
        d = zlib.decompressobj(-15)
        plain = d.decompress(raw, MAX_PLAIN + 1)
        if len(plain) > MAX_PLAIN or d.unconsumed_tail:
            raise PatchError("patch too large")
        if not d.eof:
            raise PatchError("patch truncated")
        return plain
    except zlib.error as e:
        raise PatchError(f"patch not deflate: {e}") from e


def load(raw: bytes) -> Patch:
    """Parse (and bounds-check) a ``ctbar1`` patch."""
    b = inflate(raw)
    if b[:8] != MAGIC:
        raise PatchError("not a CTBAR1 patch")
    try:
        p = Patch()
        p.plain = b
        i = 8
        p.orig_sha, p.orig_size = b[i:i + 32].hex(), struct.unpack_from("<q", b, i + 32)[0]
        i += 40
        p.target_sha, p.target_size = b[i:i + 32].hex(), struct.unpack_from("<q", b, i + 32)[0]
        i += 40
        (ns,) = struct.unpack_from("<i", b, i)
        i += 4
        if not 0 <= ns <= MAX_SOURCES or not 0 < p.orig_size <= MAX_TARGET or not 0 < p.target_size <= MAX_TARGET:
            raise PatchError("patch header out of range")
        for _ in range(ns):
            off, size, kind, dl = struct.unpack_from("<qIII", b, i)
            p.sources.append((off, size, kind, dl, b[i + 20:i + 52].hex()))
            i += 52
            if off < 0 or off + size > p.orig_size or kind not in (1, 2) or len(b) < i:
                raise PatchError("bad patch source")
        (p.op_count,) = struct.unpack_from("<i", b, i)
        p.ops_start = i + 4
        if p.op_count < 0:
            raise PatchError("bad op count")
    except struct.error as e:
        raise PatchError(f"patch truncated: {e}") from e
    return p


def _rscc(src, off: int, size: int, dst: bytearray, d_off: int, d_len: int) -> None:
    if bytes(src[off:off + 4]) != b"RSCC":
        raise PatchError("not RSCC")
    mode, bs, total = struct.unpack_from("<iii", src, off + 4)
    if mode != 2 or total != d_len or bs <= 0:          # 2 = zstd
        raise PatchError("unexpected RSCC")
    nb = 0 if total == 0 else (total + bs - 1) // bs
    p, o = off + 16 + 4 * nb, d_off
    end = off + size
    for i in range(nb):
        (cs,) = struct.unpack_from("<i", src, off + 16 + 4 * i)
        want = min(bs, total - i * bs)
        if cs <= 0 or p + cs > end:
            raise PatchError("bad RSCC block")
        zstd.decompress_into(src, p, cs, dst, o, want)
        p += cs
        o += want


def _gdsc(src, off: int, size: int, dst: bytearray, d_off: int, d_len: int) -> None:
    if bytes(src[off:off + 4]) != b"GDSC":
        raise PatchError("not GDSC")
    (ds,) = struct.unpack_from("<i", src, off + 8)
    if ds != d_len:
        raise PatchError("unexpected GDSC")
    zstd.decompress_into(src, off + 12, size - 12, dst, d_off, d_len)


def build(orig: bytes, p: Patch, progress=None) -> bytes:
    """The new game file from the player's ``orig`` (which must have the patch's orig sha256: the caller checked it,
    and it is checked again here). Raises :class:`PatchError` / :class:`zstd.ZstdError` on any mismatch."""
    if len(orig) != p.orig_size or hashlib.sha256(orig).hexdigest() != p.orig_sha:
        raise PatchError("the game file is not the one the patch was made for")
    vlen = len(orig) + sum(s[3] for s in p.sources)
    virt = bytearray(vlen)
    virt[:len(orig)] = orig
    vp = len(orig)
    total = sum(s[3] for s in p.sources) or 1
    done = 0
    for n, (off, size, kind, dl, sha) in enumerate(p.sources):
        try:
            (_rscc if kind == 1 else _gdsc)(orig, off, size, virt, vp, dl)
        except (struct.error, IndexError) as e:
            raise PatchError(f"source {n} unreadable: {e}") from e
        if hashlib.sha256(memoryview(virt)[vp:vp + dl]).hexdigest() != sha:
            raise PatchError(f"decoding check failed (source {n})")
        vp += dl
        done += dl
        if progress:
            progress(done, total)
    out = bytearray(p.target_size)
    pl = p.plain
    op, ip = 0, p.ops_start
    try:
        for _ in range(p.op_count):
            t = pl[ip]
            ip += 1
            if t == 0x43:                                   # 'C'
                off, n = struct.unpack_from("<qi", pl, ip)
                ip += 12
                if off < 0 or n < 0 or off + n > vlen or op + n > p.target_size:
                    raise PatchError("bad copy")
                out[op:op + n] = virt[off:off + n]
                op += n
            elif t == 0x4C:                                 # 'L'
                (n,) = struct.unpack_from("<i", pl, ip)
                ip += 4
                if n < 0 or op + n > p.target_size or ip + n > len(pl):
                    raise PatchError("bad literal")
                out[op:op + n] = pl[ip:ip + n]
                ip += n
                op += n
            else:
                raise PatchError("bad op")
    except (struct.error, IndexError) as e:
        raise PatchError(f"patch ops truncated: {e}") from e
    if op != p.target_size:
        raise PatchError("short output")
    res = bytes(out)
    if hashlib.sha256(res).hexdigest() != p.target_sha:
        raise PatchError("the built file does not match (sha256)")
    return res
