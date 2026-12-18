import json

from maatik_engine import pagestore


def _ms(tmp_path, n_pages=4):
    ms = tmp_path / "ms"
    (ms / "pages").mkdir(parents=True)
    (ms / "transcription" / "pages").mkdir(parents=True)
    (ms / "reports").mkdir()
    for n in range(1, n_pages + 1):
        (ms / "pages" / f"{n:04d}.jpg").write_bytes(f"scan {n}".encode())
        (ms / "pages" / f"{n:04d}.thumb.jpg").write_bytes(f"thumb {n}".encode())
        page = {"revision": n, "image": {"file": f"{n:04d}.jpg", "width": 10, "height": 10},
                "lines": [{"id": f"l_{n:012x}", "text": f"text {n}"}]}
        if n == 2:
            page["imported"] = {"revision": 2}
        (ms / "pages" / f"{n:04d}.json").write_text(json.dumps(page))
    (ms / "transcription" / "pages" / "0003.txt").write_text("pasted 3")
    (ms / "manuscript.json").write_text(json.dumps({"split": {"test": [2], "train": [1, 3, 4]},
                                                    "page_labels": {"3": "ג"}}))
    (ms / "reports" / "transcription.json").write_text(json.dumps(
        {"pages": [{"page": n} for n in range(1, 5)], "page_order": [3, 1, 4, 2], "reordered": True}))
    return ms


def test_renumber_moves_everything_of_a_page_with_it(tmp_path):
    ms = _ms(tmp_path)
    out = pagestore.renumber_pages(ms, [3, 1, 4, 2], by="owner")
    assert out["map"] == {3: 1, 1: 2, 4: 3, 2: 4}
    load = lambda n: json.loads((ms / "pages" / f"{n:04d}.json").read_text())
    assert (ms / "pages" / "0001.jpg").read_bytes() == b"scan 3"
    assert (ms / "pages" / "0001.thumb.jpg").read_bytes() == b"thumb 3"
    assert load(1)["lines"][0]["text"] == "text 3" and load(1)["image"]["file"] == "0001.jpg"
    assert load(4)["lines"][0]["text"] == "text 2"
    # Above every revision there was, so an editor open on an old number cannot save over it.
    assert {load(n)["revision"] for n in range(1, 5)} == {5}
    assert load(4)["imported"]["revision"] == 5   # still counts as touched only by the import
    assert (ms / "transcription" / "pages" / "0001.txt").read_text() == "pasted 3"
    assert not (ms / "transcription" / "pages" / "0003.txt").exists()
    m = json.loads((ms / "manuscript.json").read_text())
    assert m["split"] == {"test": [4], "train": [1, 2, 3]}   # the same page stays the test page
    assert m["page_labels"] == {"1": "ג"} and m["renumbered"][0]["by"] == "owner"
    rep = json.loads((ms / "reports" / "transcription.json").read_text())
    assert rep["page_order"] == [1, 2, 3, 4] and rep["reordered"] is False
    assert not list((ms / "pages").glob(".renumber-*"))


def test_renumber_keeps_the_numbers_the_pages_have(tmp_path):
    ms = _ms(tmp_path, 3)
    (ms / "pages" / "0003.jpg").rename(ms / "pages" / "0005.jpg")
    (ms / "pages" / "0003.json").rename(ms / "pages" / "0005.json")
    (ms / "pages" / "0003.thumb.jpg").rename(ms / "pages" / "0005.thumb.jpg")
    pagestore.renumber_pages(ms, [5, 1, 2])
    assert sorted(p.name for p in (ms / "pages").glob("*.jpg") if "thumb" not in p.name) == ["0001.jpg", "0002.jpg", "0005.jpg"]
    assert (ms / "pages" / "0001.jpg").read_bytes() == b"scan 3"


def test_renumber_needs_every_page_once(tmp_path):
    import pytest
    ms = _ms(tmp_path)
    with pytest.raises(ValueError):
        pagestore.renumber_pages(ms, [1, 2, 3])
