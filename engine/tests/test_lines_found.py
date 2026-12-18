from PIL import Image

from maatik_engine.pagejson import poor_lines


def _page(widths, W=1000):
    return {"image": {"width": W, "height": 800},
            "lines": [{"boundary": [[0, 0], [int(w * W), 0], [int(w * W), 20], [0, 20]]} for w in widths]}


def test_poor_lines_is_slivers_or_nothing():
    assert poor_lines(_page([]))
    assert poor_lines(_page([0.01, 0.02, 0.015, 0.03, 0.9]))
    assert not poor_lines(_page([0.7, 0.65, 0.72, 0.1]))
    assert not poor_lines(None)


def test_a_strip_is_padded_below_and_keeps_its_coordinates(tmp_path):
    from maatik_engine.recognize import _padded_for_lines, _unpad_alto

    Image.new("RGB", (400, 100), "black").save(tmp_path / "strip.jpg")
    out, size = _padded_for_lines(tmp_path / "strip.jpg", tmp_path)
    assert size == (400, 100)
    with Image.open(out) as im:
        assert im.size == (400, 560) and im.getpixel((10, 10))[0] < 30 and im.getpixel((10, 300))[0] > 220
    Image.new("RGB", (100, 75), "black").save(tmp_path / "page.jpg")  # a squarish landscape page: not a strip
    assert _padded_for_lines(tmp_path / "page.jpg", tmp_path) == (tmp_path / "page.jpg", None)
    alto = tmp_path / "a.xml"
    alto.write_text('<alto xmlns="http://www.loc.gov/standards/alto/ns-v4#"><Layout><Page WIDTH="400" HEIGHT="560"/></Layout></alto>')
    _unpad_alto(alto, size)
    assert 'HEIGHT="100"' in alto.read_text() and 'WIDTH="400"' in alto.read_text()


def test_specks_are_marked_not_text_and_go_last():
    from maatik_engine.pagejson import from_kraken_alto

    def tl(i, x0, x1, y, words):
        strings = "".join(f'<String CONTENT="{w}" WC="0.9" HPOS="{x0}" VPOS="{y-30}" WIDTH="10" HEIGHT="30"/>' for w in words)
        return (f'<TextLine ID="l{i}" BASELINE="{x1} {y} {x0} {y}"><Shape><Polygon POINTS="{x0} {y-40} {x1} {y-40} {x1} {y+10} {x0} {y+10}"/></Shape>'
                f'{strings}</TextLine>')
    alto = ('<alto xmlns="http://www.loc.gov/standards/alto/ns-v4#"><Layout><Page WIDTH="4000" HEIGHT="1200"><PrintSpace><TextBlock>'
            + tl(1, 3000, 3050, 100, [])            # a speck on the right, read as nothing
            + tl(2, 2900, 3200, 400, ["א"])          # a stray mark, one letter
            + tl(3, 50, 2400, 600, ["שלום", "עולם", "הזה"])
            + tl(4, 40, 2390, 700, ["ועוד", "שורה", "ארוכה"])
            + tl(5, 1800, 2380, 900, ["סוף", "הקטע"])  # a short real line: kept as text
            + '</TextBlock></PrintSpace></Page></Layout></alto>')
    page = from_kraken_alto(alto, "x.jpg", "base")
    regions = [(l["engine_text"], l["region"]) for l in page["lines"]]
    assert regions[:3] == [("שלום עולם הזה", "main"), ("ועוד שורה ארוכה", "main"), ("סוף הקטע", "main")]
    assert [r for _, r in regions[3:]] == ["decoration", "decoration"]


def _stray(pct_rows):
    """pct_rows: (x0, y0, x1, y1, letters) in percent of a 100-wide page."""
    from maatik_engine.pagejson import stray_marks
    return stray_marks([r[:4] for r in pct_rows], [r[4] for r in pct_rows], 100.0)


def test_signature_pieces_under_a_letter_are_stray():
    # Measured on a letter (Iggerot 1, page 2): 12 real lines, then pieces of signatures.
    real = [(10.2 + (i % 2) * 0.5, 9.7 + 2.2 * i, 89.6, 12.6 + 2.2 * i, 80) for i in range(11)]
    real.append((36.7, 34.0, 89.9, 37.3, 58))
    junk = [(79.2, 37.6, 83.7, 41.0, 3), (45.2, 37.2, 58.1, 40.6, 13), (48.7, 58.0, 63.7, 61.1, 14),
            (78.3, 58.8, 87.6, 61.0, 8), (9.4, 40.1, 16.7, 43.8, 6), (29.5, 36.1, 35.7, 39.1, 4)]
    assert _stray(real + junk) == list(range(12, 18))


def test_short_real_lines_stay_text():
    # Measured (Iggerot 2, page 14): ends of paragraphs start at the block's right edge.
    real = [(5.0, 4.4 + 2 * i, 36.1, 7.6 + 2 * i, 66) for i in range(10)]
    short = [(28.2, 12.9, 36.2, 15.7, 14), (30.0, 30.0, 36.1, 33.3, 14)]
    above = [(48.0, 0.5, 52.0, 2.5, 3)]  # a ב"ה above the writing
    piece_end = [(5.0, 10.6, 9.0, 12.0, 3)]  # end of a line split by a window, at the left edge
    piece_mid = [(15.0, 20.5, 20.0, 23.4, 5)]  # inside the block at a real line's height
    assert _stray(real + short + above + piece_end + piece_mid) == []


def test_no_rule_without_enough_real_lines():
    assert _stray([(8.5, 36.9, 97.4, 69.8, 51), (59.4, 63.0, 88.8, 100.0, 15), (10, 80, 14, 90, 3)]) == []
