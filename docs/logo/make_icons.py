"""Maatik's logo, and every icon file of the site made of it (the owner chose it on 23.12.2026: a ruled page, and the
line in ink wrapped as the model wraps a line).

    pip install cairosvg pillow && python docs/logo/make_icons.py

Three drawings of one mark: the smaller it is shown, the fewer and thicker its lines. Never edit an icon
file by hand: change the drawing here and run this again. `--check` only says which files differ."""

import io
import struct
import sys
from pathlib import Path

import cairosvg
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
NAVY, PAPER, INK, TINT = "#1e3557", "#f4efe6", "#221d16", "#dfe6f0"  # docs/DESIGN.md: accent, paper, ink, accent-tint


# ---------- the drawings, on 1024 x 1024: (path, fill, stroke, stroke width) ----------
def rect(x, y, w, h):
    return f"M{x} {y}h{w}v{h}h{-w}z"


def dot(x, y, r):
    return f"M{x - r} {y}a{r} {r} 0 1 0 {2 * r} 0a{r} {r} 0 1 0 {-2 * r} 0z"


def stroke_of_ink(x0, x1, y, t):
    """The pen's stroke: slanted ends, with a small spur at each."""
    s, h = t * .78, t / 2
    p = [("M", x0 + s, y - h), ("L", x1 - t * .12, y - h), ("Q", x1 + t * .1, y - h, x1 - t * .05, y - h + t * .17),
         ("L", x1 - s, y + h + t * .16), ("Q", x1 - s - t * .13, y + h + t * .2, x1 - s - t * .13, y + h),
         ("L", x0 + t * .12, y + h), ("Q", x0 - t * .1, y + h, x0 + t * .05, y + h - t * .17),
         ("L", x0 + s, y - h - t * .16), ("Q", x0 + s + t * .13, y - h - t * .2, x0 + s + t * .13, y - h)]
    return "".join(c + " ".join(f"{v:.1f}" for v in xy) for c, *xy in p) + "z"


def outline(x0, x1, y, h):
    """The model's outline: close to the ink, rising over what rises and dropping under what drops."""
    up = [(0, -.1), (.035, -.98), (.20, -.98), (.26, -.66), (.62, -.66), (.68, -.74), (.97, -.74), (1, -.5)]
    pts = [(x0 + (x1 - x0) * a, y + h * b) for a, b in up + [(1 - a, -b) for a, b in up]]
    return "M" + "L".join(f"{a:.1f} {b:.1f}" for a, b in pts) + "z"


def drawing(level):
    if level == "small":  # on a grid of 16, so every edge is sharp at 16 and 32
        return [(rect(128, 64, 768, 896), PAPER), (rect(256, 192, 512, 64), NAVY), (rect(192, 320, 640, 384), NAVY),
                (rect(256, 384, 512, 256), TINT), (rect(320, 448, 384, 128), INK), (rect(256, 768, 512, 64), NAVY)]
    if level == "mid":
        page, ys, dots, r, rule, wrap, ink = (200, 112, 624, 800), (244, 512, 780), (274, 750), 32, (330, 364, 28), (268, 756, 116, 24), 84
    else:
        page, ys, dots, r, rule, wrap, ink = (252, 146, 520, 732), (254, 426, 598, 770), (304, 720), 19, (346, 332, 10), (296, 728, 66, 11), 48
    out = [(rect(*page), PAPER)]
    for i, y in enumerate(ys):
        if i == 1:
            x0, x1, h, w = wrap
            out += [(outline(x0, x1, y, h), TINT, NAVY, w), (stroke_of_ink(x0 + h * .42, x1 - h * .42, y, ink), INK)]
        else:
            out += [(dot(x, y, r), NAVY) for x in dots] + [(rect(rule[0], y - rule[2] / 2, rule[1], rule[2]), NAVY)]
    return out


def level_for(px):
    return "small" if px < 40 else "mid" if px < 96 else "big"


# ---------- SVG and pixels ----------
def paths(level):
    return "".join(f'<path d="{d}" fill="{fill}"' + (f' stroke="{st[0]}" stroke-width="{st[1]}" stroke-linejoin="round"' if st else "") + "/>"
                   for d, fill, *st in drawing(level))


def svg(level, corner=180, tile=True, scale=1.0):
    corner = 128 if level == "small" and corner else corner
    bg = f'<rect width="1024" height="1024" rx="{corner}" fill="{NAVY}"/>' if tile else ""
    at = 512 * (1 - scale)
    body = f'<g transform="translate({at:g} {at:g}) scale({scale:g})">{paths(level)}</g>' if scale != 1 else paths(level)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024">{bg}{body}</svg>\n'


def pixels(px, level=None, **how):
    return Image.open(io.BytesIO(cairosvg.svg2png(svg(level or level_for(px), **how).encode(), output_width=px, output_height=px))).convert("RGBA")


def png(im):
    b = io.BytesIO()
    im.save(b, "PNG", optimize=True)
    return b.getvalue()


def ico(sizes):
    """The first image is the one Tauri gives the window and the taskbar. Only 256 may be a PNG."""
    images = []
    for n in sizes:
        im = pixels(n)
        if n == 256:
            images.append(png(im))
            continue
        r, g, b, a = im.transpose(Image.Transpose.FLIP_TOP_BOTTOM).split()
        bits = Image.merge("RGBA", (b, g, r, a)).tobytes()
        images.append(struct.pack("<IiiHHIIiiII", 40, n, 2 * n, 1, 32, 0, len(bits), 0, 0, 0, 0) + bits + bytes((n + 31) // 32 * 4 * n))
    head, at = struct.pack("<HHH", 0, 1, len(sizes)), 6 + 16 * len(sizes)
    for n, data in zip(sizes, images):
        head += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(data), at)
        at += len(data)
    return head + b"".join(images)


def on(size, colour, px, level):
    """The mark in the middle of a wider picture. No words: Hebrew is never put inside a picture."""
    im = Image.new("RGB", size, colour)
    mark = pixels(px, level, corner=180 if colour != NAVY else 0)
    im.paste(mark, ((size[0] - px) // 2, (size[1] - px) // 2), mark)
    return im


def files():
    out = {
        # the site: the tab, a phone's or computer's shortcut, and the picture of a shared link
        "web/src/app/icon.svg": svg("small").encode(),
        "web/src/app/favicon.ico": ico([16, 32, 48]),
        "web/src/app/apple-icon.png": png(pixels(180, corner=0).convert("RGB")),
        "web/src/app/opengraph-image.png": png(on((1200, 630), NAVY, 630, "big")),
        "web/public/icons/192.png": png(pixels(192)),
        "web/public/icons/512.png": png(pixels(512)),
        "web/public/icons/512-maskable.png": png(pixels(512, corner=0, scale=.9).convert("RGB")),
        "web/src/components/logo-paths.ts": ("// Made by docs/logo/make_icons.py: the drawings on 1024 x 1024, without the tile.\n"
                                             + "".join(f"export const {n.upper()} = '{paths(n)}';\n" for n in ("small", "mid"))).encode(),
    }
    return out


if __name__ == "__main__":
    wrong = []
    for name, data in files().items():
        p = ROOT / name
        if p.exists() and p.read_bytes() == data:
            continue
        wrong.append(name)
        if "--check" not in sys.argv:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
    print(f"{len(wrong)} {'differ' if '--check' in sys.argv else 'written'}:", *wrong, sep="\n  ")
    sys.exit(1 if wrong and "--check" in sys.argv else 0)
