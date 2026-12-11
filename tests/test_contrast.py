"""WCAG 2.2 AA (4.5:1) for every text/background token pair of style.css, light and dark."""
import re
import unittest
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "arrabha_library" / "web" / "style.css").read_text(encoding="utf-8")
PAIRS = [("ink", "bg"), ("ink", "card"), ("ink", "head"), ("ink", "side"), ("muted", "bg"), ("muted", "card"),
         ("muted", "side"), ("muted", "head"), ("muted", "idle-bg"), ("muted", "accent-soft"), ("accent-text", "bg"),
         ("accent-text", "card"), ("accent-text", "side"), ("accent-text", "accent-soft"), ("on-accent", "accent"),
         ("on-go", "go"), ("ok-fg", "ok-bg"), ("run-fg", "run-bg"), ("need-fg", "need-bg"), ("bad-fg", "bad-bg"),
         ("idle-fg", "idle-bg"), ("ok-fg", "card"), ("ok-fg", "bg"), ("need-fg", "card"), ("need-fg", "bg"),
         ("run-fg", "card"), ("bad-fg", "card"), ("card", "bad-fg"), ("card", "ink"), ("ink", "accent-soft"),
         ("ink", "ok-bg"), ("ink", "run-bg"), ("ink", "need-bg"), ("ink", "bad-bg"), ("ink", "idle-bg"),
         ("cover-ink", "cover-a"), ("cover-ink", "cover-b"), ("toast-fg", "toast-bg")]
NON_TEXT = [("line", "bg"), ("line", "card"), ("accent", "bg"), ("accent", "card"), ("focus", "bg"), ("focus", "card"),
            ("go", "card")]          # WCAG 1.4.11: control borders, the focus ring, filled buttons (3:1)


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
            for fg, bg in NON_TEXT:
                self.assertGreaterEqual(ratio(t[fg], t[bg]), 3.0, f"{name}: {fg} on {bg} = {ratio(t[fg], t[bg]):.2f}")
        self.assertGreaterEqual(ratio("#ffffff", "#13212a"), 4.5)      # the menu-key knob of the before / after slider
