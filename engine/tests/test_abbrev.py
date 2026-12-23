"""Abbreviation marks against the manuscript's approved text (no AI)."""

from maatik_engine import abbrev
from maatik_engine import fix_gates as fg


def test_offers_the_manuscripts_own_mark():
    idx = abbrev.Index(["אמר ז״ל ר׳ יוסף", "כתב ז״ל", "וכן ז״ל ר׳ משה", "על הדבר", "על זה"])
    assert idx.offer("זל") == "ז״ל"            # always marked here
    assert idx.offer("ר") == "ר״"              # ׳ and ״ as one sign
    assert idx.offer("ז׳ל") is None             # the same mark: nothing to offer
    assert idx.offer("ע״ל") == "על"             # written plain here
    assert idx.offer("משה") is None             # no mark either way


def test_fixes_are_doubts_and_skip_what_the_ai_covers():
    idx = abbrev.Index(["אמר ז״ל", "כתב ז״ל", "וכן ז״ל"])
    out = abbrev.fixes("l1", "אמר זל זל:", idx)
    assert [(f["from"], f["to"]) for f in out] == [("זל", "ז״ל"), ("זל:", "ז״ל:")]
    assert all(f["doubt"] and f["gate"] == "abbreviation" for f in out)
    assert abbrev.fixes("l1", "אמר זל", idx, skip={1}) == []


def test_number_and_duplicate_doubts_come_ticked():
    assert {"engine_score", "number", "ambiguous"} <= fg.PRETICKED and "ai_doubt" not in fg.PRETICKED
