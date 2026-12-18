from maatik_engine import suggest as sg


def test_look_alike_letters_count_half():
    assert sg.letter_distance("דבר", "רבר") == 0.5
    assert sg.letter_distance("דבר", "שבר") == 1.0
    assert sg.letter_distance("דבר", "דבר") == 0.0


def test_candidates_near_the_word_with_the_engines_own_reading():
    idx = sg.LexiconIndex({"דבר": 500, "רבר": 3, "דברי": 300, "שמע": 900, "בדר": 4}, min_count=2)
    rows = sg.candidates("רבר", idx)
    forms = [w for w, _, _ in rows]
    assert "רבר" in forms and "דבר" in forms and "שמע" not in forms
    assert dict((w, d) for w, _, d in rows)["דבר"] == 0.5
    # The manuscript's own approved words count strongly.
    own = sg.candidates("רבר", idx, own={"רביר": 3})
    assert "רביר" in [w for w, _, _ in own]


def test_rank_weighs_fit_frequency_and_changes():
    rows = [("רבר", 3, 0.0), ("דבר", 500, 0.5)]
    ranked = sg.rank(rows, [-9.0, -2.0])
    assert ranked[0][0] == "דבר"


def test_alternatives_leave_out_the_engines_own_reading(monkeypatch):
    from maatik_engine import doubt
    idx = sg.LexiconIndex({"דבר": 500, "רבר": 3, "דברי": 300, "בדר": 4}, min_count=2)
    # A fake language model: the closer to "דבר", the better.
    monkeypatch.setattr(doubt, "candidate_scores", lambda lm, words, i, cands, prev, nxt:
                        [0.0 if c == "דבר" else -5.0 for c in cands])
    alt = doubt.alternatives_for(None, ["רבר", "גדול"], 0, "רבר", "", "", idx, None)
    assert alt[0] == "דבר" and "רבר" not in alt and len(alt) <= 3


def test_alternatives_take_in_berels_own_guesses(monkeypatch):
    """A word the lexicon index has not near enough, but BEREL guesses in context, is offered."""
    from maatik_engine import doubt
    idx = sg.LexiconIndex({"גדול": 500}, min_count=2)
    monkeypatch.setattr(doubt, "fill_guesses", lambda lm, words, i, prev, nxt: ["דבר", "שלום", "##ים"])
    monkeypatch.setattr(doubt, "candidate_scores", lambda lm, words, i, cands, prev, nxt:
                        [0.0 if c == "דבר" else -5.0 for c in cands])
    alt = doubt.alternatives_for(object(), ["רבר", "גדול"], 0, "רבר", "", "", idx, None)
    assert alt and alt[0] == "דבר" and "שלום" not in alt   # שלום is more than two letters off
