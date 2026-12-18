from maatik_engine.placement import page_report, suspect


def L(text, engine, status="pending"):
    return {"region": "main", "source": "engine", "status": status, "text": text, "engine_text": engine}


def test_one_letter_off_is_fine_other_lines_text_is_suspect():
    assert not suspect(L("אטום ביורה דעה סימן לו", "אטום ביורה דעה סימק לו"))
    assert suspect(L("והנה טקסט אחר לגמרי משורה אחרת", "אטום ביורה דעה סימק לו דנא"))
    assert not suspect(L("והנה טקסט אחר לגמרי משורה אחרת", "אטום ביורה דעה סימק לו דנא", status="approved"))


def test_page_is_off_only_when_several_lines_are():
    good = [L("שורה טובה שנקראה", "שורה טובה שנקראה")] * 10
    bad = [L("והנה טקסט אחר לגמרי משורה אחרת", "אטום ביורה דעה סימק לו דנא")]
    assert page_report({"lines": good + bad})["off"] is False
    r = page_report({"lines": good + bad * 3})
    assert r["suspect"] == 3 and r["off"] is True
