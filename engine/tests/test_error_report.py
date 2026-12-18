import json

from maatik_engine import calibrate
from maatik_engine import error_report as er


def test_char_ops_names_substitution_missed_and_added():
    ops = er.char_ops("בהלכתן", "כהלכתן")
    assert [o for o in ops if o[0] != "same"] == [("sub", "כ", "ב")]
    assert [o for o in er.char_ops("חו", 'ח"ו') if o[0] != "same"] == [("del", '"', "")]
    assert [o for o in er.char_ops("אבגד", "אבג") if o[0] != "same"] == [("ins", "", "ד")]
    assert er.char_ops("", "") == []


def test_diff_segments_join_neighbouring_edits():
    segs = er.diff_segments("שלא בהלכתן חו", 'שלא כהלכתן ח"ו')
    assert segs[0] == {"t": "same", "ref": "שלא ", "hyp": "שלא "}
    diffs = [s for s in segs if s["t"] == "diff"]
    assert diffs == [{"t": "diff", "ref": "כ", "hyp": "ב"}, {"t": "diff", "ref": '"', "hyp": ""}]
    assert "".join(s["ref"] for s in segs) == 'שלא כהלכתן ח"ו'
    assert "".join(s["hyp"] for s in segs) == "שלא בהלכתן חו"


def test_build_counts_confusions_words_pages_and_orders_lines_worst_first():
    rows = [
        {"page": 2, "line_id": "a", "order": 0, "ref": 'שלא כהלכתן ח"ו', "hyp": "שלא בהלכתן חו"},
        {"page": 2, "line_id": "b", "order": 1, "ref": "כי כל", "hyp": "בי בל"},
        {"page": 6, "line_id": "c", "order": 0, "ref": "מצו רבנן", "hyp": "מצו רבנן"},
    ]
    rep = er.build(rows)
    assert rep["confusions"][0]["ref"] == "כ" and rep["confusions"][0]["hyp"] == "ב"
    assert rep["confusions"][0]["count"] == 3
    assert rep["confusions"][0]["example"] == {"page": 2, "line_id": "a", "order": 0}
    assert rep["missed"] == [{"char": '"', "count": 1, "share": 0.25, "example": {"page": 2, "line_id": "a", "order": 0}}]
    assert rep["errors"] == {"total": 4, "substituted": 3, "missed": 1, "added": 0}
    words = {w["word"]: w for w in rep["words"]}
    assert words["כהלכתן"]["read_as"] == [{"text": "בהלכתן", "count": 1}]
    assert set(words) == {"כהלכתן", 'ח"ו', "כי", "כל"}
    assert [p["page"] for p in rep["pages"]] == [2, 6] and rep["pages"][1]["cer"] == 0
    assert [l["line_id"] for l in rep["lines"]] == ["b", "a", "c"]
    assert rep["lines_perfect"] == 1 and rep["lines_total"] == 3
    assert rep["score"]["lines"] == 3
    json.dumps(rep, ensure_ascii=False)


def test_missing_word_pairs_with_nothing():
    rep = er.build([{"page": 1, "line_id": "a", "order": 0, "ref": "אמר רבי יוחנן", "hyp": "אמר יוחנן"}])
    assert rep["words"] == [{"word": "רבי", "count": 1, "read_as": [{"text": "", "count": 1}]}]


def test_error_rows_reads_only_approved_lines_of_test_pages(tmp_path, monkeypatch):
    ms = tmp_path / "ms"
    (ms / "pages").mkdir(parents=True)
    (ms / "manuscript.json").write_text(json.dumps({"split": {"test": [2], "train": [1]}}))

    def page(n):
        return {"schema_version": 1, "revision": 1, "image": {"file": f"{n:04d}.jpg", "width": 100, "height": 100},
                "lines": [
                    {"id": f"l_00000000000{n}", "order": 0, "region": "main", "baseline": [[1, 10], [90, 10]],
                     "boundary": [[1, 1], [90, 1], [90, 20], [1, 20]], "text": "אמת", "words": [], "engine_text": "",
                     "llm": None, "source": "engine", "status": "approved", "model_version": None},
                    {"id": f"l_00000000001{n}", "order": 1, "region": "main", "baseline": [[1, 40], [90, 40]],
                     "boundary": [[1, 30], [90, 30], [90, 50], [1, 50]], "text": "לא מאושרת", "words": [],
                     "engine_text": "", "llm": None, "source": "engine", "status": "pending", "model_version": None},
                ]}

    for n in (1, 2):
        (ms / "pages" / f"{n:04d}.json").write_text(json.dumps(page(n)))
        (ms / "pages" / f"{n:04d}.jpg").write_bytes(b"")
    seen = {}

    def fake_read(model, altos, work, threads=2):
        seen["files"] = [a.name for a in altos]
        return [("0002", "l_000000000002", "אמת", "אמח")]

    monkeypatch.setattr(calibrate, "read_lines", fake_read)
    rows = calibrate.error_rows(ms, tmp_path / "model", tmp_path / "work")
    assert seen["files"] == ["0002.xml"]
    assert rows == [{"page": 2, "line_id": "l_000000000002", "order": 0, "ref": "אמת", "hyp": "אמח",
                     "original": "", "original_model": None}]
    xml = (tmp_path / "work" / "in" / "0002.xml").read_text(encoding="utf-8")
    assert "לא מאושרת" not in xml


def test_original_reading_is_scored_next_to_the_current_model():
    rep = er.build([{"page": 1, "line_id": "a", "order": 0, "ref": "אבגד", "hyp": "אבגד",
                     "original": "אבגה", "original_model": "base:ppocrv6-small"}])
    assert rep["score"]["cer"] == 0
    assert rep["original"]["cer"] == 0.25 and rep["original"]["models"] == ["base:ppocrv6-small"]
    assert er.build([{"page": 1, "line_id": "a", "order": 0, "ref": "א", "hyp": "א"}])["original"] is None
