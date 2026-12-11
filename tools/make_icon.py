r"""Draw the Arrabha Library icon (owner 2026-12-11: a new icon in the family of Arrabha's new icon, no letter).

The family: Arrabha's rounded tile with a light rim, a soft top highlight and warm-white + amber marks. The Library
keeps that craft but says "a shelf of Arabized games": three game cases standing on a shelf, the widest one carrying
Arrabha's play mark pointing left (right-to-left), the last one amber and leaning. Its tile is a deeper teal-blue so
the two apps stay apart at 16 px when they sit side by side on the taskbar.

Three detail tiers: 64 px and up get the full depth (gradients, soft shadows, inner highlight); 32-48 px drop the
tile shadow; 16, 20 and 24 px are drawn separately on whole pixels with flat fills and an opaque 1-px rim.
No text and no font: every shape is drawn here. Development tool only (needs Pillow); the app itself does not
import it.

    python tools/make_icon.py [--out arrabha_library/web/app.ico] [--preview out.png]
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ICO = ROOT / "arrabha_library" / "web" / "app.ico"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
K = 8                                                     # supersampling

CREAM, AMBER = "#faf8f3", "#f6b93b"
TILE = [(0.0, "#1d7f86"), (0.5, "#16606f"), (1.0, "#123f63")]   # teal-blue: Arrabha's emerald, one step deeper
RIM, RIM_ALPHA = "#5fb4bd", 120                                  # light edge (opaque on 16-24 px)
CASE_HI, CASE_LO = "#ffffff", "#ece4d2"                           # warm-white cases (flat CREAM on small sizes)
PLAY = "#16606f"


def _rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


# ---------------------------------------------------------------------------------------------------- helpers
def gradient(S: int, stops, angle_deg: float = 60) -> Image.Image:
    """Multi-stop linear gradient over the square (angle 90 = top to bottom); stdlib + Pillow only."""
    n = 128
    a = math.radians(angle_deg)
    dx, dy = math.cos(a), math.sin(a)
    span = 0.5 * (abs(dx) + abs(dy))
    t = Image.new("L", (n, n))
    def share(x: int, y: int) -> float:
        return min(1.0, max(0.0, ((x / (n - 1) - 0.5) * dx + (y / (n - 1) - 0.5) * dy + span) / (2 * span)))

    t.putdata([round(255 * share(x, y)) for y in range(n) for x in range(n)])
    t = t.resize((S, S), Image.BILINEAR)

    def lut(ch):
        out = []
        for i in range(256):
            v = i / 255
            for (p0, c0), (p1, c1) in zip(stops, stops[1:], strict=False):
                if v <= p1 or (p1, c1) == stops[-1]:
                    f = 0.0 if p1 == p0 else min(1.0, max(0.0, (v - p0) / (p1 - p0)))
                    out.append(round(_rgb(c0)[ch] + (_rgb(c1)[ch] - _rgb(c0)[ch]) * f))
                    break
        return out

    return Image.merge("RGBA", [t.point(lut(0)), t.point(lut(1)), t.point(lut(2)), Image.new("L", (S, S), 255)])


def corners(pts, r):
    """For each corner of a convex polygon: (tangent point in, tangent point out, centre) of its rounding arc."""
    out = []
    n = len(pts)
    for i in range(n):
        (px, py), (ax, ay), (bx, by) = pts[i], pts[i - 1], pts[(i + 1) % n]
        la, lb = math.hypot(ax - px, ay - py), math.hypot(bx - px, by - py)
        ux, uy, vx, vy = (ax - px) / la, (ay - py) / la, (bx - px) / lb, (by - py) / lb
        half = math.acos(max(-1.0, min(1.0, ux * vx + uy * vy))) / 2
        d = r / math.tan(half)
        wx, wy = ux + vx, uy + vy
        lw = math.hypot(wx, wy)
        c = (px + wx / lw * r / math.sin(half), py + wy / lw * r / math.sin(half))
        out.append(((px + ux * d, py + uy * d), (px + vx * d, py + vy * d), c))
    return out


def rounded_polygon(pts, r, steps=20):
    poly = []
    for p1, p2, c in corners(pts, r):
        a1 = math.atan2(p1[1] - c[1], p1[0] - c[0])
        a2 = math.atan2(p2[1] - c[1], p2[0] - c[0])
        da = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        poly += [(c[0] + r * math.cos(a1 + da * s / steps), c[1] + r * math.sin(a1 + da * s / steps))
                 for s in range(steps + 1)]
    return poly


def rotated_rect(box, deg, pivot):
    x0, y0, x1, y1 = box
    a = math.radians(deg)
    px, py = pivot
    return [(px + (x - px) * math.cos(a) - (y - py) * math.sin(a), py + (x - px) * math.sin(a) + (y - py) * math.cos(a))
            for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]


def paint(base: Image.Image, mask: Image.Image, fill, alpha: int = 255) -> None:
    S = base.size[0]
    layer = fill.copy() if isinstance(fill, Image.Image) else Image.new("RGBA", (S, S), _rgb(fill) + (255,))
    if alpha != 255:
        mask = mask.point(lambda v: v * alpha // 255)
    layer.putalpha(ImageChops.multiply(layer.getchannel("A"), mask))
    base.alpha_composite(layer)


def shadow(base, mask, dy, blur, alpha):
    sh = Image.new("L", base.size, 0)
    sh.paste(mask, (0, round(dy)))
    paint(base, sh.filter(ImageFilter.GaussianBlur(blur)), "#000000", alpha)


def highlight(base, mask, d, alpha):
    sh = Image.new("L", base.size, 0)
    sh.paste(mask, (0, round(d)))
    band = ImageChops.multiply(ImageChops.subtract(mask, sh).filter(ImageFilter.GaussianBlur(d * 0.35)), mask)
    paint(base, band, "#ffffff", alpha)


def rrect(S, box, r):
    m = Image.new("L", (S, S), 0)
    ImageDraw.Draw(m).rounded_rectangle(box, radius=max(1, r), fill=255)
    return m


def poly(S, pts, r):
    m = Image.new("L", (S, S), 0)
    ImageDraw.Draw(m).polygon(rounded_polygon(pts, r) if r > 0 else pts, fill=255)
    return m


# ---------------------------------------------------------------------------------------------------- the tile
TILE_SMALL = {16: (0, 3.0), 20: (1, 3.5), 24: (1, 4.5)}


def tile(size: int) -> tuple[Image.Image, bool]:
    S = size * K
    small = size in TILE_SMALL
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    pad, rad = TILE_SMALL[size] if small else (size * 0.06, size * 0.20)
    t = rrect(S, (pad * K, pad * K, S - pad * K - 1, S - pad * K - 1), rad * K)
    if size >= 64:
        shadow(im, t, S * 0.02, S * 0.025, 60)
    paint(im, t, gradient(S, TILE, 60))
    rim_w = K if small else max(K, S * 0.008)
    inner = rrect(S, (pad * K + rim_w, pad * K + rim_w, S - pad * K - 1 - rim_w, S - pad * K - 1 - rim_w),
                  rad * K - rim_w)
    paint(im, ImageChops.subtract(t, inner), RIM, 255 if small else RIM_ALPHA)
    if size >= 48:
        highlight(im, inner, S * 0.03, 60)
    return im, small


# ---------------------------------------------------------------------------------------------------- symbols
# shelf: three cases on a shelf; the first (widest) carries the play mark, the last is amber and leans on the middle
SHELF_SMALL = {
    16: dict(cases=[(3, 3, 7, 12), (8, 4, 10, 12)], lean=(11, 4, 13, 12), shelf=(2, 12, 14, 14), play=None),
    20: dict(cases=[(4, 4, 9, 15), (10, 5, 12, 15)], lean=(13, 5, 15, 15), shelf=(3, 15, 17, 17), play=None),
    24: dict(cases=[(5, 4, 11, 18), (12, 6, 15, 18)], lean=(16, 6, 18.5, 18), shelf=(4, 18, 20, 20),
             play=None),
}


def _sc(box):
    return tuple(v * K for v in box)


def shelf(im, size, small):
    S = size * K
    if small:
        g = SHELF_SMALL[size]
        cases, lean, shelf_box, play = g["cases"], g["lean"], g["shelf"], g["play"]
        cr, sr, lean_deg, pr = 0.8, 0.9, 12.0, 0.6
    else:
        u = size
        cases = [(0.21 * u, 0.20 * u, 0.42 * u, 0.70 * u), (0.45 * u, 0.26 * u, 0.58 * u, 0.70 * u)]
        lean = (0.62 * u, 0.25 * u, 0.74 * u, 0.70 * u)
        shelf_box = (0.16 * u, 0.70 * u, 0.84 * u, 0.775 * u)
        cx, cy, h = 0.315 * u, 0.40 * u, 0.075 * u
        # the play mark only where it is big enough to read (48 px and up); smaller sizes drop it, not blur it
        play = [(cx - h * 0.95, cy), (cx + h * 0.75, cy - h), (cx + h * 0.75, cy + h)] if size >= 48 else None
        cr, sr, lean_deg, pr = 0.03 * u, 0.025 * u, 13.0, 0.018 * u
    masks = []
    for b in cases:
        masks.append(rrect(S, _sc(b), cr * K))
    if lean_deg:
        pts = rotated_rect(_sc(lean), lean_deg, (lean[2] * K, lean[3] * K))
        lm = poly(S, pts, cr * K)
    else:
        lm = rrect(S, _sc(lean), cr * K)
    if not small:
        for m in masks + [lm]:
            shadow(im, m, S * 0.01, S * 0.014, 90 if size >= 48 else 60)
    case_fill = gradient(S, [(0, CASE_HI), (1, CASE_LO)], 80) if not small else CREAM
    for m in masks:
        paint(im, m, case_fill)
    paint(im, lm, AMBER if small else gradient(S, [(0, "#ffd57a"), (1, "#ec9a26")], 80))
    if play:
        paint(im, poly(S, [(x * K, y * K) for x, y in play], pr * K), PLAY)
    paint(im, rrect(S, _sc(shelf_box), sr * K), CREAM)


def draw(size: int) -> Image.Image:
    im, small = tile(size)
    shelf(im, size, small)
    return im.resize((size, size), Image.LANCZOS)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ICO))
    ap.add_argument("--preview")
    a = ap.parse_args(argv)
    imgs = [draw(s) for s in SIZES]
    imgs[-1].save(a.out, format="ICO", sizes=[(s, s) for s in SIZES], append_images=imgs[:-1])
    if a.preview:
        W = sum((s * 3 if s <= 64 else s) + 8 for s in SIZES)
        out = Image.new("RGBA", (W, 540), (243, 243, 243, 255))
        out.paste(Image.new("RGBA", (W, 270), (32, 32, 32, 255)), (0, 270))
        x = 0
        for s, im in zip(SIZES, imgs, strict=True):
            z = im.resize((s * 3, s * 3), Image.NEAREST) if s <= 64 else im
            out.alpha_composite(z, (x, 4))
            out.alpha_composite(z, (x, 274))
            x += z.size[0] + 8
        out.save(a.preview)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
