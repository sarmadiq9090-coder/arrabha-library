r"""The catalog's Ed25519 signing key (docs/catalog.md, "Signature"). Stdlib only; runs from any checkout.

    python tools/catalog_key.py new
        a new key pair: the PRIVATE seed (base64) goes ONLY into the GitHub secret CATALOG_SIGNING_KEY, the public
        key (base64) into CATALOG_PUBKEYS in arrabha_library/catalog.py
    python tools/catalog_key.py sign <catalog.json> [<out.sig>]
        signs the exact bytes of <catalog.json> with the seed in env CATALOG_SIGNING_KEY; writes <catalog.json>.sig
        by default (one base64 line)
    python tools/catalog_key.py verify <catalog.json> <pubkey-b64> [<sig>]
        exit 0 when <sig> (default <catalog.json>.sig) holds a valid signature by <pubkey-b64>, else 1
"""
from __future__ import annotations

import argparse
import base64
import binascii
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from arrabha_library import ed25519  # noqa: E402

ENV = "CATALOG_SIGNING_KEY"


def _b64(text: str, n: int, what: str) -> bytes:
    try:
        b = base64.b64decode(text.strip(), validate=True)
    except (binascii.Error, ValueError):
        b = b""
    if len(b) != n:
        raise SystemExit(f"error: {what} is not base64 of {n} bytes")
    return b


def cmd_new(_a) -> int:
    seed = secrets.token_bytes(32)
    pub = ed25519.public_key(seed)
    print("PRIVATE — put it ONLY in the GitHub secret CATALOG_SIGNING_KEY, never in a file or chat:")
    print("  " + base64.b64encode(seed).decode("ascii"))
    print()
    print("Public key — paste it into CATALOG_PUBKEYS in arrabha_library/catalog.py:")
    print("  " + base64.b64encode(pub).decode("ascii"))
    return 0


def cmd_sign(a) -> int:
    env = os.environ.get(ENV, "")
    if not env.strip():
        raise SystemExit(f"error: env {ENV} is empty (the base64 private seed)")
    seed = _b64(env, 32, ENV)                      # never echo the value itself
    src = Path(a.catalog)
    out = Path(a.out) if a.out else src.with_name(src.name + ".sig")
    raw = src.read_bytes()
    sig = ed25519.sign(seed, raw)
    pub = ed25519.public_key(seed)
    if not ed25519.verify(pub, raw, sig):          # cannot happen; refuse to publish a bad .sig all the same
        raise SystemExit("error: the new signature does not verify")
    out.write_bytes(base64.b64encode(sig) + b"\n")
    print(f"signed {src} ({len(raw)} bytes) -> {out}; public key {base64.b64encode(pub).decode('ascii')}")
    return 0


def cmd_verify(a) -> int:
    src = Path(a.catalog)
    sigp = Path(a.sig) if a.sig else src.with_name(src.name + ".sig")
    pub = _b64(a.pubkey, 32, "the public key")
    try:
        raw = src.read_bytes()
        text = sigp.read_bytes().decode("ascii")
    except (OSError, UnicodeDecodeError) as e:
        print(f"BAD: {e}")
        return 1
    for line in text.splitlines():                 # one signature per line (two during a key rotation)
        try:
            sig = base64.b64decode(line.strip(), validate=True)
        except (binascii.Error, ValueError):
            continue
        if line.strip() and ed25519.verify(pub, raw, sig):
            print(f"OK: {sigp} signs {src}")
            return 0
    print(f"BAD: {sigp} is not a valid signature of {src} by this key")
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="catalog_key.py", description="Ed25519 signing of the catalog")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("new", help="print a new private seed and its public key").set_defaults(fn=cmd_new)
    s = sub.add_parser("sign", help=f"sign a catalog with the seed in env {ENV}")
    s.add_argument("catalog")
    s.add_argument("out", nargs="?")
    s.set_defaults(fn=cmd_sign)
    v = sub.add_parser("verify", help="check a catalog's .sig against a public key (exit 0/1)")
    v.add_argument("catalog")
    v.add_argument("pubkey")
    v.add_argument("sig", nargs="?")
    v.set_defaults(fn=cmd_verify)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
