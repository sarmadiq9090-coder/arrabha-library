"""Ed25519 (RFC 8032), pure Python, stdlib only. Used to verify the catalog's signature (``verify``); ``sign`` and
``public_key`` exist for tools/catalog_key.py and the tests. Not constant-time: fine for verifying public data and
for signing on a CI runner, not for a shared machine.

Verification is strict: a key or signature of the wrong length, a point encoding that is not canonical (y >= p, or
x = 0 with the sign bit set) or not on the curve, a scalar S >= L, and a public key of small order are all refused.
The check is the cofactorless one: encode([S]B - [k]A) must equal R byte for byte."""
from __future__ import annotations

import hashlib

__all__ = ("verify", "sign", "public_key", "SIG_LEN", "KEY_LEN")

SIG_LEN = 64
KEY_LEN = 32

P = 2 ** 255 - 19
L = 2 ** 252 + 27742317777372353535851937790883648493
D = (-121665 * pow(121666, P - 2, P)) % P
D2 = (2 * D) % P
SQRT_M1 = pow(2, (P - 1) // 4, P)

# extended homogeneous coordinates (X, Y, Z, T), x = X/Z, y = Y/Z, x*y = T/Z
_ZERO = (0, 1, 1, 0)
_BY = (4 * pow(5, P - 2, P)) % P


def _recover_x(y: int, sign: int) -> int | None:
    if y >= P:
        return None
    x2 = (y * y - 1) * pow(D * y * y + 1, P - 2, P) % P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (P + 3) // 8, P)
    if (x * x - x2) % P:
        x = x * SQRT_M1 % P
        if (x * x - x2) % P:
            return None
    if (x & 1) != sign:
        x = P - x
    return x


_bx = _recover_x(_BY, 0)
assert _bx is not None
_BX: int = _bx
B = (_BX, _BY, 1, _BX * _BY % P)


def _add(p, q):
    x1, y1, z1, t1 = p
    x2, y2, z2, t2 = q
    a = (y1 - x1) * (y2 - x2) % P
    b = (y1 + x1) * (y2 + x2) % P
    c = t1 * D2 % P * t2 % P
    d = 2 * z1 * z2 % P
    e, f, g, h = b - a, d - c, d + c, b + a
    return e * f % P, g * h % P, f * g % P, e * h % P


def _double(p):
    x1, y1, z1, _ = p
    a = x1 * x1 % P
    b = y1 * y1 % P
    c = 2 * z1 * z1 % P
    h = a + b
    e = h - (x1 + y1) * (x1 + y1) % P
    g = a - b
    f = c + g
    return e * f % P, g * h % P, f * g % P, e * h % P


def _neg(p):
    x, y, z, t = p
    return (-x) % P, y, z, (-t) % P


def _mul(s: int, p):
    q = _ZERO
    for i in range(s.bit_length() - 1, -1, -1):
        q = _double(q)
        if (s >> i) & 1:
            q = _add(q, p)
    return q


def _mul2(s: int, p, k: int, q):
    """[s]p + [k]q in one pass (Shamir's trick)."""
    pq = _add(p, q)
    r = _ZERO
    for i in range(max(s.bit_length(), k.bit_length()) - 1, -1, -1):
        r = _double(r)
        bs, bk = (s >> i) & 1, (k >> i) & 1
        if bs and bk:
            r = _add(r, pq)
        elif bs:
            r = _add(r, p)
        elif bk:
            r = _add(r, q)
    return r


def _is_zero(p) -> bool:
    x, y, z, _ = p
    return x % P == 0 and (y - z) % P == 0


def _encode(p) -> bytes:
    x, y, z, _ = p
    zi = pow(z, P - 2, P)
    x, y = x * zi % P, y * zi % P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _decode(s: bytes):
    if len(s) != 32:
        return None
    n = int.from_bytes(s, "little")
    y, sign = n & ((1 << 255) - 1), n >> 255
    x = _recover_x(y, sign)
    if x is None:
        return None
    return x, y, 1, x * y % P


def _h(*parts: bytes) -> int:
    return int.from_bytes(hashlib.sha512(b"".join(parts)).digest(), "little")


def _expand(seed: bytes) -> tuple[int, bytes]:
    if not isinstance(seed, (bytes, bytearray)) or len(seed) != 32:
        raise ValueError("an Ed25519 seed is 32 bytes")
    h = hashlib.sha512(bytes(seed)).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def public_key(seed: bytes) -> bytes:
    """The 32-byte public key of a 32-byte private seed."""
    a, _ = _expand(seed)
    return _encode(_mul(a, B))


def sign(seed: bytes, msg: bytes) -> bytes:
    """The 64-byte signature of ``msg`` with the 32-byte private ``seed``."""
    a, prefix = _expand(seed)
    pub = _encode(_mul(a, B))
    r = _h(prefix, msg) % L
    rs = _encode(_mul(r, B))
    k = _h(rs, pub, msg) % L
    s = (r + k * a) % L
    return rs + s.to_bytes(32, "little")


def verify(pub: bytes, msg: bytes, sig: bytes) -> bool:
    """True only for a valid signature of ``msg`` by ``pub`` (strict rules above). Never raises."""
    try:
        pub, msg, sig = bytes(pub), bytes(msg), bytes(sig)
    except TypeError:
        return False
    if len(pub) != KEY_LEN or len(sig) != SIG_LEN:
        return False
    s = int.from_bytes(sig[32:], "little")
    if s >= L:
        return False
    a = _decode(pub)
    if a is None or _is_zero(_double(_double(_double(a)))):     # off-curve, non-canonical or small order
        return False
    if _decode(sig[:32]) is None:                                  # R must be a canonical point encoding
        return False
    k = _h(sig[:32], pub, msg) % L
    return _encode(_mul2(s, B, k, _neg(a))) == sig[:32]
