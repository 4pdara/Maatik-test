"""Erased words and holes marked by the proofreader (maatik_engine/textmarks.py)."""

from maatik_engine import pagejson as pj
from maatik_engine import textmarks as tm


def _line(text, marks=None, status="approved"):
    l = {"id": "l_000000000001", "order": 0, "region": "main", "baseline": [[0, 10], [100, 10]],
         "boundary": [[0, 0], [100, 0], [100, 20], [0, 20]], "text": text, "words": [], "engine_text": text,
         "llm": None, "source": "engine", "status": status, "model_version": None}
    if marks is not None:
        l["marks"] = marks
    return l


def test_clean_keeps_good_marks_in_order_and_drops_bad_ones():
    text = "אמר רבי יוסי בשם רבי"
    ms = tm.clean(text, [
        {"kind": "hole", "start": 13, "end": 16, "t": "בשם"},
        {"kind": "erased", "start": 4, "end": 8, "t": "רבי ", "box": [1, 2, 3, 4]},
        {"kind": "stain", "start": 0, "end": 3},          # unknown kind
        {"kind": "erased", "start": 5, "end": 2},         # backwards
        {"kind": "erased", "start": 6, "end": 9},         # overlaps the erased one
        "nonsense",
    ])
    assert [(m["kind"], m["start"], m["end"], m["t"]) for m in ms] == [("erased", 4, 8, "רבי "), ("hole", 13, 16, "בשם")]
    assert ms[0]["box"] == [1, 2, 3, 4] and "box" not in ms[1]
    assert tm.clean(text, []) is None and tm.clean(text, None) is None


def test_mark_finds_its_words_again_after_the_text_changed_before_it():
    old = "אמר רבי יוסי"
    m = tm.clean(old, [{"kind": "erased", "start": 8, "end": 12}])[0]
    assert m["t"] == "יוסי"
    new = "ואמר לו רבי יוסי"
    m2 = tm.clean(new, [m])[0]
    assert new[m2["start"]:m2["end"]] == "יוסי"
    # The marked words are gone: the mark goes too.
    assert tm.clean("אמר רבי", [m]) is None


def test_point_mark_stays_inside_the_text():
    ms = tm.clean("אמר", [{"kind": "hole", "start": 9, "end": 9, "t": ""}])
    assert ms == [{"kind": "hole", "start": 3, "end": 3, "t": ""}]


def test_render_signs_on_export():
    text = "אמר רבי יוסי בשם"
    marks = [{"kind": "erased", "start": 4, "end": 7, "t": "רבי"}, {"kind": "hole", "start": 13, "end": 13, "t": ""}]
    assert tm.render(text, marks) == "אמר [מחוק: רבי] יוסי [חור]בשם"
    assert tm.render(text, None) == text


def test_page_text_and_training():
    read = _line("אמר רבי יוסי", [{"kind": "erased", "start": 4, "end": 7, "t": "רבי"}])
    hole = dict(_line("בשם רבי", [{"kind": "hole", "start": 0, "end": 3, "t": "בשם"}]), id="l_000000000002", order=1)
    gone = dict(_line("ואמר ", [{"kind": "erased", "start": 5, "end": 5, "t": ""}]), id="l_000000000003", order=2)
    page = {"schema_version": 1, "revision": 1, "image": {"file": "x.jpg", "width": 100, "height": 100},
            "lines": [read, hole, gone]}
    assert pj.page_text(page).splitlines() == ["אמר [מחוק: רבי] יוסי", "[חור: בשם] רבי", "ואמר [מחוק]"]
    # Only the line whose erased word was read still teaches the model.
    assert [l["id"] for l in pj.training_page(page)["lines"]] == ["l_000000000001"]
    assert tm.count(page) == {"erased": 2, "hole": 1}
