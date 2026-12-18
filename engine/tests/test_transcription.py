import io

import pytest

from maatik_engine import pagejson as pj
from maatik_engine import transcription as tr
from maatik_engine.layout import furniture_kinds


def line(i, text, y, x0=100, x1=900, status="pending", source="engine"):
    return {"id": f"l_{i:012x}", "order": i, "region": "main", "baseline": [[x0, y], [x1, y]],
            "boundary": [[x0, y - 30], [x1, y - 30], [x1, y + 5], [x0, y + 5]], "text": text,
            "words": [], "engine_text": text, "llm": None, "source": source, "status": status,
            "model_version": "base:ppocrv6-small"}


BODY = ["אחר קריאת התורה יכין כל אדם את עצמו", "לקיים מצות עשה של תקיעת שופר שכתוב",
        "בתורה יום תרועה יהיה לכם ויוסיף חרדה", "על חרדתו כי אעפ שתקיעת שופר בר״ה היא"]
TRUTH = ["אחר קריאת התורה יכין כל אדם את עצמו", "לקיים מצות עשה של תקיעת שופר שכתוב",
         "בתורה יום תרועה יהיה לכם ויוסיף חרדה", 'על חרדתו כי אע"פ שתקיעת שופר בר"ה היא']


def page(lines, revision=1):
    return {"schema_version": 1, "revision": revision, "image": {"file": "0001.jpg", "width": 1000, "height": 1500},
            "lines": lines}


def furnished_page():
    ls = [line(0, "שחרית של ר״ה", 40, 400, 600), line(1, "רמא", 45, 850, 900)]
    ls += [line(i + 2, t, 120 + 50 * i) for i, t in enumerate(BODY)]
    ls.append(line(6, "בשמים", 600, 100, 220))
    return page(ls)


def test_furniture_kinds_head_folio_catchword():
    p = furnished_page()
    kinds = furniture_kinds(p["lines"])
    by_text = {l["text"]: kinds.get(l["id"]) for l in p["lines"]}
    assert by_text["שחרית של ר״ה"] == "heading"
    assert by_text["רמא"] == "folio"
    assert by_text["בשמים"] == "catchword"
    assert all(by_text[t] is None for t in BODY)


def test_apply_approves_solid_lines_marks_furniture_and_keeps_engine_reading():
    p = furnished_page()
    rep = tr.apply([(1, p)], " ".join(TRUTH), file_name="t.docx", by="yosef")
    body = [l for l in p["lines"] if l["region"] == "main"]
    assert [l["text"] for l in body] == TRUTH
    assert all(l["status"] == "approved" for l in body)
    assert body[3]["engine_text"] == BODY[3]
    regions = {l["text"]: l["region"] for l in p["lines"]}
    assert regions["שחרית של ר״ה"] == "heading" and regions["רמא"] == "folio" and regions["בשמים"] == "catchword"
    assert p["revision"] == 2 and p["imported"]["revision"] == 2 and p["imported"]["by"] == "yosef"
    assert rep["totals"]["approved"] == 4 and rep["totals"]["heading"] == 1
    assert rep["model_alone"]["lines"] == 4 and rep["model_alone"]["cer"] > 0
    assert rep["pages_written"] == 1 and rep["pages_protected"] == []


def test_worked_pages_are_not_written_but_still_anchor_the_alignment():
    worked = page([line(0, BODY[0], 100), line(1, BODY[1], 150, status="approved")])
    worked["lines"][1]["text"] = TRUTH[1]
    fresh = page([line(2, BODY[2], 100), line(3, BODY[3], 150)])
    rep = tr.apply([(1, worked), (2, fresh)], " ".join(TRUTH))
    assert worked["revision"] == 1 and "imported" not in worked
    assert worked["lines"][0]["text"] == BODY[0] and worked["lines"][0]["status"] == "pending"
    assert [l["text"] for l in fresh["lines"]] == TRUTH[2:]
    assert rep["pages_protected"] == [1]


def test_a_page_only_touched_by_an_import_can_be_imported_again():
    p = page([line(i, t, 100 + 50 * i) for i, t in enumerate(BODY)])
    tr.apply([(1, p)], " ".join(TRUTH))
    assert tr.writable(p)
    p["revision"] += 1  # a save in the editor
    assert not tr.writable(p)


def test_text_running_past_the_scans_is_not_put_on_the_last_line():
    p = page([line(i, t, 100 + 50 * i) for i, t in enumerate(BODY[:2])])
    extra = " ".join(["ועוד טקסט מעמודים שלא נסרקו עדיין"] * 20)
    rep = tr.apply([(1, p)], " ".join(TRUTH[:2]) + " " + extra)
    assert p["lines"][0]["status"] == "approved"
    assert len(p["lines"][1]["text"]) < 100
    assert rep["totals"]["unmatched"] + rep["totals"]["approved"] + rep["totals"]["suggested"] == 2


def test_read_docx_and_text_files():
    from docx import Document

    d = Document()
    d.add_paragraph("שורה ראשונה של התעתוק")
    d.add_paragraph("והמשך")
    buf = io.BytesIO()
    d.save(buf)
    assert tr.read_file(buf.getvalue(), "x.docx") == "שורה ראשונה של התעתוק\nוהמשך"
    assert tr.read_file("טקסט".encode("cp1255"), "x.txt") == "טקסט"
    with pytest.raises(ValueError):
        tr.read_file(b"\xd0\xcf\x11\xe0", "old.doc")
    with pytest.raises(ValueError):
        tr.apply([(1, page([line(0, "abc", 100)]))], "no hebrew here at all")


def test_page_text_leaves_out_folio_and_catchword_and_regions_round_trip_alto():
    p = furnished_page()
    for l, r in zip(p["lines"], ["heading", "folio", "main", "main", "main", "main", "catchword"]):
        l["region"] = r
    text = pj.page_text(p)
    assert "רמא" not in text and "בשמים" not in text and "שחרית" in text
    back = pj.from_alto(pj.to_alto(dict(p, schema_version=1)))
    assert {l["id"]: l["region"] for l in back["lines"]} == {l["id"]: l["region"] for l in p["lines"]}


def test_realign_page_after_the_lines_were_put_in_order():
    # The engine numbered the lines wrongly (2 before 1), so the import put each text on the
    # wrong line. The person puts the lines in order; the transcription is split again.
    other = page([line(0, BODY[0], 100, status="approved")])
    other["lines"][0]["text"] = TRUTH[0]
    p = page([line(1, BODY[2], 100), line(2, BODY[1], 150), line(3, BODY[3], 200)])
    tr.apply([(1, other), (2, p)], " ".join(TRUTH))
    # Each line now finds its own text even in the wrong order (lines placed by their text, 06.12.2026).
    assert p["lines"][0]["text"] == TRUTH[2]
    p["lines"][0]["order"], p["lines"][1]["order"] = 1, 0   # the person's new order
    rev = p["revision"]
    info = tr.realign_page([(1, other), (2, p)], " ".join(TRUTH), target=2)
    by_id = {l["id"]: l for l in p["lines"]}
    assert by_id["l_000000000002"]["text"] == TRUTH[1]
    assert by_id["l_000000000001"]["text"] == TRUTH[2]
    assert by_id["l_000000000003"]["text"] == TRUTH[3]
    assert info["changed"] >= 2 and info["lines"] == 3
    assert all(by_id[i]["engine_text"] for i in by_id)            # the engine's reading is kept
    assert other["lines"][0]["text"] == TRUTH[0] and p["revision"] == rev   # the caller writes


def test_clean_leaves_out_page_numbers_numbering_marks_and_chosen_paragraphs():
    text = "רשימה יח\nכת\"י כב · Or. 9977\n1\nא. אחר קריאת התורה, יכין כל אדם (את) עצמו.\nטז. לקיים מצות עשה [=הערה] של תקיעת שופר"
    main, notes, rep = tr.clean(text)
    assert rep["page_numbers"] == 1 and rep["numbering"] == 2 and rep["marks_removed"] >= 4
    assert [p["i"] for p in rep["paragraphs"] if p["suggest_skip"]] == [0, 1]   # short title, Latin letters
    assert notes == ["=הערה"]
    main, _, rep = tr.clean(text, skip={0, 1})
    assert main == "אחר קריאת התורה יכין כל אדם את עצמו לקיים מצות עשה של תקיעת שופר"
    assert rep["skipped"] == [0, 1]
    # Geresh and gershayim are written in the manuscripts: they stay.
    assert tr.clean('ר"ה ור\' יוסף, אמר.')[0] == 'ר"ה ור\' יוסף אמר'


def test_training_text_has_no_transcriber_punctuation():
    p = page([line(0, BODY[0], 100, status="approved")])
    p["lines"][0]["text"] = 'אחר קריאת, התורה. (יכין) ר"ה'
    t = pj.training_page(p)
    assert t["lines"][0]["text"] == 'אחר קריאת התורה יכין ר"ה'
    assert p["lines"][0]["text"] == 'אחר קריאת, התורה. (יכין) ר"ה'   # the page itself keeps it
    p["lines"][0]["text"] = ", ."
    assert pj.training_page(p)["lines"] == []


def _words(seed, n):
    import random
    rnd = random.Random(seed)
    letters = "אבגדהוזחטיכלמנסעפצקרשת"
    return [rnd.choice("וה") + "".join(rnd.choice(letters) for _ in range(rnd.randint(2, 5))) for _ in range(n)]


def _noisy(text, seed, rate=0.08):
    import random
    rnd = random.Random(seed)
    return "".join(rnd.choice("אבגדהוזחטי") if c != " " and rnd.random() < rate else c for c in text)


def _chunks(n_pages=4, lines_per_page=6, words_per_line=7):
    """Running text, cut into pages of lines: [[line text, ...] per page]."""
    pages = []
    for p in range(n_pages):
        pages.append([" ".join(_words(100 * p + i, words_per_line)) for i in range(lines_per_page)])
    return pages


def test_pages_out_of_order_are_placed_by_their_text():
    chunks = _chunks()
    truth = " ".join(" ".join(ls) for ls in chunks)
    # Scanned out of order: page 1 holds the third part of the text, page 2 the first, ...
    scanned = [2, 0, 3, 1]
    pages = [(n + 1, page([line(i, _noisy(t, 7 * n + i), 100 + 50 * i) for i, t in enumerate(chunks[c])]))
             for n, c in enumerate(scanned)]
    rep = tr.apply(pages, truth)
    assert rep["page_order"] == [2, 4, 1, 3] and rep["reordered"] and rep["pages_not_found"] == []
    for (n, p), c in zip(pages, scanned):
        assert [l["text"] for l in p["lines"]] == chunks[c]
    assert rep["totals"]["approved"] >= 20


def test_pages_in_order_stay_in_order():
    chunks = _chunks()
    truth = " ".join(" ".join(ls) for ls in chunks)
    pages = [(n + 1, page([line(i, _noisy(t, 3 * n + i), 100 + 50 * i) for i, t in enumerate(ls)]))
             for n, ls in enumerate(chunks)]
    rep = tr.apply(pages, truth)
    assert rep["page_order"] == [1, 2, 3, 4] and not rep["reordered"]


def test_a_page_not_in_the_transcription_is_not_found():
    chunks = _chunks(n_pages=3)
    truth = " ".join(" ".join(ls) for ls in chunks[:2])
    texts = [" ".join(ls) for ls in chunks]
    found = tr.locate_pages(texts, tr.normalize(truth))
    assert [f["found"] for f in found] == [True, True, False]


def test_pasted_page_transcription_goes_on_its_lines():
    chunks = _chunks(n_pages=1)
    p = page([line(i, _noisy(t, i), 100 + 50 * i) for i, t in enumerate(chunks[0])])
    pasted = "א. " + "\n".join(chunks[0][:3]) + ", " + " ".join(chunks[0][3:]) + "."
    info = tr.apply_page(p, pasted)
    assert [l["text"] for l in p["lines"]] == chunks[0]
    assert info["approved"] + info["suggested"] == 6 and info["numbering"] == 1 and info["marks_removed"] == 2


def test_a_short_page_goes_into_the_part_of_the_text_no_other_page_took():
    chunks = _chunks(n_pages=3)
    short = ["שלמה גדלה תקמב"]  # too short to look for in the whole text
    parts = [chunks[0], short, chunks[1], chunks[2]]
    truth = " ".join(" ".join(ls) for ls in parts)
    scanned = [3, 1, 0, 2]  # page 2 is the short one, and the order is scrambled
    pages = [(n + 1, page([line(i, t, 100 + 50 * i) for i, t in enumerate(parts[c])])) for n, c in enumerate(scanned)]
    order, where = tr.text_order(pages, tr.normalize(truth))
    assert order == [3, 2, 4, 1]
    assert where[1]["placed"] == "gap"


def test_paragraphs_are_listed_without_their_numbering():
    _, _, rep = tr.clean("א. דרוש שדרשתי לפקידת חדש\nטז) ועוד דרוש לשבת")
    assert [p["start"] for p in rep["paragraphs"]] == ["דרוש שדרשתי לפקידת חדש", "ועוד דרוש לשבת"]
    assert all(p["numbered"] for p in rep["paragraphs"]) and rep["numbering"] == 2


def _mid(start, end_cut=0, rate=0.25):
    chunks = _chunks(n_pages=3, lines_per_page=8)
    flat = [(n, i, t) for n, ls in enumerate(chunks) for i, t in enumerate(ls)]
    covered = flat[start:len(flat) - end_cut]
    pages = [(n + 1, page([line(i, _noisy(t, 7 * n + i, rate), 100 + 50 * i) for i, t in enumerate(ls)]))
             for n, ls in enumerate(chunks)]
    return pages, " ".join(t for *_, t in covered), {(n, i) for n, i, _ in covered}, chunks


def test_a_transcription_that_starts_in_the_middle_of_a_page_leaves_the_lines_before_it_alone():
    pages, truth, covered, chunks = _mid(start=4, end_cut=3)
    rep = tr.apply(pages, truth)
    assert rep["span"]["start"] == {"page": 1, "line": 5} and rep["span"]["end"] == {"page": 3, "line": 5}
    assert rep["span"]["outside_lines"] == 7
    for (n, p), ls in zip(pages, chunks):
        for i, (l, t) in enumerate(zip(p["lines"], ls)):
            if (n - 1, i) in covered:
                assert l["text"] == t
            else:
                assert l["text"] == l["engine_text"] and l["status"] == "pending"
    assert rep["pages"][0]["outside"] == 4 and rep["pages"][2]["outside"] == 3


def test_the_marked_start_wins_over_the_one_found():
    pages, truth, _, chunks = _mid(start=0)
    first_page = pages[0][1]
    mark = {"start": {"page": 1, "line": first_page["lines"][2]["id"]}}
    rep = tr.apply(pages, truth, marks=mark)
    assert rep["span"]["start"] == {"page": 1, "line": 3}
    assert first_page["lines"][0]["text"] == first_page["lines"][0]["engine_text"]


def test_pasted_page_text_that_starts_in_the_middle_of_the_page():
    chunks = _chunks(n_pages=1, lines_per_page=8)
    p = page([line(i, _noisy(t, i, 0.2), 100 + 50 * i) for i, t in enumerate(chunks[0])])
    info = tr.apply_page(p, " ".join(chunks[0][3:]))
    assert info["outside"] == 3
    assert [l["text"] for l in p["lines"][3:]] == chunks[0][3:]
    assert all(l["text"] == l["engine_text"] for l in p["lines"][:3])
    # (the span says how each end was set)


def test_span_says_how_each_end_was_set():
    pages, truth, _, _ = _mid(start=4)
    rep = tr.apply(pages, truth)
    assert rep["span"]["start_how"] == "found" and rep["span"]["end_how"] == "all"


def test_pages_whose_text_is_not_in_the_file_take_no_part():
    """A file with a few pages of a longer manuscript: from line 5 of page 1 to line 3 of
    page 4, and nothing of pages 5 to 10 (as in a real manuscript, 06.12.2026)."""
    chunks = _chunks(n_pages=10, lines_per_page=7)
    flat = [(n, i, t) for n, ls in enumerate(chunks) for i, t in enumerate(ls)]
    covered = [x for x in flat if (x[0], x[1]) >= (0, 4) and (x[0], x[1]) <= (3, 2)]
    truth = " ".join(t for *_, t in covered)
    pages = [(n + 1, page([line(i, _noisy(t, 7 * n + i, 0.15), 100 + 50 * i) for i, t in enumerate(ls)]))
             for n, ls in enumerate(chunks)]
    rep = tr.apply(pages, truth)
    assert rep["pages_absent"] == [5, 6, 7, 8, 9, 10]
    assert rep["span"]["start"] == {"page": 1, "line": 5} and rep["span"]["end"] == {"page": 4, "line": 3}
    keep = {(n, i) for n, i, _ in covered}
    for (n, p), ls in zip(pages, chunks):
        for i, (l, t) in enumerate(zip(p["lines"], ls)):
            if (n - 1, i) in keep:
                assert l["text"] == t
            else:
                assert l["text"] == l["engine_text"] and l["status"] == "pending"


def test_a_page_missing_from_the_middle_of_the_file_is_left_alone():
    chunks = _chunks(n_pages=6, lines_per_page=7)
    truth = " ".join(" ".join(chunks[c]) for c in (0, 1, 2, 4, 5))   # page 4 is not in the file
    pages = [(n + 1, page([line(i, _noisy(t, 7 * n + i, 0.15), 100 + 50 * i) for i, t in enumerate(ls)]))
             for n, ls in enumerate(chunks)]
    rep = tr.apply(pages, truth)
    assert 4 in rep["pages_absent"]
    for (n, p), ls in zip(pages, chunks):
        for l, t in zip(p["lines"], ls):
            assert (l["text"] == l["engine_text"]) if n == 4 else (l["text"] == t)


def test_a_page_in_the_middle_of_the_file_whose_text_starts_further_down():
    """As in a real manuscript (06.12.2026): the file has page 4 first, then page 1 from its
    fifth line, then pages 2 and 3, and between page 4 and page 1 text of a page not scanned."""
    chunks = _chunks(n_pages=4, lines_per_page=8)
    other = " ".join(" ".join(_words(500 + i, 7)) for i in range(4))
    truth = " ".join([" ".join(chunks[3]), other, " ".join(chunks[0][4:]), " ".join(chunks[1]), " ".join(chunks[2])])
    pages = [(n + 1, page([line(i, _noisy(t, 7 * n + i, 0.15), 100 + 50 * i) for i, t in enumerate(ls)]))
             for n, ls in enumerate(chunks)]
    rep = tr.apply(pages, truth)
    assert rep["page_order"] == [4, 1, 2, 3]
    p1 = pages[0][1]["lines"]
    assert all(l["text"] == l["engine_text"] and l["status"] == "pending" for l in p1[:4])
    assert [l["text"] for l in p1[4:]] == chunks[0][4:]
    for (n, p), ls in zip(pages[1:], chunks[1:]):
        assert [l["text"] for l in p["lines"]] == ls


def test_a_page_whose_bottom_comes_first_in_the_file():
    """As in a real file (06.12.2026): the bottom of page 4 comes before page 1, its top after
    page 3, with text of no scanned page around them."""
    chunks = _chunks(n_pages=4, lines_per_page=10)
    other = lambda s: " ".join(" ".join(_words(s + i, 7)) for i in range(3))
    truth = " ".join([other(600), " ".join(chunks[3][6:]), " ".join(chunks[0]), " ".join(chunks[1]),
                      " ".join(chunks[2]), " ".join(chunks[3][:6]), other(700)])
    pages = [(n + 1, page([line(i, _noisy(t, 7 * n + i, 0.12), 100 + 50 * i) for i, t in enumerate(ls)]))
             for n, ls in enumerate(chunks)]
    tr.apply(pages, truth)
    for (n, p), ls in zip(pages, chunks):
        assert [l["text"] for l in p["lines"]] == ls, n


def test_much_text_of_pages_not_scanned_between_the_pages():
    """As in a real file (06.12.2026, "Iggerot 2"): the pages in order, with long stretches of
    text of letters that were not scanned between them, and a last page read badly."""
    chunks = _chunks(n_pages=6, lines_per_page=8)
    other = lambda s, k: " ".join(" ".join(_words(s + i, 7)) for i in range(k))
    parts = [" ".join(chunks[0]), " ".join(chunks[1]), other(800, 30), " ".join(chunks[2]), " ".join(chunks[3]),
             other(900, 6), " ".join(chunks[4]), " ".join(chunks[5])]
    pages = [(n + 1, page([line(i, _noisy(t, 7 * n + i, 0.4 if n == 5 else 0.12), 100 + 50 * i) for i, t in enumerate(ls)]))
             for n, ls in enumerate(chunks)]
    rep = tr.apply(pages, " ".join(parts))
    assert rep["page_order"] == [1, 2, 3, 4, 5, 6]
    for (n, p), ls in zip(pages[:5], chunks[:5]):
        right = sum(l["text"] == t for l, t in zip(p["lines"], ls))
        assert right >= 7, n                     # a line next to the foreign text may be off …
        assert all(l["text"] == t for l, t in zip(p["lines"], ls) if l["status"] == "approved")   # … but is not approved


def test_paragraphs_on_no_scan_are_suggested_for_leaving_out():
    chunks = _chunks(n_pages=3, lines_per_page=8)
    intro = " ".join(" ".join(_words(700 + i, 7)) for i in range(4))   # the transcriber's introduction
    text = "\n".join([intro, " ".join(chunks[0]), " ".join(chunks[1]), " ".join(chunks[2])])
    pages = [(n + 1, page([line(i, _noisy(t, 7 * n + i, 0.2), 100 + 50 * i) for i, t in enumerate(ls)]))
             for n, ls in enumerate(chunks)]
    rep = tr.apply(pages, text)
    paras = rep["transcription"]["paragraphs"]
    assert [p["suggest_skip"] for p in paras] == [True, False, False, False]
    assert paras[0]["on_pages"] < 53 <= min(p["on_pages"] for p in paras[1:])


def test_two_columns_read_across_get_each_its_own_text():
    """A poem beside its commentary: the engine reads one line of each in turn, the file has
    the poem's stanza, then the commentary on it (Birdugo, 09.12.2026)."""
    poem = [" ".join(_words(500 + i, 6)) for i in range(8)]
    comm = [" ".join(_words(600 + i, 6)) for i in range(8)]
    truth = "\n".join([" ".join(poem[:4]), " ".join(comm[:4]), " ".join(poem[4:]), " ".join(comm[4:])])
    ls = []
    for i in range(8):
        ls.append(line(2 * i, _noisy(poem[i], i), 100 + 60 * i, 600, 950))
        ls.append(line(2 * i + 1, _noisy(comm[i], 50 + i), 100 + 60 * i, 100, 500))
    pages = [(1, page(ls))]
    tr.apply(pages, truth)
    got = {l["id"]: l["text"] for l in pages[0][1]["lines"]}
    for i in range(8):
        assert got[ls[2 * i]["id"]] == poem[i]
        assert got[ls[2 * i + 1]["id"]] == comm[i]


def test_a_line_whose_chunk_is_another_lines_text_keeps_its_reading():
    from maatik_engine.align import LineMatch

    l = line(0, "אחר קריאת התורה יכין כל אדם", 100)
    info = {"lines": 0, "approved": 0, "suggested": 0, "unmatched": 0, "changed": 0}
    tr._assign(l, LineMatch(0, "לקיים מצות עשה של תקיעת שופר", 0.2, False, False, False), info)
    assert l["text"] == l["engine_text"] and l["status"] == "pending" and l["unplaced"]
    assert info["unplaced"] == 1
    tr._assign(l, LineMatch(0, "אחר קריאת התורה יכין כל אדם", 0.0, True, True, True), info)
    assert l["status"] == "approved" and "unplaced" not in l


def test_a_line_whose_text_goes_on_after_a_paragraph_of_the_other_column():
    """Commentary line: its text ends one paragraph and goes on after a stanza of the poem that
    the file puts between (Birdugo p. 2): the stanza is skipped."""
    main = ("ובשביל זה לא חש לאותם רשעים ואבדם מהר מעל האדמה "
            "הגדלת פריו וברכת זרעו והפריתם בטובך והרביתם שקט ויפרקו עול "
            "ובאהבת ניחוחו היינו דכתיב וירח ה את ריח הניחוח")
    seen = "ובשביל זה לא חע לאתי רטעי ואברם עהר מעל האדמה . דבארבת ניחוחו דינו"
    assert tr._local_extract(seen, main) == "ובשביל זה לא חש לאותם רשעים ואבדם מהר מעל האדמה ובאהבת ניחוחו היינו"


def test_a_passage_quoted_twice_is_found_where_the_page_is():
    """The same passage twice in the book (Birdugo, 13.12.2026: the high priest's confession on
    p. 17 and on p. 25): a line is looked for near the line before it first."""
    quote = " ".join(_words(900, 7))
    before = [" ".join(_words(1000 + i, 7)) for i in range(150)]   # more than a page between
    lines_here = [" ".join(_words(2000 + i, 7)) for i in range(3)]
    main = " ".join(before[:5] + [quote] + before[5:] + lines_here + [quote])
    pos = tr._line_positions(lines_here + [quote], main)
    assert pos[3] == main.rindex(quote) and pos[3] > pos[2]


def _left_out_book():
    chunks = _chunks(n_pages=3, lines_per_page=8)
    text = "\n".join([" ".join(chunks[0]), " ".join(chunks[1][:4]), " ".join(chunks[1][4:]), " ".join(chunks[2])])
    pages = [(n + 1, page([line(i, _noisy(t, 7 * n + i, 0.12), 100 + 50 * i) for i, t in enumerate(ls)]))
             for n, ls in enumerate(chunks)]
    return chunks, text, pages


def test_a_paragraph_left_out_that_is_on_a_page_is_found_with_its_page():
    chunks, text, pages = _left_out_book()
    tr.apply(pages, text, skip={1})                   # the person left out the top of page 2
    check = tr.file_check(pages, text, {1})
    assert [(p["paragraph"], p["pages"]) for p in check["left_out"]] == [(1, [2])]
    assert check["skipped"] == [1]


def test_fix_pages_puts_the_left_out_text_back_and_keeps_approved_and_corrected_lines():
    chunks, text, pages = _left_out_book()
    tr.apply(pages, text, skip={1})
    p2 = dict(pages)[2]
    ls = sorted(p2["lines"], key=lambda l: l["order"])
    assert [l["text"] for l in ls[:4]] != chunks[1][:4]   # the top of page 2 got no text of its own
    ls[6]["text"], ls[6]["status"] = "תיקון ביד", "approved"          # approved by the person
    ls[7]["text"] = chunks[1][7]                                       # corrected by hand, waiting
    rep = tr.fix_pages(pages, text, [2], skip=set())
    assert [l["text"] for l in ls[:4]] == chunks[1][:4]
    assert ls[6]["text"] == "תיקון ביד" and ls[6]["status"] == "approved"
    assert ls[7]["text"] == chunks[1][7]
    assert rep[0]["page"] == 2 and rep[0]["changed"] >= 4 and rep[0]["kept_approved"] == 1
