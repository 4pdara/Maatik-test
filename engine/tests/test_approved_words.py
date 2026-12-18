from maatik_engine import approved_words as aw


def _page(*lines):
    return {"lines": [{"id": f"l{i}", "status": s, "region": r, "text": t} for i, (t, s, r) in enumerate(lines)]}


def test_page_forms_only_approved_text_lines():
    p = _page(("שָׁלוֹם, עליכם.", "approved", "main"), ("ועל ישראל", "pending", "main"),
              ("ר\"ת אמן", "approved", "margin"), ("קכג", "approved", "folio"), ("יוסף", "approved", "signature"),
              ("abc 12 שלום", "approved", "main"))
    assert aw.page_forms(p) == sorted({"שלום", "עליכם", 'ר"ת', "אמן"})
    assert aw.page_forms(p, keep=lambda f: f != "אמן") == sorted({"שלום", "עליכם", 'ר"ת'})
    assert aw.page_forms(None) == []


def test_index_pages_removed_and_manuscripts():
    i = aw.empty()
    i = aw.set_page(i, "a", 1, ["שלום", "עליכם"])
    i = aw.set_page(i, "a", 2, ["שלום"])
    i = aw.set_page(i, "b", 1, ["אמן"])
    assert aw.counts(i) == {"שלום": 2, "עליכם": 1, "אמן": 1}
    i = aw.set_page(i, "a", 1, [])  # approval taken back on page 1
    assert aw.known(i) == {"שלום", "אמן"} and "a/0001" not in i["pages"]
    i = aw.remove(i, "שלום", "2026-12-16T08:00:00+00:00", "moti")
    assert aw.known(i) == {"אמן"}
    i = aw.set_page(i, "a", 3, ["שלום"])  # approved again elsewhere: stays out
    assert aw.known(i) == {"אמן"}
    i = aw.unremove(i, "שלום")
    assert aw.known(i) == {"שלום", "אמן"}
    i = aw.drop_manuscript(i, "a")
    assert aw.known(i) == {"אמן"}


def test_counts_db_and_scope(tmp_path):
    db = tmp_path / "counts.sqlite"
    assert aw.build_count_db(db, [{"שלום": 5, 'ר"ת': 2}, {"שלום": 3}]) == 2
    assert aw.lexicon_counts(db, ["שלום", 'ר"ת', "אין"]) == {"שלום": 8, 'ר"ת': 2, "אין": 0}
    i = aw.set_page(aw.set_page(aw.empty(), "a", 1, ["שלום"]), "b", 1, ["אמן"])
    assert aw.known(i, "a") == {"שלום"} and aw.known(i, "ab") == set() and aw.known(i) == {"שלום", "אמן"}
