"""The synthetic inputs of the zstd test vectors (tests/zstd_vectors.py): made here from a fixed seed, never game data."""
from __future__ import annotations

import random


def inputs() -> dict[str, bytes]:
    r = random.Random(20261212)
    words = [bytes(r.choice(b"abcdefghijklmnopqrstuvwxyz") for _ in range(r.randint(2, 9))) for _ in range(300)]

    def text(n: int) -> bytes:
        out = bytearray()
        while len(out) < n:
            out += r.choice(words) + r.choice([b" ", b" ", b" ", b", ", b".\n"])
        return bytes(out[:n])
    pattern = bytes(r.getrandbits(8) for _ in range(1000))
    rep = bytearray(pattern * 300)
    for _ in range(200):
        rep[r.randrange(len(rep))] = r.getrandbits(8)
    return {
        "small-text": text(200),                     # one Huffman stream
        "text": text(16000),                         # four Huffman streams, FSE sequences
        "random": bytes(r.getrandbits(8) for _ in range(2000)),   # literals stored raw / a raw block
        "zeros": bytes(5000),                        # an RLE block / RLE literals
        "repeat": bytes(rep),                        # several blocks, long and repeated offsets
        "overlap": b"ab" * 4000 + b"xyz" * 3000,     # matches overlapping their own output
    }
