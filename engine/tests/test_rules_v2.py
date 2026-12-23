"""Rules v2 and the code changes it needs (22.12.2026): crossed-out words, ׳ and ״ as one sign,
the same words twice in a line, a word inserted above the line, the learned lists' new form, and
the choice of rules per manuscript. No AI is asked here."""

import json

from maatik_engine import fix_gates as fg
from maatik_engine import learning as ln
from maatik_engine import review as rv
from maatik_engine import rules_experiment as rx
from maatik_engine import rules_v2
from maatik_engine.metrics import score
from maatik_engine.proofread_compare import apply_fixes


def _line(i, text):
    return {"id": f"l_{i:012x}", "order": i, "region": "main", "baseline": [[0, 40], [900, 40]],
            "boundary": [[0, 0], [900, 0], [900, 45], [0, 45]], "text": text, "engine_text": text,
            "words": [], "source": "engine", "status": "pending"}


def test_strike_in_to_is_kept_and_checked():
    band = [_line(0, "אמר לו הדבר הזה")]
    raw = [{"line": 1, "from": "לו", "to": "~~לו~~", "kind": "word", "why": "קו מחיקה על המילה"},
           {"line": 1, "from": "הדבר", "to": "הד~~בר~~", "kind": "word", "why": ""},       # not a whole word
           {"line": 1, "from": "הזה", "to": "~הזה", "kind": "word", "why": ""}]               # a stray ~
    out = rv.clean_fixes(raw, band)
    assert [(f["from"], f["to"]) for f in out] == [("לו", "~~לו~~")]
    assert not out[0]["mechanical"]          # a strike is a reading of the scan, never ticked ahead
    assert rv.plain("אמר ~~לו~~ הדבר") == "אמר לו הדבר" and rv.struck("~~לו~~ ~~הדבר~~") == ["לו", "הדבר"]


def test_taking_a_strike_keeps_the_word_and_marks_it_erased():
    l = _line(0, "אמר לו הדבר")
    assert rv.apply_to_line(l, "לו", "~~לו~~")
    assert l["text"] == "אמר לו הדבר"
    assert l["marks"] == [{"kind": "erased", "start": 4, "end": 6, "t": "לו"}]
    assert rv.undo_on_line(l, "לו", "~~לו~~")
    assert l["text"] == "אמר לו הדבר" and "marks" not in l


def test_decide_with_a_strike_and_back():
    page = {"lines": [_line(0, "ואמרלו הדבר")]}
    review = {"items": [{"id": "r1", "line_id": page["lines"][0]["id"], "from": "ואמרלו", "to": "ואמר ~~לו~~",
                         "kind": "word", "why": "", "status": "suggested"}]}
    assert rv.decide(review, page, ["r1"], [])["accepted"] == 1
    l = page["lines"][0]
    assert l["text"] == "ואמר לו הדבר" and l["marks"][0]["t"] == "לו" and l["marks"][0]["start"] == 5
    assert rv.decide(review, page, [], ["r1"])["undone"] == 1
    assert l["text"] == "ואמרלו הדבר" and "marks" not in l


def test_only_geresh_against_gershayim_is_not_a_correction():
    band = [_line(0, "מוהר׳ר זצ״ל")]
    raw = [{"line": 1, "from": "מוהר׳ר", "to": "מוהר״ר", "kind": "quotes", "why": ""},
           {"line": 1, "from": "זצ״ל", "to": "זצ\"ל", "kind": "quotes", "why": ""}]
    assert rv.clean_fixes(raw, band) == []


def test_the_metric_counts_geresh_and_gershayim_as_one():
    pairs = [("מוהר׳ר זצ\"ל", "מוהר״ר זצ״ל")]
    assert score(pairs)["wer"] > 0                      # the models' own count: as it was
    assert score(pairs, quotes_same=True)["wer"] == 0   # the proofreading count (22.12.2026)


def test_the_same_words_twice_in_a_line_become_a_doubt():
    band = [_line(0, "על על הדבר")]
    out = rv.clean_fixes([{"line": 1, "from": "על", "to": "אל", "kind": "letter", "why": ""}], band)
    assert out[0]["ambiguous"]
    keep, held = fg.Gates().split(out, {band[0]["id"]: band[0]["text"]})
    assert not keep and held[0]["gate"] == "ambiguous" and held[0]["preticked"]   # ticked since 23.12.2026
    # with a neighbouring word it is one place, and it is taken
    out = rv.clean_fixes([{"line": 1, "from": "על הדבר", "to": "אל הדבר", "kind": "letter", "why": ""}], band)
    assert "ambiguous" not in out[0]


def test_a_word_inserted_above_the_line_is_not_a_big_change():
    assert fg.big_change("לו", "לו את הדבר")                         # any other kind: still held
    assert not fg.big_change("לו", "לו את הדבר", kind="word")       # an insertion of whole words
    assert fg.big_change("לו", "את הדבר", kind="word")              # the old word dropped: not an insertion
    assert not fg.big_change("לו", "~~לו~~", kind="word")            # a strike keeps every letter


def test_a_strike_is_judged_by_its_words():
    cur, judged = apply_fixes("אמר לו הדבר", "אמר לו הדבר", [{"from": "לו", "to": "~~לו~~"}])
    assert cur == "אמר לו הדבר" and judged[0]["verdict"] == "neutral"


def test_engine_list_has_its_denominator_and_glossary_its_names():
    m = rx.engine_mistakes([("שלומ עליכמ", "שלום עליכם"), ("שלומ", "שלומ")])
    row = next(r for r in m["words"] if r[:2] == ["שלומ", "שלום"])
    assert row[2] == 1 and row[3] == 2                       # wrong once, read twice
    g = rx.glossary(["אמר ר׳ יוסף ז״ל", "כתב מוהר״ר יוסף", "הרב אברהם"])
    assert ["יוסף", 2] in g["names"] and ["אברהם", 1] in g["names"]


def test_v2_request_formats_and_lists_its_evidence():
    p = rules_v2.prompt_with({"letters": [["ב", "כ", 3, 40]], "words": []}, {"abbreviations": [["ז״ל", 4]], "names": [["יוסף", 2]], "words": [["אמר", 9]]},
                             [{"from": "אמרם", "to": "אמרמ", "approved": "אמרם"}])
    text = p.format(n=2, lines="1: אמר\n2: לו")
    assert "1: אמר" in text and '"to":"~~לו~~"' in text
    assert "(3/40)" in text and "Names: יוסף" in text and "אמר," not in text.split("Names:")[1]
    assert "this proofreading model that a person rejected" in text


def test_rules_per_manuscript(tmp_path):
    ms = tmp_path / "ms-x"
    ms.mkdir()
    data = {"engine_mistakes": {"letters": [], "words": []}, "glossary": {"abbreviations": [], "words": [], "names": []},
            "own_mistakes": []}
    assert ln.rules_of(ms) == "v1" and "Rules for these manuscripts" in ln.prompt_for(data, ln.rules_of(ms))
    (ms / "manuscript.json").write_text(json.dumps({"review_rules": "v2"}), encoding="utf-8")
    assert ln.rules_of(ms) == "v2" and "DECISION ORDER" in ln.prompt_for(data, "v2")
    (ms / "manuscript.json").write_text(json.dumps({"review_rules": "v9"}), encoding="utf-8")
    assert ln.rules_of(ms) == "v1"


def test_own_mistakes_only_from_the_model_that_runs(tmp_path):
    ms = tmp_path / "ms-x"
    (ms / "reviews").mkdir(parents=True)
    (ms / "pages").mkdir()
    for n, model in ((1, "claude-opus-5-5"), (2, "gemini-4-neon (חשיבה low) + כללים")):
        (ms / "reviews" / f"{n:04d}.json").write_text(json.dumps({"at": f"2026-12-2{n}", "model": model, "items": [
            {"id": "r1", "line_id": "l_x", "from": f"א{n}", "to": f"ב{n}", "kind": "letter", "status": "rejected"}]}),
            encoding="utf-8")
    data = ln.build(ms)
    assert [o["from"] for o in data["own_mistakes"]] == ["א2"]
