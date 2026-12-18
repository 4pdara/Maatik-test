"""Reading order (layout.reading_order / column_order / block_order) on lines taken from real
pages (13.12.2026): the baselines and frames of the lines, rounded, with the start of each
line's text as its id. Uriel's ask: the right column before the left without his catching it."""
from maatik_engine.layout import reading_order


def _l(lid, baseline, box, region="main"):
    x0, y0, x1, y1 = box
    return {"id": lid, "region": region, "baseline": baseline,
            "boundary": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


def _ids(lines):
    # Kraken's order is top to bottom: start from it.
    lines = sorted(lines, key=lambda l: sum(p[1] for p in l["baseline"]) / len(l["baseline"]))
    for i, l in enumerate(lines):
        l["order"] = i
    return [l["id"] for l in reading_order(lines)]


def test_a_window_of_two_lines_is_read_before_the_text_beside_it():
    # Birdugo p17 (right page): the Mishnah's words in a window of two lines at the right, the
    # commentary beside it. Approved by hand in this order.
    lines = [
        _l("מצד ראשו", [[2155, 1443], [3206, 1391], [3581, 1371]], [2151, 1311, 3581, 1461]),
        _l("אצל פרו", [[2150, 1549], [3447, 1501], [3595, 1496]], [2148, 1434, 3595, 1580]),
        _l("דכיון", [[3165, 1628], [3578, 1614]], [3163, 1540, 3578, 1647]),
        _l("הוא עומד באימה", [[2893, 1741], [2940, 1739], [3581, 1698]], [2887, 1635, 3579, 1777]),
        _l("ואומר עליו", [[2933, 1832], [3451, 1818]], [2931, 1756, 3451, 1842]),
        _l("הוא וכו'", [[2126, 1757], [2876, 1727]], [2126, 1615, 2876, 1785]),
        _l("ת\"ר וכפר", [[2160, 1856], [2916, 1833]], [2158, 1780, 2916, 1881]),
        _l("אלא כפרת", [[2163, 1977], [2898, 1968]], [2163, 1883, 2898, 1998]),
        _l("כפרה ונאמרה", [[2168, 2096], [3305, 2051], [3574, 2018]], [2165, 1964, 3574, 2125]),
    ]
    assert _ids(lines) == ["מצד ראשו", "אצל פרו", "דכיון", "הוא עומד באימה", "ואומר עליו",
                           "הוא וכו'", "ת\"ר וכפר", "אלא כפרת", "כפרה ונאמרה"]


def test_a_long_window_is_not_read_row_by_row_with_the_commentary():
    # Birdugo p29: a window of ten lines at the right of the right page, the commentary beside
    # it; the left page so close that no fold is found. The rule before 13.12.2026 then took both
    # pages as one and read window and commentary alternately, one line of each; approved by hand
    # window first, then the commentary, then the left page.
    window = [
        _l("גם לחבירו מיד", [[2825, 812], [3238, 766], [3431, 756]], [2825, 697, 3431, 836]),
        _l("בדמו כדי שלא", [[2882, 904], [3344, 863]], [2877, 804, 3344, 926]),
        _l("דם זה הניחו", [[2859, 1012], [3446, 950]], [2852, 888, 3446, 1032]),
        _l("בו על הרובד", [[2870, 1105], [3268, 1065], [3372, 1060]], [2860, 988, 3372, 1125]),
        _l("מבחוץ ונוטל", [[2867, 1211], [3444, 1175]], [2862, 1110, 3444, 1247]),
        _l("מחזקת ג' קבין", [[2864, 1324], [3444, 1284]], [2859, 1227, 3444, 1363]),
        _l("לראש המזבח", [[2867, 1428], [3442, 1396]], [2864, 1333, 3442, 1445]),
        _l("שמחציתן גחלת", [[2847, 1548], [3446, 1512]], [2842, 1445, 3446, 1572]),
        _l("אילך ואילך", [[2857, 1674], [3099, 1656], [3451, 1614]], [2850, 1540, 3451, 1691]),
        _l("מצד מערב המזבח", [[2999, 1761], [3161, 1761], [3456, 1736]], [2996, 1669, 3456, 1789]),
    ]
    beside = [
        _l("כדי שלא יקרוש", [[2007, 841], [2780, 816], [2825, 812]], [2007, 736, 2825, 869]),
        _l("זריזות בשאר", [[2052, 955], [2721, 930]], [2049, 873, 2721, 983]),
        _l("בעבודה זאת", [[2039, 1077], [2803, 1055]], [2037, 996, 2803, 1104]),
        _l("מזריזות של שאר", [[2067, 1201], [2797, 1174]], [2064, 1112, 2797, 1222]),
        _l("שצריך לעשות", [[2056, 1331], [2790, 1309]], [2052, 1241, 2790, 1354]),
        _l("עבודות כי זה", [[2051, 1450], [2800, 1431]], [2049, 1371, 2800, 1472]),
        _l("כדי למרס בו", [[2072, 1579], [2800, 1550]], [2069, 1480, 2800, 1602]),
        _l("אינו ראוי", [[2089, 1707], [2435, 1697], [2795, 1674]], [2086, 1607, 2795, 1746]),
        _l("דם וכו'", [[2051, 1846], [2623, 1806], [2800, 1799]], [2046, 1726, 2802, 1875]),
    ]
    above = _l("קאמר לה הפייטן", [[2122, 725], [3322, 662], [3434, 657]], [2117, 593, 3434, 769])
    below = _l("אות גימל הוצרך", [[2049, 1968], [3171, 1933], [3457, 1913]], [2046, 1841, 3457, 1995])
    left = [_l(f"left{i}", [[520, 720 + 120 * i], [1975, 720 + 120 * i]], [520, 660 + 120 * i, 1975, 730 + 120 * i])
            for i in range(11)]
    assert _ids([above, *window, *beside, below, *left]) == (
        [above["id"]] + [l["id"] for l in window] + [l["id"] for l in beside] + [below["id"]]
        + [l["id"] for l in left])


def test_pieces_of_one_slanted_row_stay_in_their_row_right_to_left():
    # Haim Toledano p10: lines broken into pieces on a slanted scan. "הוא" ends the row of
    # "באותה שבועה" (it meets its left end at the same height), "לו לעכב" ends the row of
    # "שאע"פ"; none of them is a column.
    lines = [
        _l("כדאי הם", [[2097, 542], [3065, 508], [3303, 477]], [2094, 438, 3303, 575]),
        _l("באותה שבועה", [[2117, 595], [2612, 589], [3269, 536]], [2111, 494, 3269, 626]),
        _l("נוטה", [[2623, 631], [3093, 623], [3280, 581]], [2620, 547, 3280, 665]),
        _l("הוא", [[1960, 609], [2100, 595]], [1955, 550, 2100, 623]),
        _l("שאע\"פ", [[2164, 654], [2508, 640]], [2161, 592, 2508, 662]),
        _l("אין", [[3160, 665], [3280, 648]], [3152, 606, 3280, 676]),
        _l("לו לעכב", [[1974, 654], [2108, 651]], [1971, 598, 2108, 684]),
        _l("המעות", [[1971, 718], [3068, 662]], [1966, 626, 3068, 732]),
    ]
    ids = _ids(lines)
    assert ids.index("הוא") == ids.index("באותה שבועה") + 1
    assert ids.index("לו לעכב") == ids.index("שאע\"פ") + 1
    assert ids[0] == "כדאי הם" and ids[-1] == "המעות"


def test_a_line_broken_in_two_is_read_right_piece_first():
    # Moreno p2: "ואם איתא" and "הוא וכדידיה דמי" are one row of a one-column page.
    lines = [_l(f"full{i}", [[300, 800 + 120 * i], [2300, 800 + 120 * i]], [300, 740 + 120 * i, 2300, 810 + 120 * i])
             for i in range(4)]
    lines += [_l("הוא וכדידיה", [[866, 1290], [2304, 1290]], [866, 1230, 2304, 1300]),
              _l("ואם איתא", [[2310, 1289], [2455, 1289]], [2310, 1230, 2455, 1300]),
              _l("after", [[300, 1410], [2300, 1410]], [300, 1350, 2300, 1420])]
    ids = _ids(lines)
    assert ids[4:] == ["ואם איתא", "הוא וכדידיה", "after"]


def test_two_columns_with_a_full_line_in_the_middle():
    # A line across both columns in the middle closes the band above it: both columns above it,
    # right first, then the line, then both columns below it.
    def row(lid, x0, x1, y):
        return _l(lid, [[x0, y], [x1, y]], [x0, y - 40, x1, y + 5])
    lines = [row(f"R{i}", 1300, 2400, 200 + 60 * i) for i in range(3)]
    lines += [row(f"L{i}", 100, 1200, 205 + 60 * i) for i in range(3)]
    lines.append(row("mid", 100, 2400, 400))
    lines += [row(f"R{i}", 1300, 2400, 470 + 60 * i) for i in range(3, 6)]
    lines += [row(f"L{i}", 100, 1200, 475 + 60 * i - 180) for i in range(3, 6)]
    assert _ids(lines) == ["R0", "R1", "R2", "L0", "L1", "L2", "mid", "R3", "R4", "R5", "L3", "L4", "L5"]


def test_page_number_and_catchword_stay_at_the_top_and_bottom_of_their_page():
    def row(lid, x0, x1, y, region="main"):
        return _l(lid, [[x0, y], [x1, y]], [x0, y - 40, x1, y + 5], region)
    # Two pages side by side; on each a page number at the top and a catchword at the bottom.
    lines = []
    for side, (x0, x1) in (("r", (2100, 3500)), ("l", (100, 1500))):
        lines.append(row(f"{side}-folio", x0 + 50, x0 + 150, 120, "folio"))
        lines += [row(f"{side}{i}", x0, x1, 200 + 60 * i) for i in range(6)]
        lines.append(row(f"{side}-catch", x0 + 50, x0 + 250, 600, "catchword"))
    assert _ids(lines) == (["r-folio"] + [f"r{i}" for i in range(6)] + ["r-catch"]
                           + ["l-folio"] + [f"l{i}" for i in range(6)] + ["l-catch"])


def test_a_word_between_the_lines_comes_right_after_its_line():
    # A word written above the second line (wrap.left_out) sits higher on the page than that
    # line, between the first and the second; it is read right after the line it belongs to.
    lines = [
        _l("first", [[100, 100], [900, 100]], [100, 70, 900, 108]),
        _l("second", [[100, 200], [900, 200]], [100, 170, 900, 208]),
        _l("third", [[100, 300], [900, 300]], [100, 270, 900, 308]),
    ]
    word = _l("word", [[500, 150], [600, 150]], [500, 135, 600, 155], region="interlinear")
    word["of"] = "second"
    assert _ids(lines + [word]) == ["first", "second", "word", "third"]
    # Without "of" (or when its line is gone) it keeps its place by the page.
    loose = dict(word, of=None)
    assert _ids(lines + [loose]) == ["first", "word", "second", "third"]
    gone = dict(word, of="l_000000000099")
    assert _ids(lines + [gone]) == ["first", "word", "second", "third"]
