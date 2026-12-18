from maatik_engine.segtrain import line_scores, seg_alto, add_scores


def line(x0, x1, y, h=40, region="main", id_="l"):
    return {"id": id_, "region": region, "baseline": [[x1, y], [x0, y]],
            "boundary": [[x0, y - h], [x1, y - h], [x1, y + 10], [x0, y + 10]]}


def test_right_cut_merged_missing_extra():
    true = [line(100, 1000, 100, id_="a"), line(100, 1000, 200, id_="b"), line(100, 1000, 300, id_="c"),
            line(1100, 1900, 300, id_="d"), line(100, 1000, 400, id_="e")]
    found = [line(100, 1000, 102), line(300, 1000, 200),       # a right, b cut (78%)
             line(100, 1900, 301),                             # c and d merged (two columns as one)
             line(100, 300, 700)]                              # extra; e missing
    s = line_scores(true, found)
    assert (s["right"], s["cut"], s["merged"], s["missing"], s["extra"]) == (1, 1, 2, 1, 1)


def test_split():
    s = line_scores([line(100, 1000, 100)], [line(100, 500, 100), line(560, 1000, 100)])
    assert s["split"] == 1 and s["right"] == 0


def test_alto_skips_decoration_and_regions():
    page = {"image": {"width": 2000, "height": 3000}, "lines": [line(100, 1000, 100, id_="l_a"),
                                                                line(10, 30, 500, region="decoration", id_="l_b")]}
    x = seg_alto(page, "/x/p.jpg")
    assert "l_a" in x and "l_b" not in x and "HPOS" not in x.split("TextBlock")[1].split(">")[0]


def test_add_scores():
    t = add_scores([line_scores([line(0, 100, 50)], [line(0, 100, 50)])])
    assert t["right_share"] == 1.0 and t["pages"] == 1


def test_dense_page_a_line_between_two_rows_is_not_both():
    # Lines 50 apart with outlines 90 tall (dense writing): a found line exactly on each row is
    # right, and a found line half-way between two rows matches neither.
    true = [{"id": f"t{i}", "region": "main", "baseline": [[100, 100 + 50 * i], [1000, 100 + 50 * i]],
             "boundary": [[100, 30 + 50 * i], [1000, 30 + 50 * i], [1000, 120 + 50 * i], [100, 120 + 50 * i]]}
            for i in range(6)]
    on_rows = [dict(t) for t in true]
    assert line_scores(true, on_rows)["right"] == 6
    between = [dict(true[0], baseline=[[100, 125], [1000, 125]])]
    s = line_scores(true[:2], between)
    assert s["merged"] == 0 and s["missing"] == 2
