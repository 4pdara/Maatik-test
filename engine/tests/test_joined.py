from maatik_engine import doubt
from maatik_engine import joined as J

LEX = {"ארבע": 36_000, "מאות": 21_000, "ארבעמאות": 5, "ושבע": 3_700, 'לפ"ק': 1_000, "לפק": 1,
       "שנת": 90_000, "נ\"ו": 6_000, "כל": 500_000}


def test_cuts_into_two_words_of_the_lexicon():
    idx = J.SplitIndex(LEX, min_count=20)
    assert J.splits("ארבעמאות", idx)[0][0] == "ארבע מאות"
    # Whole words only for a word not marked: no abbreviations.
    assert J.splits("כלנו", idx, abbrev=False) == []
    # One letter off and an abbreviation, for a marked word: ושבעלפך -> ושבע לפ"ק.
    assert J.splits("ושבעלפך", idx) == []
    assert J.splits("ושבעלפך", idx, near=True)[0][0] == 'ושבע לפ"ק'


def test_final_letters():
    assert J.with_final("ארבעמ") == "ארבעם" and J.plain("ארבעם") == "ארבעמ"


def test_align_finds_two_words_read_as_one():
    al = J.align_joins("שנת ארבעמאות ושבעלפך".split(), 'שנת ארבע מאות ושבע לפ"ק'.split())
    assert [op for op, _ in al] == ["same", "joined", "joined"]


class FakeLM:
    def line(self, words, prev, nxt):
        return [(-0.3, -0.5, 1) for _ in words]


def test_page_doubt_marks_a_joined_word_and_offers_the_two_words(monkeypatch):
    # The fake model: two words fit, the joined one doesn't.
    monkeypatch.setattr(doubt, "candidate_scores", lambda lm, words, i, cands, prev, nxt:
                        [-1.0 if " " in c else -9.0 for c in cands])

    def w(t):
        return {"text": t, "confidence": 0.99, "box": [0, 0, 1, 1], "alternatives": [], "doubtful": False}
    page = {"lines": [{"id": "a", "order": 0, "source": "engine", "region": "main",
                       "engine_text": "שנת ארבעמאות", "words": [w("שנת"), w("ארבעמאות")]}]}
    idx = J.SplitIndex(LEX, min_count=5)
    marks = doubt.page_doubt(page, FakeLM(), LEX, None, splitter=idx)
    m = marks["a"][1]
    assert m["joined"] and m["level"] == "check" and m["alt"][0] == "ארבע מאות"
    assert "joined" not in marks["a"][0]
    # In the manuscript's approved lines as one word: left alone.
    marks = doubt.page_doubt(page, FakeLM(), LEX, None, splitter=idx, own={"ארבעמאות": 2})
    assert "joined" not in marks["a"][1]


def test_place_split_first_only_when_it_fits_as_well_as_the_best_word(monkeypatch):
    from maatik_engine import doubt

    j = {"split": "כי סובר", "mark": True, "dist": 1}
    monkeypatch.setattr(doubt, "candidate_scores", lambda lm, words, i, cands, prev, nxt: [-2.0, -6.0])
    assert doubt.place_split(None, ["כיסובר"], 0, "כיסובר", "", "", ["כיסוי", "כיסוף"], j) == ["כיסוי", "כי סובר", "כיסוף"]
    monkeypatch.setattr(doubt, "candidate_scores", lambda lm, words, i, cands, prev, nxt: [-6.0, -2.0])
    assert doubt.place_split(None, ["כיסובר"], 0, "כיסובר", "", "", ["כיסוי", "כיסוף"], j) == ["כי סובר", "כיסוי", "כיסוף"]
    assert doubt.place_split(None, ["כיסובר"], 0, "כיסובר", "", "", [], j) == ["כי סובר"]
