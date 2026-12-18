import numpy as np
from PIL import Image, ImageDraw

from maatik_engine import pagejson as pj
from maatik_engine.layout import is_sideways, reading_order
from maatik_engine.sideways import to_page, uncovered


def test_to_page_undoes_the_turn():
    W, H = 300, 200
    im = Image.new("L", (W, H), 255)
    im.putpixel((40, 150), 0)
    for turn in (90, 180, 270):
        r = np.asarray(im.rotate(turn, expand=True, fillcolor=255))
        ys, xs = np.where(r < 128)
        (x, y), = to_page([[int(xs[0]), int(ys[0])]], turn, W, H, 1000, 500)
        assert abs(x - 1040) <= 1 and abs(y - 650) <= 1, turn


def test_sideways_baseline_keeps_its_direction():
    down = [[500, 100], [505, 900]]
    assert pj.reading_baseline(down) == down
    assert pj.reading_baseline([[900, 10], [100, 12]]) == [[100, 12], [900, 10]]


def _line(id_, x0, x1, y, region="main"):
    return {"id": id_, "order": 0, "region": region, "baseline": [[x0, y], [x1, y]],
            "boundary": [[x0, y - 40], [x1, y - 40], [x1, y + 8], [x0, y + 8]]}


def test_sideways_lines_go_after_the_text():
    side = {"id": "s", "order": 0, "region": "margin", "baseline": [[1500, 100], [1500, 900]],
            "boundary": [[1460, 100], [1510, 100], [1510, 900], [1460, 900]]}
    lines = [side, _line("a", 100, 1000, 100), _line("b", 100, 1000, 200)]
    assert is_sideways(side)
    assert [l["id"] for l in reading_order(lines)] == ["a", "b", "s"]


def test_uncovered_finds_ink_outside_the_lines(tmp_path):
    W, H = 1200, 1600
    im = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(im)
    lines = []
    for i in range(10):
        y = 150 + i * 80
        d.rectangle([100, y - 30, 700, y], fill=30)
        lines.append(_line(f"l{i}", 100, 700, y))
    # A block of sideways writing at the right: tall thin strokes, no line covers it.
    for k in range(8):
        d.rectangle([900 + k * 35, 300, 915 + k * 35, 1300], fill=30)
    f = tmp_path / "p.png"
    im.save(f)
    page = {"image": {"width": W, "height": H}, "lines": lines}
    u = uncovered(page, f)
    assert u["share"] > 0.3
    x0, x1, y0, y1 = u["areas"][0]["box"]
    assert 0.7 < x0 < 0.77 and x1 > 0.95 and 0.15 < y0 < 0.2 and 0.8 < y1 < 0.85


def test_dark_edges_are_not_ink(tmp_path):
    W, H = 1200, 1600
    im = Image.new("L", (W, H), 225)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 150, H], fill=40)          # a dark scan edge
    d.rectangle([150, 0, 260, H], fill=150)       # a shadow by the binding
    lines = []
    for i in range(10):
        y = 150 + i * 80
        for k in range(12):                       # letters, not a solid bar
            d.rectangle([320 + k * 50, y - 30, 350 + k * 50, y], fill=30)
        lines.append(_line(f"l{i}", 300, 950, y))
    f = tmp_path / "p.png"
    im.save(f)
    u = uncovered({"image": {"width": W, "height": H}, "lines": lines}, f)
    assert u["share"] < 0.1 and not u["areas"]


def test_repeated_margin_lines_are_dropped():
    from maatik_engine.sideways import drop_repeated_margin_lines

    side = {"region": "margin", "source": "engine", "status": "pending", "text": "x", "engine_text": "x",
            "baseline": [[1500, 100], [1500, 900]], "boundary": [[1460, 100], [1510, 100], [1510, 900], [1460, 900]]}
    page = {"lines": [dict(side, id="a", order=0), dict(side, id="b", order=1), _line("c", 100, 900, 100)]}
    page["lines"][2]["order"] = 2
    assert drop_repeated_margin_lines(page) == 1
    assert [l["id"] for l in page["lines"]] == ["a", "c"]


def test_speck_areas_find_heaps_of_specks_not_lone_ones():
    from maatik_engine.sideways import speck_areas

    def speck(i, x, y):
        return {"id": f"s{i}", "order": 0, "region": "decoration", "source": "engine", "baseline": [[x, y], [x + 20, y]],
                "boundary": [[x, y - 30], [x + 20, y - 30], [x + 20, y + 5], [x, y + 5]]}
    text = [_line(f"l{i}", 100, 1000, 150 + 80 * i) for i in range(8)]
    heap = [speck(k, 1300 + (k % 3) * 60, 300 + (k // 3) * 90) for k in range(9)]
    lone = [speck(20, 500, 1500), speck(21, 900, 1550)]
    page = {"image": {"width": 2000, "height": 1800}, "lines": text + heap + lone}
    areas = speck_areas(page)
    assert len(areas) == 1 and areas[0]["specks"] == 9
    x0, x1, y0, y1 = areas[0]["box"]
    assert x0 < 0.65 and x1 > 0.72 and y0 < 0.17 and 0.25 < y1 < 0.35
    # Once sideways lines cover it, the area is not offered again.
    side = {"id": "m", "order": 0, "region": "margin", "baseline": [[1350, 250], [1350, 1100]],
            "boundary": [[1260, 250], [1460, 250], [1460, 1100], [1260, 1100]]}
    page["lines"].append(side)
    assert speck_areas(page) == []


def test_repeated_margin_line_a_little_longer_is_dropped_too():
    from maatik_engine.sideways import drop_repeated_margin_lines

    def side(id_, order, y1):
        return {"id": id_, "order": order, "region": "margin", "source": "engine", "status": "pending", "text": "x",
                "engine_text": "x", "baseline": [[1500, 100], [1500, y1]],
                "boundary": [[1460, 100], [1510, 100], [1510, y1], [1460, y1]]}
    page = {"lines": [side("a", 0, 800), side("b", 1, 1000)]}
    assert drop_repeated_margin_lines(page) == 1 and [l["id"] for l in page["lines"]] == ["a"]
