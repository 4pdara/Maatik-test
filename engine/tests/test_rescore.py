"""Scoring a saved run again with code changes only, and the residual classes (no AI)."""

import json

from maatik_engine import rescore


def _alto(lines):
    s = '<alto xmlns="http://www.loc.gov/standards/alto/ns-v4#"><Layout><Page><PrintSpace>'
    for lid, t in lines:
        s += f'<TextLine ID="{lid}">' + "".join(f'<String CONTENT="{w}" WC="0.9"/>' for w in t.split()) + "</TextLine>"
    return s + "</PrintSpace></Page></Layout></alto>"


def _folder(tmp_path):
    f = tmp_path / "run"
    (f / "work" / "in").mkdir(parents=True)
    (f / "work" / "read").mkdir(parents=True)
    (f / "work" / "in" / "0017.xml").write_text(_alto([("l1", "אמר לו הדבר הזה"), ("l2", "כתב ר׳ יוסף ז״ל")]), encoding="utf-8")
    (f / "work" / "read" / "0017.xml").write_text(_alto([("l1", "אמרלו הדבר הזא"), ("l2", "כתב ר יוסף זל")]), encoding="utf-8")
    (f / "fixes-neon_low.json").write_text(json.dumps([{"line_id": "0017/l1", "from": "אמרלו", "to": "אמר לו", "verdict": "right"}]),
                                          encoding="utf-8")
    (f / "doubts-neon_low.json").write_text(json.dumps([
        {"line_id": "0017/l1", "from": "הזא", "to": "הזה", "gate": "number", "preticked": False, "verdict": "right"}]),
        encoding="utf-8")
    return f


def test_variants(tmp_path):
    data = rescore.load(_folder(tmp_path), "neon_low")
    assert data["hyp"]["0017/l2"] == "כתב ר יוסף זל" and data["lines"]["0017"][0]["words"][0]["confidence"] == 0.9
    rep = rescore.run(data, ["כתב ר׳ משה ז״ל", "אמר ר׳ יוסף ז״ל"], {"0017/l2": [False, True, False, False]})
    v = rep["variants"]
    # as run: the number doubt shown only (a right fix held back); ר and זל unmarked by the AI
    assert v["as_run"]["classes"] == {"blocked": 1, "engine_marked": 1, "hidden": 1}
    # ticked: the number fix goes in
    assert v["number_and_duplicate_ticked"]["wrong_words"] == 2
    # the abbreviation check offers ר׳ and ז״ל; ticked, both go in
    assert rep["abbreviation_check"] == {"offers": 2, "right": 2}
    assert v["plus_abbreviation_as_doubts"]["classes"] == {"blocked": 2}
    assert v["plus_abbreviation_ticked"]["wrong_words"] == 0 and v["plus_abbreviation_ticked"]["words_pct"] == 100.0
