"""Signatures the line finder finds whole (a "signature" region) become one signature line, and
the training data and measurement for teaching it (segtrain)."""

import xml.etree.ElementTree as ET

from maatik_engine import pagejson as pj
from maatik_engine.segtrain import better_than, lines_to_learn, seg_alto, signature_scores, signature_truth

ALTO = """<?xml version="1.0" encoding="UTF-8"?>
<alto xmlns="http://www.loc.gov/standards/alto/ns-v4#">
  <Tags>
    <OtherTag ID="TYPE_1" TYPE="type" LABEL="default"/>
    <OtherTag ID="TYPE_2" TYPE="type" LABEL="signature"/>
    <OtherTag ID="TYPE_3" TYPE="type" LABEL="text"/>
  </Tags>
  <Layout><Page WIDTH="2000" HEIGHT="3000" ID="page_0"><PrintSpace HPOS="0" VPOS="0" WIDTH="2000" HEIGHT="3000">
    <TextBlock ID="r1" HPOS="1200" VPOS="1000" WIDTH="400" HEIGHT="300" TAGREFS="TYPE_2">
      <Shape><Polygon POINTS="1200 1000 1600 1000 1600 1300 1200 1300"/></Shape>
      <TextLine ID="k2" BASELINE="1250 1100 1550 1100" TAGREFS="TYPE_1" HPOS="1250" VPOS="1050" WIDTH="300" HEIGHT="60">
        <Shape><Polygon POINTS="1250 1050 1550 1050 1550 1110 1250 1110"/></Shape>
        <String ID="s2" CONTENT="יוסף" HPOS="1300" VPOS="1050" WIDTH="200" HEIGHT="60" WC="0.5"/>
      </TextLine>
      <TextLine ID="k3" BASELINE="1300 1250 1450 1250" TAGREFS="TYPE_1" HPOS="1300" VPOS="1200" WIDTH="150" HEIGHT="60">
        <Shape><Polygon POINTS="1300 1200 1450 1200 1450 1260 1300 1260"/></Shape>
        <String ID="s3" CONTENT="ס&quot;ט" HPOS="1300" VPOS="1200" WIDTH="150" HEIGHT="60" WC="0.5"/>
      </TextLine>
    </TextBlock>
    <TextBlock ID="r2" HPOS="200" VPOS="2000" WIDTH="300" HEIGHT="200" TAGREFS="TYPE_2">
      <Shape><Polygon POINTS="200 2000 500 2000 500 2200 200 2200"/></Shape>
    </TextBlock>
    <TextBlock ID="t1" TAGREFS="TYPE_3" HPOS="100" VPOS="100" WIDTH="1800" HEIGHT="200">
      <Shape><Polygon POINTS="100 100 1900 100 1900 300 100 300"/></Shape>
      <TextLine ID="k1" BASELINE="100 200 1900 200" TAGREFS="TYPE_1" HPOS="100" VPOS="140" WIDTH="1800" HEIGHT="60">
        <Shape><Polygon POINTS="100 140 1900 140 1900 210 100 210"/></Shape>
        <String ID="s1" CONTENT="שורה של טקסט רגיל לגמרי בלי שום חתימה" HPOS="100" VPOS="140" WIDTH="1800" HEIGHT="60" WC="0.95"/>
      </TextLine>
    </TextBlock>
  </PrintSpace></Page></Layout>
</alto>"""


def test_signature_regions_become_signature_lines():
    page = pj.from_kraken_alto(ALTO, "p.jpg", "seg")
    sig = [l for l in page["lines"] if l["region"] == "signature"]
    text = [l for l in page["lines"] if l["region"] == "main"]
    assert len(sig) == 2 and len(text) == 1
    a = next(l for l in sig if l["text"])
    assert a["text"] == 'יוסף ס"ט' and a["boundary"][0] == [1200, 1000]
    # The baseline runs left to right across the signature, as Kraken reads.
    assert a["baseline"][0][0] < a["baseline"][1][0] and a["baseline"][0][1] == 1240
    empty = next(l for l in sig if not l["text"])
    assert empty["boundary"][0] == [200, 2000] and empty["model_version"] == "seg"
    assert pj.check_line(a, 2000, 3000) is None and pj.check_line(empty, 2000, 3000) is None
    assert text[0]["text"].startswith("שורה")


def test_no_signature_region_changes_nothing():
    root = ET.fromstring(ALTO.replace('LABEL="signature"', 'LABEL="other"'))
    assert pj.signature_areas(root) == []
    page = pj.from_kraken_alto(ALTO.replace('LABEL="signature"', 'LABEL="other"'), "p.jpg", "seg")
    assert all(l["region"] != "signature" for l in page["lines"]) and len(page["lines"]) == 3


def test_line_mostly_outside_a_signature_stays():
    lines = [{"id": "x", "region": "main", "boundary": [[100, 100], [1000, 100], [1000, 160], [100, 160]],
              "baseline": [[100, 150], [1000, 150]], "text": "a", "engine_text": "a", "words": []}]
    out = pj.join_signatures(lines, [[[800, 50], [1100, 50], [1100, 300], [800, 300]]], 2000, 3000)
    assert [l["id"] for l in out][0] == "x" and out[1]["region"] == "signature" and out[1]["text"] == ""


def box_page():
    return {"image": {"width": 2000, "height": 3000},
            "signature_areas": [{"box": [1200, 1000, 1600, 1300]}],
            "lines": [{"id": "p1", "region": "main", "boundary": [[100, 140], [1900, 140], [1900, 210], [100, 210]],
                       "baseline": [[100, 200], [1900, 200]]},
                      {"id": "piece", "region": "main", "boundary": [[1250, 1050], [1550, 1050], [1550, 1110], [1250, 1110]],
                       "baseline": [[1250, 1100], [1550, 1100]]}]}


def test_training_data_for_marked_signature_boxes():
    page = box_page()
    ids = [l["id"] for l in lines_to_learn(page)]
    assert ids == ["p1", "sigline_0"]
    x = seg_alto(page, "/x/p.jpg")
    assert 'LABEL="signature"' in x and 'TAGREFS="REGION_signature"' in x and "piece" not in x


def test_training_data_from_a_checked_page_with_a_signature_line():
    page = {"image": {"width": 2000, "height": 3000}, "layout_checked": True,
            "lines": [{"id": "s", "region": "signature", "boundary": [[1200, 1000], [1600, 1000], [1600, 1300], [1200, 1300]],
                       "baseline": [[1200, 1250], [1600, 1250]]}]}
    assert signature_truth(page) == [(1200, 1000, 1600, 1300)]
    x = seg_alto(page, "/x/p.jpg")
    assert 'TAGREFS="REGION_signature"' in x and 'ID="s"' in x
    page["layout_checked"] = False
    assert signature_truth(page) == []


def test_signature_scores():
    page = box_page()
    found = pj.from_kraken_alto(ALTO, "p.jpg", "seg")["lines"]
    s = signature_scores(signature_truth(page), found, page["lines"])
    assert (s["found"], s["missing"], s["extra"], s["swallowed"]) == (1, 0, 1, 0)
    # A false signature over a text line takes it in.
    page["lines"].append({"id": "t", "region": "main", "boundary": [[220, 2050], [480, 2050], [480, 2120], [220, 2120]],
                          "baseline": [[220, 2110], [480, 2110]]})
    assert signature_scores(signature_truth(page), found, page["lines"])["swallowed"] == 1


def scores(right, extra, lines=1000, sig=None):
    out = {"all": {"right": right, "extra": extra, "lines": lines}}
    if sig is not None:
        out["signatures"] = sig
    return out


def sig(found, total=50, swallowed=0, extra=0):
    return {"signatures": total, "found": found, "swallowed": swallowed, "extra": extra}


def test_better_than():
    assert better_than(scores(900, 10), scores(901, 10))
    assert not better_than(scores(900, 10), scores(900, 10))
    assert not better_than(scores(900, 10), None)
    # Signatures found, lines kept within 0.5%.
    assert better_than(scores(900, 10, sig=sig(0)), scores(896, 10, sig=sig(40)))
    assert not better_than(scores(900, 10, sig=sig(0)), scores(890, 10, sig=sig(40)))
    assert not better_than(scores(900, 10, sig=sig(0)), scores(900, 10, sig=sig(20)))
    assert not better_than(scores(900, 10, sig=sig(0)), scores(900, 10, sig=sig(40, swallowed=8)))
    assert not better_than(scores(900, 10, sig=sig(0)), scores(900, 10, sig=sig(40, extra=9)))
    # More lines right but signatures lost: not better.
    assert not better_than(scores(900, 10, sig=sig(40)), scores(910, 10, sig=sig(30)))


def test_marked_boxes_come_with_the_page_only_for_the_same_scan(tmp_path):
    import hashlib
    import json

    from maatik_engine.segtrain import load_page, signature_pages

    d = tmp_path / "ms-a"
    (d / "pages").mkdir(parents=True)
    (d / "manuscript.json").write_text(json.dumps({"training_permission": "public"}))
    for n in (1, 3):
        (d / "pages" / f"{n:04d}.jpg").write_bytes(b"scan%d" % n)
        (d / "pages" / f"{n:04d}.json").write_text(json.dumps({"image": {"file": f"{n:04d}.jpg"}, "lines": []}))
    (d / "signature_areas.json").write_text(json.dumps({"pages": {
        "1": {"scan_sha1": hashlib.sha1(b"scan1").hexdigest(), "boxes": [[1, 2, 30, 40]]},
        "3": {"scan_sha1": "another scan", "boxes": [[1, 2, 30, 40]]}}}))
    assert load_page(tmp_path, "ms-a", 1)["signature_areas"] == [{"box": [1, 2, 30, 40]}]
    assert "signature_areas" not in load_page(tmp_path, "ms-a", 3)
    assert signature_pages(tmp_path, []) == ([("ms-a", 1)], [])
    (d / "manuscript.json").write_text(json.dumps({"training_permission": "none"}))
    assert signature_pages(tmp_path, []) == ([], [])


def test_narrow_signature_area_is_not_a_signature():
    # 90 px of a 2000 px page (0.045): a speck or an ink mark, not a written name. Its line stays.
    narrow = ALTO.replace('POINTS="200 2000 500 2000 500 2200 200 2200"', 'POINTS="200 2000 290 2000 290 2200 200 2200"')
    page = pj.from_kraken_alto(narrow, "p.jpg", "seg")
    sig = [l for l in page["lines"] if l["region"] == "signature"]
    assert len(sig) == 1 and sig[0]["text"] == 'יוסף ס"ט'
