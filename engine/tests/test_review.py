from maatik_engine import review as rv


def _line(i, text, status="pending"):
    return {"id": f"l_{i:012x}", "order": i, "region": "main", "baseline": [[0, 50 * i + 40], [900, 50 * i + 40]],
            "boundary": [[0, 50 * i], [900, 50 * i], [900, 50 * i + 45], [0, 50 * i + 45]],
            "text": text, "engine_text": text, "words": [], "source": "engine", "status": status}


def test_mechanical_only_moves_spaces_and_quote_marks():
    assert rv.mechanical("כיחטאנו", "כי חטאנו")
    assert rv.mechanical("זצל", 'זצ"ל')
    assert rv.mechanical("האוי בים", "האויבים")
    assert not rv.mechanical("ראשינן", "ראשינו")        # a letter changed
    assert not rv.mechanical("לאץ", "לארץ")              # a letter added
    assert rv.mechanical("ושבעלפק", 'ושבע לפ"ק')          # a space and quote marks only
    assert not rv.mechanical("ור\"ו", 'נר"ו')             # a letter changed


def test_clean_fixes_keeps_only_what_fits():
    band = [_line(0, "כיחטאנו ונשמעפתגם"), _line(1, "ולותוץ לאץ")]
    raw = [{"line": 1, "from": "כיחטאנו", "to": "כי חטאנו", "kind": "split", "why": "חסר רווח"},
           {"line": 2, "from": "לאץ", "to": "לארץ", "kind": "missing", "why": "חסרה ר"},
           {"line": 2, "from": "אינו בשורה", "to": "x", "kind": "word", "why": ""},             # not in the line
           {"line": 1, "from": "ונשמעפתגם", "to": "ונשמע פתגם [הקול]", "kind": "split", "why": ""},  # an explanation
           {"line": 2, "from": "ולותוץ", "to": "ולותוץ את המזבח", "kind": "word", "why": "מילים שלא נקראו"},  # long: fine
           {"line": 9, "from": "לאץ", "to": "לארץ", "kind": "missing", "why": ""}]              # no such line
    out = rv.clean_fixes(raw, band)
    assert [(f["from"], f["mechanical"]) for f in out] == [("כיחטאנו", True), ("לאץ", False), ("ולותוץ", False)]


def test_abbreviations_are_not_opened():
    assert rv.expands_abbreviation('נר"ו', "נטריה רחמנא ופרקיה")
    assert rv.expands_abbreviation("המלאח", "המלאח [המלאך]")
    assert not rv.expands_abbreviation("זצל", 'זצ"ל')
    assert not rv.expands_abbreviation("הנז", "הנשבר")


def test_run_applies_nothing_until_the_owner_takes_it(monkeypatch):
    """15.12.2026: every correction waits for the owner, the clear ones (only spaces or quote
    marks) marked as such; the page is not changed by the review."""
    page = {"lines": [_line(0, "כיחטאנו ראשינן"), _line(1, "ושבעלפק זצל", status="approved")]}
    answers = {0: [{"line": 1, "from": "כיחטאנו", "to": "כי חטאנו", "kind": "split", "why": ""},
                   {"line": 1, "from": "ראשינן", "to": "ראשינו", "kind": "final", "why": ""},
                   {"line": 2, "from": "זצל", "to": 'זצ"ל', "kind": "quotes", "why": ""}]}
    monkeypatch.setattr(rv, "ask_band", lambda client, img, band: (rv.clean_fixes(answers[0], band), {"usd": 0.01}, None))
    import sys
    import types
    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=lambda **k: None))
    review, page = rv.run(page, None)
    st = {(i["from"], i["status"], i["mechanical"]) for i in review["items"]}
    assert st == {("כיחטאנו", "suggested", True), ("ראשינן", "suggested", False), ("זצל", "suggested", True)}
    lines = sorted(page["lines"], key=lambda l: l["order"])
    assert lines[0]["text"] == "כיחטאנו ראשינן" and "ai_fixes" not in lines[0]   # nothing went in
    assert lines[1]["text"] == "ושבעלפק זצל"
    # The owner takes both fixes of the first line, then takes the split back.
    ids = {i["from"]: i["id"] for i in review["items"]}
    out = rv.decide(review, page, accept=[ids["כיחטאנו"], ids["ראשינן"]], reject=[])
    assert out == {"accepted": 2, "undone": 0, "rejected": 0, "missing": []}
    assert lines[0]["text"] == "כי חטאנו ראשינו" and lines[0]["engine_text"] == "כיחטאנו ראשינן"
    assert lines[0]["status"] == "pending"                           # taking a fix never approves the line
    assert {f["from"]: "why" in f for f in lines[0]["ai_fixes"]} == {"כיחטאנו": True, "ראשינן": True}  # for the editor's hover
    out = rv.decide(review, page, accept=[], reject=[ids["כיחטאנו"]])
    assert out == {"accepted": 0, "undone": 1, "rejected": 0, "missing": []}
    assert lines[0]["text"] == "כיחטאנו ראשינו"


def test_decide_keeps_who_made_the_fix():
    """23.12.2026: a code check's own offer that went in is kept with its gate, so the editor
    highlights it as the code's change, not the AI's; the AI's own carries none."""
    page = {"lines": [_line(0, "אמר רזל ונשמע")]}
    lid = page["lines"][0]["id"]
    review = {"revision": 1, "items": [
        {"id": "a", "line_id": lid, "from": "רזל", "to": 'רז"ל', "kind": "quotes", "why": "", "status": "suggested",
         "doubt": True, "gate": "abbreviation"},
        {"id": "b", "line_id": lid, "from": "ונשמע", "to": "ונשמעו", "kind": "missing", "why": "", "status": "suggested"}]}
    out = rv.decide(review, page, accept=["a", "b"], reject=[])
    assert out["accepted"] == 2
    fixes = {f["from"]: f.get("gate") for f in page["lines"][0]["ai_fixes"]}
    assert fixes == {"רזל": "abbreviation", "ונשמע": None}


def test_auto_apply_puts_offers_in_and_leaves_doubts():
    """23.12.2026 ("להכניס מיד עם ביטול"): the AI's offers go into the lines at once, marked auto;
    its doubts and anything on an approved line wait; an auto one can be undone (turned down)."""
    page = {"lines": [_line(0, "כיחטאנו ראשינן"), _line(1, "ושבעלפק זצל", status="approved")]}
    a, b = page["lines"]
    review = {"items": [
        {"id": "1", "line_id": a["id"], "from": "כיחטאנו", "to": "כי חטאנו", "kind": "split", "why": "", "status": "suggested"},
        {"id": "2", "line_id": a["id"], "from": "ראשינן", "to": "ראשינו", "kind": "final", "why": "", "status": "suggested",
         "doubt": True, "gate": "ai_doubt"},
        {"id": "3", "line_id": b["id"], "from": "זצל", "to": 'זצ"ל', "kind": "quotes", "why": "", "status": "suggested"}]}
    assert rv.auto_apply(review, page) == 1
    assert a["text"] == "כי חטאנו ראשינן" and a["status"] == "pending"       # in, the line not approved
    assert [i["status"] for i in review["items"]] == ["auto", "suggested", "suggested"]
    assert a["ai_fixes"][0]["auto"] is True and b["text"] == "ושבעלפק זצל"
    out = rv.decide(review, page, accept=[], reject=["1"])
    assert out["undone"] == 1 and a["text"] == "כיחטאנו ראשינן" and "ai_fixes" not in a
    assert review["items"][0]["status"] == "rejected"                            # counts as wrong for learning
