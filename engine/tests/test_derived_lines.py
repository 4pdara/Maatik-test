from maatik_engine import pagejson as pj


def line(i, x0, x1, y, words, region="main", source="engine"):
    return {"id": f"l_{i:012x}", "order": i, "region": region, "baseline": [[x0, y], [x1, y]],
            "boundary": [[x0, y - 40], [x1, y - 40], [x1, y + 5], [x0, y + 5]],
            "text": " ".join(w["text"] for w in words), "engine_text": " ".join(w["text"] for w in words),
            "words": words, "llm": None, "source": source, "status": "pending", "model_version": "base:x"}


def word(text, x, w=40, y=60):
    return {"text": text, "confidence": 0.9, "box": [x, y - 35, w, 35], "alternatives": [], "doubtful": False}


def test_merge_keeps_what_the_engine_read_from_both_parts_in_reading_order():
    right = line(1, 600, 900, 100, [word("דרוש", 820, y=100), word("לחנוכה", 700, y=100)])
    left = line(2, 300, 560, 100, [word("הסכות", 400, y=100)])
    merged = {"id": "l_aaaaaaaaaaaa", "order": 1, "source": "manual", "region": "heading", "status": "pending", "text": "דרוש לחנוכה הסכות",
              "baseline": [[300, 100], [900, 100]], "boundary": [[300, 60], [900, 60], [900, 105], [300, 105]],
              "derived_from": [right["id"], left["id"]]}
    assert pj.check_line(merged, 1000, 1000) is None
    d = pj.derived_line(merged, [right, left])
    assert d["engine_text"] == "דרוש לחנוכה הסכות"
    assert d["source"] == "engine" and d["model_version"] == "base:x" and d["region"] == "heading"
    assert d["derived_from"] == [right["id"], left["id"]] and len(d["words"]) == 3


def test_split_takes_only_the_words_inside_each_part():
    l = line(1, 100, 900, 100, [word("אמר", 820, y=100), word("רבי", 700, y=100), word("יוחנן", 200, y=100)])
    piece = {"id": "l_bbbbbbbbbbbb", "order": 1, "region": "main", "status": "pending", "text": "",
             "baseline": [[500, 100], [900, 100]], "boundary": [[500, 60], [900, 60], [900, 105], [500, 105]],
             "derived_from": [l["id"]]}
    assert pj.derived_line(piece, [l])["engine_text"] == "אמר רבי"
    other = dict(piece, id="l_cccccccccccc", baseline=[[100, 100], [500, 100]],
                 boundary=[[100, 60], [500, 60], [500, 105], [100, 105]])
    assert pj.derived_line(other, [l])["engine_text"] == "יוחנן"


def test_from_a_hand_drawn_line_the_result_is_manual():
    m = line(1, 100, 900, 100, [], source="manual")
    piece = {"id": "l_dddddddddddd", "order": 0, "region": "main", "status": "pending", "text": "x",
             "baseline": [[100, 100], [900, 100]], "boundary": [[100, 60], [900, 60], [900, 105], [100, 105]],
             "derived_from": [m["id"]]}
    d = pj.derived_line(piece, [m])
    assert d["source"] == "manual" and d["engine_text"] == "" and d["model_version"] is None


def test_decoration_is_never_text_or_training():
    page = {"lines": [dict(line(1, 100, 900, 100, [word("א", 500, y=100)]), status="approved"),
                      dict(line(2, 100, 900, 200, [word("ב", 500, y=200)]), status="approved", region="decoration")]}
    assert [l["id"] for l in pj.approved_lines(page)] == [page["lines"][0]["id"]]
    assert pj.page_text(page) == "א"
    bad = {"id": "l_eeeeeeeeeeee", "region": "decoration", "status": "pending", "source": "engine", "text": "",
           "baseline": [[1, 1], [2, 2]], "boundary": [[1, 1], [2, 1], [2, 2]], "derived_from": "x"}
    assert pj.check_line(bad, 10, 10) == "bad derived_from"
