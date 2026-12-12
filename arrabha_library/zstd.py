"""A minimal Zstandard (RFC 8878) frame decoder, pure Python (the app is stdlib-only on Python 3.12, which has no
zstd module). It exists for one job: decoding the compressed entries of a player's OWN game file (Godot RSCC blocks
and compressed GDScript) while building a translation from it (``pckbuild.py``). No dictionaries, no checksums read.
A port of the decoder the published Click the Button installer carries; every buffer it decodes there is checked
against a SHA-256 from the patch, so a decoding fault fails closed (nothing is written)."""
from __future__ import annotations

LL_BASE = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 20, 22, 24, 28, 32, 40, 48, 64, 128, 256, 512,
           1024, 2048, 4096, 8192, 16384, 32768, 65536)
LL_BITS = (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 3, 3, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15,
           16)
ML_BASE = (3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31,
           32, 33, 34, 35, 37, 39, 41, 43, 47, 51, 59, 67, 83, 99, 131, 259, 515, 1027, 2051, 4099, 8195, 16387, 32771,
           65539)
ML_BITS = (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2,
           2, 3, 3, 4, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16)
LL_DEF = (4, 3, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 1, 1, 1, 2, 2, 2, 2, 2, 2, 2, 2, 2, 3, 2, 1, 1, 1, 1, 1, -1, -1, -1, -1)
ML_DEF = (1, 4, 3, 2, 2, 2, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
          1, 1, 1, 1, 1, 1, 1, 1, 1, -1, -1, -1, -1, -1, -1, -1)
OF_DEF = (1, 1, 1, 1, 1, 1, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, -1, -1, -1, -1, -1)
MAGIC = 0xFD2FB528


class ZstdError(ValueError):
    pass


def _u32(s, p: int) -> int:
    if p + 4 > len(s):
        raise ZstdError("zstd: truncated")
    return s[p] | s[p + 1] << 8 | s[p + 2] << 16 | s[p + 3] << 24


class _Back:
    """A backward bit stream (read from its end, RFC 8878 4.1): ``off`` bits are left; bits below 0 read as zero."""
    __slots__ = ("s", "start", "n", "off", "c", "cb")

    def __init__(self, src, start: int, length: int):
        if length <= 0 or start + length > len(src):
            raise ZstdError("zstd: empty or truncated bitstream")
        last = src[start + length - 1]
        if last == 0:
            raise ZstdError("zstd: bitstream without end mark")
        self.s, self.start, self.n = src, start, length
        self.off = length * 8 - 8 + last.bit_length() - 1
        self.c, self.cb = 0, 1 << 62           # cached 64 bits from bit cb (none yet)

    def peek(self, off: int, n: int) -> int:
        """The n bits [off, off + n) (off may be negative: zeros below the start)."""
        lo = off if off > 0 else 0
        if lo < self.cb or off + n > self.cb + 64:
            top = min(self.n, (off + n + 7) >> 3)
            sb = max(0, top - 8)
            self.c = int.from_bytes(self.s[self.start + sb:self.start + top], "little")
            self.cb = sb * 8
        if off >= 0:
            return (self.c >> (off - self.cb)) & ((1 << n) - 1)
        return (self.c << -off) & ((1 << n) - 1)

    def read(self, n: int) -> int:
        if n == 0:
            return 0
        self.off -= n
        return self.peek(self.off, n)


class _Fse:
    __slots__ = ("log", "sym", "bits", "base")

    def __init__(self, log, sym, bits, base):
        self.log, self.sym, self.bits, self.base = log, sym, bits, base


def _build_fse(norm, count: int, log: int) -> _Fse:
    size = 1 << log
    high = size - 1
    sym = bytearray(size)
    nxt = [0] * count
    for s in range(count):
        if norm[s] == -1:
            sym[high] = s
            high -= 1
            nxt[s] = 1
        else:
            nxt[s] = norm[s]
    pos, step, mask = 0, (size >> 1) + (size >> 3) + 3, size - 1
    for s in range(count):
        for _ in range(max(norm[s], 0)):
            sym[pos] = s
            pos = (pos + step) & mask
            while pos > high:
                pos = (pos + step) & mask
    if pos != 0:
        raise ZstdError("zstd: bad table spread")
    bits = bytearray(size)
    base = [0] * size
    for u in range(size):
        s = sym[u]
        ns = nxt[s]
        nxt[s] += 1
        b = log - (ns.bit_length() - 1)
        bits[u] = b
        base[u] = (ns << b) - size
    return _Fse(log, sym, bits, base)


def _read_le(src, ip: int, avail: int, pos: int, n: int) -> int:
    bi = pos >> 3
    v = int.from_bytes(src[ip + bi:ip + min(bi + 8, avail)], "little") if bi < avail else 0
    return (v >> (pos & 7)) & ((1 << n) - 1)


def _fse_header(src, ip: int, max_sym: int, max_log: int):
    avail = len(src) - ip
    pos = 0
    log = _read_le(src, ip, avail, pos, 4) + 5
    pos += 4
    if log > max_log:
        raise ZstdError("zstd: accuracy log too large")
    norm = [0] * (max_sym + 1)
    remaining, threshold, nb, s, prev0 = (1 << log) + 1, 1 << log, log + 1, 0, False
    while remaining > 1 and s <= max_sym:
        if prev0:
            n0 = s
            while True:
                r = _read_le(src, ip, avail, pos, 2)
                pos += 2
                if r != 3:
                    break
                n0 += 3
            n0 += r
            if n0 > max_sym:
                raise ZstdError("zstd: too many zero symbols")
            while s < n0:
                norm[s] = 0
                s += 1
        mx = (2 * threshold - 1) - remaining
        low = _read_le(src, ip, avail, pos, nb - 1)
        if low < mx:
            c = low
            pos += nb - 1
        else:
            c = _read_le(src, ip, avail, pos, nb)
            pos += nb
            if c >= threshold:
                c -= mx
        c -= 1
        remaining -= -c if c < 0 else c
        norm[s] = c
        s += 1
        prev0 = c == 0
        while remaining < threshold:
            nb -= 1
            threshold >>= 1
    if remaining != 1:
        raise ZstdError("zstd: bad distribution")
    return norm, log, s, (pos + 7) >> 3


class _Frame:
    __slots__ = ("rep", "huf", "ll", "of", "ml", "start")

    def __init__(self, start: int):
        self.rep = [1, 4, 8]
        self.huf: tuple[int, bytearray, bytearray] | None = None
        self.ll: _Fse | None = None
        self.of: _Fse | None = None
        self.ml: _Fse | None = None
        self.start = start


def _read_huffman(src, ip: int, fr: _Frame) -> int:
    hb = src[ip]
    ip += 1
    w: list[int] = []
    if hb >= 128:
        nw = hb - 127
        for i in range(nw):
            b = src[ip + i // 2]
            w.append(b >> 4 if i % 2 == 0 else b & 15)
        ip += (nw + 1) // 2
    else:
        norm, log, count, used = _fse_header(src, ip, 255, 6)
        t = _build_fse(norm, count, log)
        br = _Back(src, ip + used, hb - used)
        s1, s2 = br.read(log), br.read(log)
        while True:
            w.append(t.sym[s1])
            s1 = t.base[s1] + br.read(t.bits[s1])
            if br.off < 0:
                w.append(t.sym[s2])
                break
            w.append(t.sym[s2])
            s2 = t.base[s2] + br.read(t.bits[s2])
            if br.off < 0:
                w.append(t.sym[s1])
                break
            if len(w) > 255:
                raise ZstdError("zstd: too many weights")
        ip += hb
    total = sum(1 << (x - 1) for x in w if x > 0)
    if total == 0:
        raise ZstdError("zstd: empty Huffman table")
    max_bits = total.bit_length()
    left = (1 << max_bits) - total
    if left & (left - 1):
        raise ZstdError("zstd: bad Huffman weights")
    w.append(left.bit_length())
    if max_bits > 11:
        raise ZstdError("zstd: Huffman table too deep")
    n = len(w)
    bits = [max_bits + 1 - x if x > 0 else 0 for x in w]
    rank_count = [0] * (max_bits + 2)
    for b in bits:
        rank_count[b] += 1
    hsym, hbits = bytearray(1 << max_bits), bytearray(1 << max_bits)
    rank_idx = [0] * (max_bits + 1)
    for i in range(max_bits, 0, -1):
        rank_idx[i - 1] = rank_idx[i] + rank_count[i] * (1 << (max_bits - i))
        for k in range(rank_idx[i], rank_idx[i - 1]):
            hbits[k] = i
    for i in range(n):
        if bits[i] == 0:
            continue
        code, ln = rank_idx[bits[i]], 1 << (max_bits - bits[i])
        hsym[code:code + ln] = bytes([i]) * ln
        rank_idx[bits[i]] += ln
    fr.huf = (max_bits, hsym, hbits)
    return ip


def _huf_stream(src, ip: int, ln: int, out: bytearray, o: int, count: int, huf) -> None:
    """``count`` literals of one Huffman stream: a window of max_bits over the backward stream, a table lookup per
    symbol, the window moved down by that symbol's length (the C reference's ``state`` loop, unrolled)."""
    max_bits, hsym, hbits = huf
    if ln <= 0 or ip + ln > len(src):
        raise ZstdError("zstd: bad Huffman stream")
    last = src[ip + ln - 1]
    if last == 0:
        raise ZstdError("zstd: bitstream without end mark")
    off = ln * 8 - 8 + last.bit_length() - 1 - max_bits      # the initial read of max_bits
    mask = (1 << max_bits) - 1
    data = src[ip:ip + ln]
    c, cb = 0, 1 << 62
    for i in range(o, o + count):
        if off < cb or off + max_bits > cb + 64:
            lo = off if off > 0 else 0
            top = min(ln, (off + max_bits + 7) >> 3)
            sb = max(0, top - 8)
            if lo < sb * 8:
                sb = lo >> 3
            c = int.from_bytes(data[sb:top], "little")
            cb = sb * 8
        idx = ((c >> (off - cb)) if off >= cb else (c << (cb - off))) & mask
        out[i] = hsym[idx]
        off -= hbits[idx]


def _seq_table(src, ip: int, mode: int, cur: _Fse | None, default, def_log: int, max_sym: int,
               max_log: int) -> tuple[_Fse, int]:
    if mode == 0:
        return _build_fse(default, len(default), def_log), ip
    if mode == 1:
        return _Fse(0, bytes([src[ip]]), bytes(1), [0]), ip + 1
    if mode == 2:
        norm, log, count, used = _fse_header(src, ip, max_sym, max_log)
        return _build_fse(norm, count, log), ip + used
    if cur is None:
        raise ZstdError("zstd: repeat mode without a table")
    return cur, ip


def _block(src, ip: int, size: int, dst: bytearray, op: int, op_end: int, fr: _Frame) -> int:
    bend = ip + size
    if bend > len(src):
        raise ZstdError("zstd: truncated block")
    b0 = src[ip]
    ltype, sf = b0 & 3, (b0 >> 2) & 3
    if ltype in (0, 1):
        if sf in (0, 2):
            regen = b0 >> 3
            ip += 1
        elif sf == 1:
            regen = (b0 >> 4) + (src[ip + 1] << 4)
            ip += 2
        else:
            regen = (b0 >> 4) + (src[ip + 1] << 4) + (src[ip + 2] << 12)
            ip += 3
        if ltype == 0:
            lits = bytearray(src[ip:ip + regen])
            if len(lits) != regen:
                raise ZstdError("zstd: truncated literals")
            ip += regen
        else:
            lits = bytearray(bytes([src[ip]]) * regen)
            ip += 1
    else:
        if sf in (0, 1):
            v = src[ip] | src[ip + 1] << 8 | src[ip + 2] << 16
            regen, csize, streams = (v >> 4) & 0x3FF, (v >> 14) & 0x3FF, 1 if sf == 0 else 4
            ip += 3
        elif sf == 2:
            v = _u32(src, ip)
            regen, csize, streams = (v >> 4) & 0x3FFF, (v >> 18) & 0x3FFF, 4
            ip += 4
        else:
            v = _u32(src, ip) | src[ip + 4] << 32
            regen, csize, streams = (v >> 4) & 0x3FFFF, (v >> 22) & 0x3FFFF, 4
            ip += 5
        cend = ip + csize
        if ltype == 2:
            ip = _read_huffman(src, ip, fr)
        elif fr.huf is None:
            raise ZstdError("zstd: treeless literals without a table")
        lits = bytearray(regen)
        if streams == 1:
            _huf_stream(src, ip, cend - ip, lits, 0, regen, fr.huf)
        else:
            s1, s2, s3 = src[ip] | src[ip + 1] << 8, src[ip + 2] | src[ip + 3] << 8, src[ip + 4] | src[ip + 5] << 8
            p = ip + 6
            s4, seg = cend - p - s1 - s2 - s3, (regen + 3) // 4
            if s4 <= 0 or 3 * seg > regen:
                raise ZstdError("zstd: bad Huffman streams")
            _huf_stream(src, p, s1, lits, 0, seg, fr.huf)
            p += s1
            _huf_stream(src, p, s2, lits, seg, seg, fr.huf)
            p += s2
            _huf_stream(src, p, s3, lits, 2 * seg, seg, fr.huf)
            p += s3
            _huf_stream(src, p, s4, lits, 3 * seg, regen - 3 * seg, fr.huf)
        ip = cend
    c0 = src[ip]
    ip += 1
    if c0 < 128:
        nseq = c0
    elif c0 < 255:
        nseq = ((c0 - 128) << 8) + src[ip]
        ip += 1
    else:
        nseq = src[ip] + (src[ip + 1] << 8) + 0x7F00
        ip += 2
    lp = 0
    if nseq > 0:
        modes = src[ip]
        ip += 1
        ll_t, ip = _seq_table(src, ip, modes >> 6, fr.ll, LL_DEF, 6, 35, 9)
        of_t, ip = _seq_table(src, ip, (modes >> 4) & 3, fr.of, OF_DEF, 5, 31, 8)
        ml_t, ip = _seq_table(src, ip, (modes >> 2) & 3, fr.ml, ML_DEF, 6, 52, 9)
        fr.ll, fr.of, fr.ml = ll_t, of_t, ml_t
        br = _Back(src, ip, bend - ip)
        ls, os_, ms = br.read(ll_t.log), br.read(of_t.log), br.read(ml_t.log)
        rep = fr.rep
        start = fr.start
        nlits = len(lits)
        for i in range(nseq):
            ofc, llc, mlc = of_t.sym[os_], ll_t.sym[ls], ml_t.sym[ms]
            if llc > 35 or mlc > 52 or ofc > 31:
                raise ZstdError("zstd: bad code")
            ofv = (1 << ofc) + br.read(ofc)
            ml = ML_BASE[mlc] + br.read(ML_BITS[mlc])
            ll = LL_BASE[llc] + br.read(LL_BITS[llc])
            if ofv > 3:
                offset = ofv - 3
                rep[2], rep[1], rep[0] = rep[1], rep[0], offset
            else:
                idx = ofv - 1
                if ll == 0:
                    idx += 1
                if idx == 0:
                    offset = rep[0]
                else:
                    offset = rep[idx] if idx < 3 else rep[0] - 1
                    if idx > 1:
                        rep[2] = rep[1]
                    rep[1], rep[0] = rep[0], offset
            if i != nseq - 1:
                ls = ll_t.base[ls] + br.read(ll_t.bits[ls])
                ms = ml_t.base[ms] + br.read(ml_t.bits[ms])
                os_ = of_t.base[os_] + br.read(of_t.bits[os_])
            if lp + ll > nlits or op + ll + ml > op_end:
                raise ZstdError("zstd: sequence overflow")
            if ll:
                dst[op:op + ll] = lits[lp:lp + ll]
                lp += ll
                op += ll
            frm = op - offset
            if offset <= 0 or frm < start:
                raise ZstdError("zstd: bad offset")
            if offset >= ml:
                dst[op:op + ml] = dst[frm:frm + ml]
            else:                                   # an overlapping match repeats the last ``offset`` bytes
                pat = bytes(dst[frm:op])
                dst[op:op + ml] = (pat * (ml // offset + 1))[:ml]
            op += ml
    rest = len(lits) - lp
    if op + rest > op_end:
        raise ZstdError("zstd: output too large")
    dst[op:op + rest] = lits[lp:]
    return op + rest


def decompress_into(src, off: int, length: int, dst: bytearray, dst_off: int, dst_len: int) -> None:
    """Decode the zstd frames in ``src[off:off+length]`` into ``dst[dst_off:dst_off+dst_len]`` (exactly that many
    bytes, else :class:`ZstdError`). ``dst`` must already be at least that long."""
    ip, end, op, op_end = off, off + length, dst_off, dst_off + dst_len
    if end > len(src) or op_end > len(dst):
        raise ZstdError("zstd: bounds")
    while ip < end:
        magic = _u32(src, ip)
        if (magic & 0xFFFFFFF0) == 0x184D2A50:            # a skippable frame
            ip += 8 + _u32(src, ip + 4)
            continue
        if magic != MAGIC:
            raise ZstdError("zstd: bad magic")
        ip += 4
        fhd = src[ip]
        ip += 1
        fcs_flag, single, checksum, did_flag = fhd >> 6, bool(fhd & 0x20), bool(fhd & 4), fhd & 3
        if fhd & 8:
            raise ZstdError("zstd: reserved bit")
        if not single:
            ip += 1
        if did_flag:
            ds = {1: 1, 2: 2, 3: 4}[did_flag]
            if int.from_bytes(src[ip:ip + ds], "little") != 0:
                raise ZstdError("zstd: dictionary not supported")
            ip += ds
        ip += (1 if single else 0) if fcs_flag == 0 else {1: 2, 2: 4, 3: 8}[fcs_flag]
        fr = _Frame(op)
        last = False
        while not last:
            if ip + 3 > end:
                raise ZstdError("zstd: truncated block header")
            bh = src[ip] | src[ip + 1] << 8 | src[ip + 2] << 16
            ip += 3
            last = bool(bh & 1)
            btype, size = (bh >> 1) & 3, bh >> 3
            if btype == 0:
                if op + size > op_end or ip + size > end:
                    raise ZstdError("zstd: output too large")
                dst[op:op + size] = src[ip:ip + size]
                ip += size
                op += size
            elif btype == 1:
                if op + size > op_end:
                    raise ZstdError("zstd: output too large")
                dst[op:op + size] = bytes([src[ip]]) * size
                ip += 1
                op += size
            elif btype == 2:
                op = _block(src, ip, size, dst, op, op_end, fr)
                ip += size
            else:
                raise ZstdError("zstd: reserved block type")
        if checksum:
            ip += 4
    if op != op_end:
        raise ZstdError("zstd: size mismatch")


def decompress(data: bytes, size: int) -> bytes:
    """All frames of ``data``, which must decode to exactly ``size`` bytes."""
    out = bytearray(size)
    decompress_into(data, 0, len(data), out, 0, size)
    return bytes(out)
