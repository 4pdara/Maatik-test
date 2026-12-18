import io
import zipfile

import pytest

from maatik_engine import textops as tx


def line(i, text, status="pending", order=None, region="main"):
    return {"id": f"l_{i:012x}", "order": i if order is None else order, "text": text, "status": status,
            "region": region, "engine_text": text, "words": [{"text": "x"}], "source": "engine"}


def test_whole_word_does_not_match_inside_a_word():
    pat = tx.pattern("רבנן", whole=True)
    page = {"lines": [line(1, "מצו רבנן, ואמרו"), line(2, "רבננא קדישא"), line(3, "ורבנן")]}
    hits = tx.search_page(page, pat)
    assert [h["line_id"] for h in hits] == [line(1, "")["id"]]
    assert hits[0]["spans"] == [[4, 8]]


def test_gershayim_are_part_of_the_word():
    pat = tx.pattern("ז״ל", whole=True)
    assert tx.search_page({"lines": [line(1, "אמר ז״ל כך")]}, pat)
    assert not tx.search_page({"lines": [line(1, "אמר ז״לה כך")]}, pat)


def test_maqaf_separates_words():
    pat = tx.pattern("כל", whole=True)
    assert tx.search_page({"lines": [line(1, "יכין כל־אדם")]}, pat)
    assert not tx.search_page({"lines": [line(1, "וכלל")]}, pat)


def test_substring_search_and_bad_input():
    assert tx.search_page({"lines": [line(1, "ורבנן")]}, tx.pattern("רבנן", whole=False))
    with pytest.raises(ValueError):
        tx.pattern("   ", whole=True)
    with pytest.raises(ValueError):
        tx.pattern("א" * 201, whole=True)


def test_regex_characters_are_literal():
    pat = tx.pattern("(א)", whole=False)
    assert tx.search_page({"lines": [line(1, "ב (א) ג")]}, pat)
    assert not tx.search_page({"lines": [line(1, "ב א ג")]}, pat)


def test_replace_only_chosen_lines_and_keeps_engine_reading():
    page = {"lines": [line(1, "תקנו רבנן", status="approved"), line(2, "תקנו רבנן")]}
    pat = tx.pattern("תקנו", whole=True)
    n = tx.replace_in_page(page, pat, "מצו", {page["lines"][0]["id"]})
    assert n == 1
    a, b = page["lines"]
    assert a["text"] == "מצו רבנן" and a["status"] == "approved" and a["engine_text"] == "תקנו רבנן"
    assert a["words"] == [{"text": "x"}]
    assert b["text"] == "תקנו רבנן"


def test_replace_with_nothing_tidies_spaces_and_unapproves_an_empty_line():
    page = {"lines": [line(1, "א ב ג", status="approved"), line(2, "ב", status="approved")]}
    ids = {l["id"] for l in page["lines"]}
    assert tx.replace_in_page(page, tx.pattern("ב", whole=True), "", ids) == 2
    assert page["lines"][0]["text"] == "א ג" and page["lines"][0]["status"] == "approved"
    assert page["lines"][1]["text"] == "" and page["lines"][1]["status"] == "pending"


def test_docx_has_folio_headings_lines_in_order_and_rtl():
    ex = pytest.importorskip("maatik_engine.export_docx")
    pages = [
        (1, "דף א ע״א", {"lines": [line(2, "שורה שנייה", order=1), line(1, "שורה ראשונה", order=0),
                                   line(3, "הערה", order=2, region="margin")]}),
        (2, None, {"lines": [line(4, "לא מאושרת"), line(5, "מאושרת", status="approved", order=5)]}),
    ]
    data = ex.build("כתב יד לדוגמה", pages)
    xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode()
    order = [xml.index(t) for t in ("כתב יד לדוגמה", "דף א ע״א", "שורה ראשונה", "שורה שנייה",
                                     "[בשוליים: הערה]", "עמוד 2", "לא מאושרת", "מאושרת")]
    assert order == sorted(order)
    assert "<w:bidi/>" in xml and "<w:rtl/>" in xml

    only = zipfile.ZipFile(io.BytesIO(ex.build("x", pages, approved_only=True))).read("word/document.xml").decode()
    assert "לא מאושרת" not in only and "מאושרת" in only


def test_model_reading_export_ignores_human_edits_and_approvals():
    from maatik_engine import pagejson as pj

    ex = pytest.importorskip("maatik_engine.export_docx")
    edited = dict(line(1, "טקסט מתוקן ומאושר", status="approved"), engine_text="קריאה מקורית של המודל",
                  marks=[{"kind": "erased", "start": 0, "end": 4, "t": "טקסט"}])
    manual = dict(line(2, "שורה ידנית", status="approved"), engine_text="", source="manual")
    page = {"lines": [edited, manual]}

    assert "קריאה מקורית של המודל" in pj.page_text(page, source="model")
    assert "טקסט מתוקן" not in pj.page_text(page, source="model")
    assert "שורה ידנית" not in pj.page_text(page, source="model")
    assert "[מחוק:" not in pj.page_text(page, source="model")
    assert "[מחוק: טקסט]" in pj.page_text(page, source="current")

    xml = zipfile.ZipFile(io.BytesIO(ex.build("x", [(1, None, page)], source="model"))).read("word/document.xml").decode()
    assert "קריאה מקורית של המודל" in xml
    assert "טקסט מתוקן" not in xml and "שורה ידנית" not in xml

