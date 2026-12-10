"""WCAG 2.2 AA (4.5:1) for every text/background token pair of style.css, light and dark."""
import re
import unittest
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "arrabha_library" / "web" / "style.css").read_text(encoding="utf-8")
PAIRS = [("ink", "paper"), ("ink", "card"), ("soft", "paper"), ("soft", "card"), ("on-forest", "forest"),
         ("accent-text", "paper"), ("accent-text", "card"), ("on-lime", "lime"), ("on-sun", "sun"),
         ("on-rose", "rose"), ("on-mist", "mist"), ("bad", "card"), ("ink", "bad-bg"), ("ink", "ok-bg"),
         ("cover-ink", "cover-a"), ("cover-ink", "cover-b"), ("card", "bad"), ("soft", "mist"),
         ("warn-ink", "card"), ("warn-ink", "paper"), ("bad", "paper")]


def tokens(block: str) -> dict:
    return dict(re.findall(r"--([a-z-]+):(#[0-9a-fA-F]{6})", block))


def lum(h: str) -> float:
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def ratio(a: str, b: str) -> float:
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


class Contrast(unittest.TestCase):
    def test_pairs(self):
        light = tokens(CSS.split("@media (prefers-color-scheme:dark)")[0])
        dark = {**light, **tokens(CSS.split("@media (prefers-color-scheme:dark)")[1].split("}}")[0])}
        for name, t in (("light", light), ("dark", dark)):
            for fg, bg in PAIRS:
                self.assertGreaterEqual(ratio(t[fg], t[bg]), 4.5, f"{name}: {fg} on {bg} = {ratio(t[fg], t[bg]):.2f}")
        self.assertGreaterEqual(ratio("#2f3b33", "#eef1ea"), 4.5)      # the idle sticker (fixed colours)
