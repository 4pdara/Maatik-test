"""Page JSON <-> ALTO: round trip without loss, and ketos can read what we write.

Uses a small synthetic Kraken-style ALTO; no manuscript content.
"""

import importlib.util
import json

import pytest

from maatik_engine import pagejson as pj

KRAKEN_ALTO = """<?xml version="1.0" encoding="UTF-8"?>
<alto xmlns="http://www.loc.gov/standards/alto/ns-v4#">
  <Description><MeasurementUnit>pixel</MeasurementUnit></Description>
  <Tags>
    <OtherTag ID="TYPE_1" TYPE="type" LABEL="default"/>
    <OtherTag ID="TYPE_2" TYPE="type" LABEL="text"/>
  </Tags>
  <Layout><Page WIDTH="800" HEIGHT="600" ID="page_0"><PrintSpace HPOS="0" VPOS="0" WIDTH="800" HEIGHT="600">
    <TextBlock ID="b1" TAGREFS="TYPE_2" HPOS="10" VPOS="10" WIDTH="780" HEIGHT="200">
      <TextLine ID="k1" BASELINE="100 62 700 60" TAGREFS="TYPE_1" BASEDIRECTION="rtl" HPOS="100" VPOS="20" WIDTH="600" HEIGHT="50">
        <Shape><Polygon POINTS="700 20 700 70 100 70 100 20"/></Shape>
        <String ID="s1" CONTENT="שלום" HPOS="600" VPOS="22" WIDTH="100" HEIGHT="45" WC="0.93"/>
        <String ID="s2" CONTENT="עליכם" HPOS="450" VPOS="22" WIDTH="120" HEIGHT="45" WC="0.41"/>
      </TextLine>
      <TextLine ID="k2" BASELINE="100 141 700 140" TAGREFS="TYPE_1" BASEDIRECTION="rtl" HPOS="100" VPOS="100" WIDTH="600" HEIGHT="50">
        <Shape><Polygon POINTS="700 100 700 150 100 150 100 100"/></Shape>
        <String ID="s3" CONTENT="ב&quot;ה" HPOS="650" VPOS="102" WIDTH="50" HEIGHT="45" WC="0.77"/>
      </TextLine>
    </TextBlock>
  </PrintSpace></Page></Layout>
</alto>"""


@pytest.fixture
def page():
    p = pj.from_kraken_alto(KRAKEN_ALTO, "0001.jpg", "base:ppocrv6-small")
    # Make it look like a page someone has worked on.
    p["revision"] = 7
    l0, l1 = p["lines"]
    l0["text"] = "שלום עליכם"
    l0["status"] = "approved"
    l0["words"][1]["alternatives"] = ["עליכן", "עליהם"]
    l1["text"] = 'ב"ה'
    l1["region"] = "margin"
    l1["words"][0]["doubtful"] = True
    l1["llm"] = {"word": 0, "suggested": 'ב"ה', "original": 'ב"ה', "reverted": False}
    p["lines"].append({
        "id": pj.new_line_id(), "order": 2, "region": "interlinear",
        "baseline": [[300, 91], [500, 90]], "boundary": [[500, 80], [500, 95], [300, 95], [300, 80]],
        "text": "תוספת", "words": [{"text": "תוספת", "confidence": None, "box": None,
                                     "alternatives": [], "doubtful": False}],
        "engine_text": "", "llm": None, "source": "manual", "status": "approved",
        "model_version": None,
    })
    return p


def test_from_kraken_reads_lines_words_and_geometry():
    p = pj.from_kraken_alto(KRAKEN_ALTO, "0001.jpg", "base:ppocrv6-small")
    assert p["schema_version"] == 1
    assert p["image"] == {"file": "0001.jpg", "width": 800, "height": 600}
    assert [l["text"] for l in p["lines"]] == ["שלום עליכם", 'ב"ה']
    l0 = p["lines"][0]
    assert l0["engine_text"] == l0["text"]
    assert l0["baseline"] == [[100, 62], [700, 60]]
    assert l0["boundary"][0] == [700, 20]
    assert [w["confidence"] for w in l0["words"]] == [0.93, 0.41]
    assert l0["words"][1]["box"] == [450, 22, 120, 45]
    assert all(l["status"] == "pending" and l["source"] == "engine" for l in p["lines"])
    assert len({l["id"] for l in p["lines"]}) == 2


def test_round_trip_is_lossless(page):
    back = pj.from_alto(pj.to_alto(page))
    assert json.dumps(back, sort_keys=True, ensure_ascii=False) == json.dumps(page, sort_keys=True, ensure_ascii=False)


def test_round_trip_twice_is_stable(page):
    once = pj.to_alto(page)
    assert pj.to_alto(pj.from_alto(once)) == once


def test_training_page_keeps_only_approved(page):
    t = pj.training_page(page)
    assert [l["text"] for l in t["lines"]] == ["שלום עליכם", "תוספת"]
    assert len(page["lines"]) == 3  # original untouched


@pytest.mark.skipif(importlib.util.find_spec("kraken") is None, reason="kraken not installed")
def test_kraken_parses_our_alto(page, tmp_path):
    from kraken.lib.xml import XMLPage

    f = tmp_path / "0001.xml"
    f.write_text(pj.to_alto(pj.training_page(page)), encoding="utf-8")
    parsed = XMLPage(f, filetype="alto")
    lines = list(parsed.lines.values()) if isinstance(parsed.lines, dict) else list(parsed.lines)
    texts = sorted(l.text for l in lines)
    assert texts == sorted(["שלום עליכם", "תוספת"])
    first = next(l for l in lines if l.text == "שלום עליכם")
    assert [list(p) for p in first.baseline] == [[100, 62], [700, 60]]


def test_rect_geometry_keeps_baseline_shape_left_to_right():
    from maatik_engine.pagejson import rect_geometry

    line = {"baseline": [[900, 180], [500, 190], [200, 186]],
            "boundary": [[200, 120], [900, 120], [900, 200], [200, 200]]}
    g = rect_geometry(line, 1000, 110, 150, 205, 1200, 800)  # widened on both sides, corners in any order
    assert g["boundary"] == [[150, 110], [1000, 110], [1000, 205], [150, 205]]
    # Left to right, as Kraken reads along it (a right-to-left baseline is read mirrored).
    assert g["baseline"][0][0] == 150 and g["baseline"][-1][0] == 1000
    assert [500, 190] in g["baseline"]  # the inner point is kept
    assert all(110 <= y <= 205 for _, y in g["baseline"])


def test_rect_geometry_clamps_and_refuses_tiny_boxes():
    import pytest

    from maatik_engine.pagejson import rect_geometry

    g = rect_geometry({"baseline": [[10, 50], [90, 50]]}, -20, 0, 2000, 60, 1000, 800)
    assert g["boundary"][1][0] == 1000 and g["boundary"][0][0] == 0
    with pytest.raises(ValueError):
        rect_geometry({"baseline": []}, 10, 10, 12, 50, 1000, 800)


def test_apply_reread_keeps_text_a_person_gave():
    from maatik_engine.pagejson import apply_reread

    words = [{"text": "דרוש"}, {"text": "לחג"}, {"text": "הסוכות"}]
    raw = {"text": "לחג הסוכות", "engine_text": "לחג הסוכות", "status": "pending", "words": []}
    assert apply_reread(raw, words, "v1")["text"] == "דרוש לחג הסוכות"
    typed = dict(raw, text="לחג הסכות")
    assert apply_reread(typed, words, "v1")["text"] == "לחג הסכות"
    approved = dict(raw, status="approved")
    r = apply_reread(approved, words, "v1")
    assert r["text"] == "לחג הסוכות" and r["engine_text"] == "דרוש לחג הסוכות" and r["model_version"] == "v1"


def test_signature_is_delivered_as_a_signature_but_never_trained_on(page):
    page["lines"][2]["region"] = "signature"
    assert [l["text"] for l in pj.training_page(page)["lines"]] == ["שלום עליכם"]
    assert pj.page_text(page).splitlines()[-1] == "[חתימה: תוספת]"
    assert pj.check_line(page["lines"][2], 1200, 800) is None
    alto = pj.to_alto(page)
    assert pj.from_alto(alto)["lines"][2]["region"] == "signature"


def test_quad_geometry_free_corners_and_baseline_left_to_right():
    from maatik_engine.pagejson import quad_geometry

    # A slanted frame: the left side is lower than the right.
    g = quad_geometry({}, [[900, 100], [200, 160], [210, 260], [905, 200]], 1000, 800)
    assert g["boundary"] == [[900, 100], [200, 160], [210, 260], [905, 200]]
    (lx, ly), (rx, ry) = g["baseline"]
    assert lx < rx and ly > ry          # left to right (as Kraken reads), and it follows the slant
    assert 100 < ry < 200 and 160 < ly < 260
    clamped = quad_geometry({}, [[1100, -5], [0, 0], [0, 50], [1100, 50]], 1000, 800)
    assert clamped["boundary"][0] == [1000, 0]
    with pytest.raises(ValueError):
        quad_geometry({}, [[10, 10], [5, 10], [5, 12], [10, 12]], 1000, 800)


def test_polygon_geometry_keeps_the_baseline_and_stretches_it_to_the_drawn_outline():
    line = {"baseline": [[900, 140], [100, 140]], "boundary": [[100, 100], [900, 100], [900, 150], [100, 150]]}
    # The line's outline with a word at its start (the right) added: taller there, and wider.
    drawn = [[100, 100], [900, 100], [900, 80], [1000, 80], [1000, 230], [900, 230], [900, 150], [100, 150]]
    geo = pj.polygon_geometry(line, drawn, 1200, 1600)
    assert geo["boundary"] == drawn
    assert geo["baseline"] == [[100, 140], [900, 140], [1000, 140]]
    # Clamped to the page; a sliver is refused.
    assert pj.polygon_geometry(line, [[-5, 100], [1300, 100], [1300, 150], [-5, 150]], 1200, 1600)["boundary"][1] == [1200, 100]
    import pytest
    with pytest.raises(ValueError):
        pj.polygon_geometry(line, [[0, 0], [100, 0], [100, 0]], 1200, 1600)


def test_points_outside_the_image_are_moved_inside():
    assert pj.clamp_points([[211, 998], [-3, 10], [4100, 500]], 4000, 980) == [[211, 980], [0, 10], [4000, 500]]
    line = {"id": "l_0123456789ab", "region": "main", "status": "pending", "source": "engine", "text": "",
            "baseline": [[10, 970], [300, 970]], "boundary": pj.clamp_points([[10, 950], [300, 950], [300, 998], [10, 998]], 4000, 980)}
    assert pj.check_line(line, 4000, 980) is None


def test_baseline_geometry_takes_the_cut_outline_inside_the_image():
    line = {"baseline": [[900, 140], [100, 140]], "boundary": []}
    geo = pj.baseline_geometry(line, [[1010.4, 141], [100, 140]], [[100, 100], [1010, 100], [1010, 990], [100, 150]], 1000, 980)
    assert geo["baseline"] == [[100, 140], [1000, 141]]
    assert geo["boundary"][1] == [1000, 100] and geo["boundary"][2] == [1000, 980]
    import pytest
    with pytest.raises(ValueError):
        pj.baseline_geometry(line, [[100, 140], [100, 140]], [[0, 0], [10, 0], [10, 10]], 1000, 980)
    with pytest.raises(ValueError):
        pj.baseline_geometry(line, [[900, 140], [100, 140]], None, 1000, 980)


def test_every_baseline_goes_to_alto_left_to_right(page):
    # A line saved right to left (before 09.12.2026, by the four-corner frame) is still read
    # the right way round: to_alto writes it from its left end.
    page["lines"][0]["baseline"] = [[700, 60], [100, 62]]
    alto = pj.to_alto(page)
    assert pj.from_alto(alto)["lines"][0]["baseline"] == [[100, 62], [700, 60]]


def test_reading_baseline():
    assert pj.reading_baseline([[900, 10], [500, 12], [100, 11]]) == [[100, 11], [500, 12], [900, 10]]
    assert pj.reading_baseline([[100, 11], [900, 10]]) == [[100, 11], [900, 10]]
