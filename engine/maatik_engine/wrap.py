"""A frame the person drew around a line by hand, wrapped to the writing inside it.

The person shapes the frame loosely (a box, four corners, or an outline drawn with the pen), and
the line should then hug its own writing, as a line the line finder cut does. Here the ink in the
frame is found (Otsu threshold), pieces of writing that belong mostly to other lines (a tail of a
letter from the line above that the frame grazed) are left out, and the outline follows the top
and bottom of the remaining ink, column by column, with a small margin. A letter of this line that
sticks out of the frame a little is kept whole. The baseline is fitted to the bottoms of the ink.

Nothing is wrapped (None) when the frame holds no writing of its own; the caller then keeps the
frame as drawn."""

from __future__ import annotations

KEEP_INSIDE = 0.5      # a piece of ink is this line's if at least this share of it is in the frame
MIN_PIECE = 6          # pixels: smaller specks are noise
MARGIN = 0.12          # of the ink's height, around the ink
MIN_SHARE = 0.05       # the wrap must keep at least this share of the frame's area
ALLOW_OUT = 0.15       # of the frame's height: how far past the frame this line's ink is taken


def _otsu(values) -> float:
    import numpy as np

    hist = np.bincount(values.ravel(), minlength=256).astype(float)
    total = hist.sum()
    if total == 0:
        return 128.0
    levels = np.arange(256)
    w0 = np.cumsum(hist)
    m0 = np.cumsum(hist * levels)
    w1 = total - w0
    mean_all = m0[-1] / total
    with np.errstate(divide="ignore", invalid="ignore"):
        between = (mean_all * w0 - m0) ** 2 / (w0 * w1)
    between[~np.isfinite(between)] = 0
    return float(np.argmax(between))


def _own_ink(gray, frame: list):
    """The ink that belongs to the line in a hand-drawn frame (see the module's note), as a mask
    over a crop of the page around the frame: (mask, crop_x0, crop_y0), or None."""
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy import ndimage
    from shapely.geometry import Polygon

    W, H = gray.size
    fpoly = Polygon([tuple(p) for p in frame]).buffer(0)
    if fpoly.is_empty or fpoly.area < 64:
        return None
    x0, y0, x1, y1 = fpoly.bounds
    fh = max(y1 - y0, 1)
    # Look around the frame too, to see how much of each piece of ink lies outside it.
    pad = int(round(0.6 * fh))
    cx0, cy0 = max(0, int(x0) - pad), max(0, int(y0) - pad)
    cx1, cy1 = min(W, int(x1) + pad + 1), min(H, int(y1) + pad + 1)
    if cx1 - cx0 < 4 or cy1 - cy0 < 4:
        return None
    crop = np.asarray(gray.crop((cx0, cy0, cx1, cy1)), dtype=np.uint8)
    inner = np.asarray(gray.crop((max(0, int(x0)), max(0, int(y0)), min(W, int(x1) + 1), min(H, int(y1) + 1))), dtype=np.uint8)
    ink = crop <= _otsu(inner)
    mask_img = Image.new("L", (cx1 - cx0, cy1 - cy0), 0)
    geoms = getattr(fpoly, "geoms", [fpoly])
    for g in geoms:
        ImageDraw.Draw(mask_img).polygon([(x - cx0, y - cy0) for x, y in g.exterior.coords], fill=255)
    in_frame = np.asarray(mask_img) > 0
    labels, n = ndimage.label(ink, structure=np.ones((3, 3), dtype=int))
    if n == 0:
        return None
    total = np.bincount(labels.ravel(), minlength=n + 1)
    inside = np.bincount(labels[in_frame].ravel(), minlength=n + 1)
    keep = (inside >= MIN_PIECE) & (inside >= KEEP_INSIDE * total)
    keep[0] = False
    # A piece reaching the edge of what was looked at is a long stroke of another line.
    edge = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    keep[edge[edge > 0]] &= inside[edge[edge > 0]] >= 0.9 * total[edge[edge > 0]]
    # A kept piece is taken only a little past the frame: a letter of this line that sticks out
    # a bit stays whole, but a piece joined to a letter of the next line (touching lines) does
    # not pull the outline into that line.
    near_img = Image.new("L", mask_img.size, 0)
    for g in getattr(fpoly.buffer(ALLOW_OUT * fh), "geoms", [fpoly.buffer(ALLOW_OUT * fh)]):
        ImageDraw.Draw(near_img).polygon([(x - cx0, y - cy0) for x, y in g.exterior.coords], fill=255)
    own = keep[labels] & (np.asarray(near_img) > 0)
    if own.sum() < MIN_PIECE:
        return None
    return own, cx0, cy0


def wrap_to_ink(gray, frame: list) -> dict | None:
    """gray: the page as a PIL "L" image. frame: [[x, y], ...] in page pixels (3+ points).
    Returns {"boundary": [[x, y], ...], "baseline": [[x, y], [x, y]]} in page pixels, the
    baseline from right to left, or None."""
    import numpy as np
    from shapely.geometry import Polygon

    W, H = gray.size
    got = _own_ink(gray, frame)
    if got is None:
        return None
    own, cx0, cy0 = got
    fpoly = Polygon([tuple(p) for p in frame]).buffer(0)
    ys, xs = np.nonzero(own)
    ink_h = max(np.percentile(ys, 95) - np.percentile(ys, 5), 4)
    margin = max(3, int(round(MARGIN * ink_h)))
    step = max(4, int(round(ink_h / 3)))
    lo_x, hi_x = int(xs.min()), int(xs.max())
    tops, bottoms, bases = [], [], []
    for bx in range(lo_x, hi_x + 1, step):
        cols = own[:, bx:min(bx + step, hi_x + 1)]
        rows = np.nonzero(cols.any(axis=1))[0]
        if not len(rows):
            continue
        xa, xb = bx, min(bx + step, hi_x + 1) - 1
        tops.append((xa, xb, int(rows.min())))
        bottoms.append((xa, xb, int(rows.max())))
        # The lowest ink of each column, and its median over the step: the line the letters sit
        # on (a descender, ק ן ך ף ץ, is a few columns and does not move the median).
        col_bottom = [np.nonzero(own[:, x])[0].max() for x in range(xa, xb + 1) if own[:, x].any()]
        bases.append(((xa + xb) / 2, float(np.median(col_bottom))))
    if not tops:
        return None
    # One point per step at its middle (the ends at the ink's ends), along the top from right to
    # left and back along the bottom: a path that never turns back on itself. The margin is
    # added around it afterwards.
    mid = lambda xa, xb: (xa + xb) / 2
    top = [(mid(xa, xb), t) for xa, xb, t in tops]
    bot = [(mid(xa, xb), b) for xa, xb, b in bottoms]
    if len(top) == 1:
        top, bot = top * 2, bot * 2
    top[0], top[-1] = (lo_x, top[0][1]), (hi_x, top[-1][1])
    bot[0], bot[-1] = (lo_x, bot[0][1]), (hi_x, bot[-1][1])
    pts = list(reversed(top)) + bot
    outline = Polygon([(x + cx0, y + cy0) for x, y in pts]).buffer(0).buffer(margin, join_style="round")
    if outline.geom_type != "Polygon":
        outline = max(getattr(outline, "geoms", []), key=lambda g: g.area, default=None)
    if outline is None or outline.is_empty or outline.area < MIN_SHARE * fpoly.area:
        return None
    outline = outline.simplify(max(1.0, margin / 3), preserve_topology=True)
    boundary = [[int(round(min(max(x, 0), W))), int(round(min(max(y, 0), H)))] for x, y in list(outline.exterior.coords)[:-1]]
    # Baseline: a straight line through the bottoms of the letters, from the ink's right end to
    # its left end (Hebrew writing direction).
    bx_ = np.array([b[0] for b in bases])
    by_ = np.array([b[1] for b in bases])
    if len(bases) >= 2 and np.ptp(bx_) > 0:
        a, c = np.polyfit(bx_, by_, 1)
    else:
        a, c = 0.0, float(by_.mean())
    y_at = lambda x: a * x + c
    baseline = [[hi_x + cx0, int(round(y_at(hi_x) + cy0))], [lo_x + cx0, int(round(y_at(lo_x) + cy0))]]
    baseline = [[min(max(x, 0), W), min(max(y, 0), H)] for x, y in baseline]
    return {"boundary": boundary, "baseline": baseline}


# A word written between the lines and taken into the frame by hand (left_out).
OUT_SHARE = 0.3        # a piece of ink is left out if less than this share of it is in the line
OTHER_SHARE = 0.5      # ... and it is another line's if at least this share is in that line
WORD_GAP = 0.6         # of the line's ink height: pieces closer than this make one word
WORD_MIN_W = 0.6       # of the ink height: a left-out word is at least this wide
WORD_MIN_H = 0.3       # ... and this high
WORD_MIN_INK = 0.15    # ... with at least this much ink (of the ink height squared)


def _mask(polys, size, x0, y0):
    """A mask (size = (w, h)) of the polygons, given in page pixels, over a crop at (x0, y0)."""
    import numpy as np
    from PIL import Image, ImageDraw
    from shapely.geometry import Polygon

    img = Image.new("L", size, 0)
    draw = ImageDraw.Draw(img)
    for pts in polys:
        if not pts or len(pts) < 3:
            continue
        p = Polygon([tuple(q) for q in pts]).buffer(0)
        for g in getattr(p, "geoms", [p]):
            if not g.is_empty:
                draw.polygon([(x - x0, y - y0) for x, y in g.exterior.coords], fill=255)
    return np.asarray(img) > 0


def left_out(gray, frame: list, boundary: list, other_outlines: list[list] | None = None) -> list[dict]:
    """Words the person took into the frame that the line's final outline (boundary) leaves out:
    a word added between the lines, above or below this line, after it was written. The line's
    outline is not grown around such a word (reading inside a grown outline was measured worse,
    STATUS.md 15.12.2026); each word is returned to become a line of its own, kept with this one.
    Ink that lies mostly in another line (other_outlines) is that line's, not a word between the
    lines. Returns [{"boundary", "baseline"}, ...] in page pixels, right to left on the page."""
    import numpy as np
    from scipy import ndimage

    got = _own_ink(gray, frame)
    if got is None or not boundary or len(boundary) < 3:
        return []
    own, cx0, cy0 = got
    h, w = own.shape
    kept = _mask([boundary], (w, h), cx0, cy0)
    others = _mask(other_outlines or [], (w, h), cx0, cy0)
    labels, n = ndimage.label(own, structure=np.ones((3, 3), dtype=int))
    if n == 0:
        return []
    total = np.bincount(labels.ravel(), minlength=n + 1).astype(float)
    in_kept = np.bincount(labels[kept].ravel(), minlength=n + 1)
    in_other = np.bincount(labels[others].ravel(), minlength=n + 1)
    out = (in_kept < OUT_SHARE * total) & (in_other < OTHER_SHARE * total)
    out[0] = False
    if not out.any():
        return []
    # The line's own writing gives the size of its letters.
    line_ink = own & kept
    ys = np.nonzero(line_ink)[0] if line_ink.any() else np.nonzero(own)[0]
    ink_h = max(float(np.percentile(ys, 95) - np.percentile(ys, 5)), 4.0)
    out_mask = out[labels]
    gap = max(1, int(round(WORD_GAP * ink_h)))
    near = ndimage.binary_dilation(out_mask, structure=np.ones((max(1, gap // 2) * 2 + 1, gap * 2 + 1), dtype=bool))
    groups, m = ndimage.label(near)
    found = []
    for k in range(1, m + 1):
        ink = out_mask & (groups == k)
        if ink.sum() < WORD_MIN_INK * ink_h * ink_h:
            continue
        gy, gx = np.nonzero(ink)
        bw, bh = gx.max() - gx.min() + 1, gy.max() - gy.min() + 1
        if bw < WORD_MIN_W * ink_h or bh < WORD_MIN_H * ink_h:
            continue
        pad = max(3, int(round(MARGIN * ink_h)))
        x0, y0 = int(gx.min()) + cx0 - pad, int(gy.min()) + cy0 - pad
        x1, y1 = int(gx.max()) + cx0 + pad, int(gy.max()) + cy0 + pad
        W, H = gray.size
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        box = [[x1, y0], [x0, y0], [x0, y1], [x1, y1]]
        r = wrap_to_ink(gray, box)
        if r is None:
            base = int(gy.max()) + cy0
            r = {"boundary": box, "baseline": [[x1, base], [x0, base]]}
        found.append(r)
    found.sort(key=lambda r: -max(p[0] for p in r["boundary"]))
    return found


def wrap_frame(image, frame: list, others: list[list], other_outlines: list[list] | None = None) -> dict | None:
    """The whole wrap of a frame drawn by hand (see the module's note), on the scan at path
    image. The ink envelope (wrap_to_ink) is then cut as the line finder cuts every line, around
    the fitted baseline with the other lines' baselines as limits (recognize.outline_from_baseline):
    where two lines touch, a joined letter of the next line is left to that line. The result is
    what both keep; if the line finder's cut keeps less than half of the envelope, the envelope
    alone is used. None when the frame holds no writing of its own.

    "left_out" lists the words the frame took in that the result leaves out, mostly a word added
    between the lines (left_out); the caller makes each a line of its own, kept with this one."""
    from PIL import Image
    from shapely.geometry import Polygon

    from .recognize import outline_from_baseline

    with Image.open(image) as im:
        gray = im.convert("L")
    r = wrap_to_ink(gray, frame)
    if r is None:
        return None
    env = Polygon(r["boundary"]).buffer(0)
    try:
        cut = outline_from_baseline(image, r["baseline"][::-1], others)
    except Exception:  # noqa: BLE001 - the envelope alone is still a good wrap
        cut = None
    if cut and len(cut) >= 3:
        both = Polygon(cut).buffer(0).intersection(env)
        if both.geom_type != "Polygon":
            both = max(getattr(both, "geoms", []), key=lambda g: g.area, default=None)
        if both is not None and not both.is_empty and both.area >= 0.5 * env.area:
            r["boundary"] = [[int(round(x)), int(round(y))] for x, y in list(both.exterior.coords)[:-1]]
    try:
        r["left_out"] = left_out(gray, frame, r["boundary"], other_outlines)
    except Exception:  # noqa: BLE001 - the line itself is still wrapped
        r["left_out"] = []
    return r
