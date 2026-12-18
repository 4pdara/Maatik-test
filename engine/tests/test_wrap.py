"""wrap.wrap_to_ink: a hand-drawn frame wrapped to the writing inside it (synthetic page)."""
import random

import numpy as np
import pytest
from PIL import Image, ImageDraw

pytest.importorskip("scipy")
pytest.importorskip("shapely")

from maatik_engine.wrap import wrap_to_ink  # noqa: E402

W, H, LEAD, XH = 1200, 600, 44, 22  # line spacing, letter height


def page():
    rng = random.Random(5)
    img = Image.new("L", (W, H), 236)
    d = ImageDraw.Draw(img)
    masks = {}
    for i in range(10):
        base = 40 + i * LEAD + XH
        m = Image.new("L", (W, H), 0)
        md = ImageDraw.Draw(m)
        x = 1100
        while x > 150:
            w = rng.randint(10, 20)
            top = base - XH - (rng.randint(6, 12) if rng.random() < 0.15 else 0)  # ל goes up
            bot = base + (rng.randint(8, 14) if rng.random() < 0.1 else 0)  # ק ן go down
            for dd in (d, md):
                dd.rectangle([x - w, top, x, top + 3], fill=20 if dd is d else 255)
                dd.rectangle([x - 3, top, x, bot], fill=20 if dd is d else 255)
                dd.rectangle([x - w, base - 3, x, base], fill=20 if dd is d else 255)
            x -= w + rng.randint(3, 6) + (rng.randint(10, 18) if rng.random() < 0.2 else 0)
        masks[i] = np.asarray(m) > 0
    return img, masks


def share(poly, mask):
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).polygon([tuple(p) for p in poly], fill=255)
    return (mask & (np.asarray(m) > 0)).sum() / max(mask.sum(), 1)


def test_loose_frame_wraps_to_own_line():
    img, masks = page()
    i = 5
    base = 40 + i * LEAD + XH
    # Drawn loosely: from halfway up the line above to halfway down the line below, wider than the line.
    frame = [[1150, base - XH - LEAD // 2], [100, base - XH - LEAD // 2], [100, base + LEAD // 2], [1150, base + LEAD // 2]]
    r = wrap_to_ink(img, frame)
    assert r is not None
    own = share(r["boundary"], masks[i])
    others = sum(share(r["boundary"], masks[j]) * masks[j].sum() for j in masks if j != i) / masks[i].sum()
    assert own >= 0.99
    # Letters of this line touch letters of the lines around in this page; the ink envelope
    # alone keeps a little of them (wrap_frame then cuts them off, below).
    assert others <= 0.06
    from shapely.geometry import Polygon
    assert Polygon(r["boundary"]).area < 0.8 * Polygon(frame).area
    (xr, yr), (xl, yl) = r["baseline"]
    assert xr > xl and abs(yr - base) <= 4 and abs(yl - base) <= 4


def test_empty_frame_is_not_wrapped():
    img, _ = page()
    assert wrap_to_ink(img, [[1190, 560], [1160, 560], [1160, 590], [1190, 590]]) is None


def test_wrap_frame_leaves_touching_letters_to_their_line(tmp_path):
    pytest.importorskip("kraken")
    from shapely.geometry import Polygon

    from maatik_engine.wrap import wrap_frame

    img, masks = page()
    path = tmp_path / "page.png"
    img.save(path)
    i = 5
    base = 40 + i * LEAD + XH
    frame = [[1150, base - XH - LEAD // 2], [100, base - XH - LEAD // 2], [100, base + LEAD // 2], [1150, base + LEAD // 2]]
    others = []
    for j, m in masks.items():
        if j != i:
            xs = np.nonzero(m)[1]
            others.append([[int(xs.min()), 40 + j * LEAD + XH], [int(xs.max()), 40 + j * LEAD + XH]])
    r = wrap_frame(path, frame, others)
    own = share(r["boundary"], masks[i])
    other = sum(share(r["boundary"], masks[j]) * masks[j].sum() for j in masks if j != i) / masks[i].sum()
    assert own >= 0.95 and other <= 0.01
    assert Polygon(r["boundary"]).area < 0.6 * Polygon(frame).area


def _band(i, lead=LEAD, top_pad=4, bot_pad=6):
    base = 40 + i * lead + XH
    return [[1120, base - XH - top_pad], [130, base - XH - top_pad], [130, base + bot_pad], [1120, base + bot_pad]]


def test_left_out_finds_a_word_added_between_the_lines():
    """A word written above line 5 after the line was written (Moti, 15.12.2026): the person
    takes it into the frame; the cut around the line leaves it out, and it comes back as a word
    of its own instead of growing the line's outline."""
    from maatik_engine.wrap import left_out

    img, masks = page()
    i = 5
    base = 40 + i * LEAD + XH
    # A short word in the gap above line 5 (tall letters of line 5 and descenders of line 4 reach into it too).
    d = ImageDraw.Draw(img)
    gap_top, gap_bot = base - LEAD + 6, base - XH - 2
    word = Image.new("L", (W, H), 0)
    wd = ImageDraw.Draw(word)
    x = 720
    for _ in range(4):
        for dd, fill in ((d, 20), (wd, 255)):
            dd.rectangle([x - 12, gap_top + 2, x, gap_top + 4], fill=fill)
            dd.rectangle([x - 3, gap_top + 2, x, gap_bot - 3], fill=fill)
            dd.rectangle([x - 12, gap_bot - 6, x, gap_bot - 3], fill=fill)
        x -= 16
    word_mask = np.asarray(word) > 0
    # The frame: the line, with a bump up around the word ("צייר תוספת").
    frame = [[1150, base - XH - 8], [740, base - XH - 8], [740, gap_top - 2], [640, gap_top - 2],
             [640, base - XH - 8], [100, base - XH - 8], [100, base + 10], [1150, base + 10]]
    cut = _band(i)  # what the cut around the baseline keeps: the line, not the word
    others = [_band(j) for j in masks if j != i]
    found = left_out(img, frame, cut, others)
    assert len(found) == 1
    assert share(found[0]["boundary"], word_mask) >= 0.98
    assert share(found[0]["boundary"], masks[i]) <= 0.03
    (xr, yr), (xl, yl) = found[0]["baseline"]
    assert xr > xl and gap_top < yr <= gap_bot + 2


def test_left_out_is_empty_for_a_plain_line():
    """Tall letters the cut trims, and letters of the lines around that the loose frame takes
    in, are not words between the lines."""
    from maatik_engine.wrap import left_out

    img, masks = page()
    i = 5
    base = 40 + i * LEAD + XH
    frame = [[1150, base - XH - LEAD // 2], [100, base - XH - LEAD // 2], [100, base + LEAD // 2], [1150, base + LEAD // 2]]
    assert left_out(img, frame, _band(i, top_pad=0, bot_pad=2), [_band(j) for j in masks if j != i]) == []
