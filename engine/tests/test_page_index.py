"""The pages' summaries kept for the lists (maatik_engine/page_index.py): always what the page JSON
says now, and a page that did not change is not read again."""

import json
import os
import time

from maatik_engine import page_index as pi


def _line(i, text, status="pending", engine=None):
    return {"id": f"l_{i:012x}", "order": i, "region": "main", "source": "engine", "status": status,
            "baseline": [[380, 50], [20, 50]], "boundary": [[20, 10], [380, 10], [380, 60], [20, 60]],
            "text": text, "engine_text": text if engine is None else engine}


def _write(d, n, lines, *, age=60.0, revision=1):
    f = d / f"{n:04d}.json"
    f.write_text(json.dumps({"revision": revision, "image": {"width": 400, "height": 300}, "lines": lines}), encoding="utf-8")
    t = time.time() - age
    os.utime(f, (t, t))
    (d / f"{n:04d}.jpg").write_bytes(b"x")


def _reads(monkeypatch):
    seen = []
    real = pi.summary
    monkeypatch.setattr(pi, "summary", lambda p: (seen.append(p is not None), real(p))[1])
    return seen


def test_same_as_the_page_and_read_once(tmp_path, monkeypatch):
    d = tmp_path / "pages"
    d.mkdir()
    _write(d, 1, [_line(0, "שלום עליכם", "approved"), _line(1, "ועל כל ישראל")])
    _write(d, 2, [_line(i, "ויאמר משה אל העם", engine="קקקקקקקק רררררר") for i in range(4)])
    (d / "0003.jpg").write_bytes(b"x")  # not recognised yet
    (d / "0001.doubt.json").write_text("{}")  # not a page
    ix = pi.PageIndex(tmp_path / "cache" / "ix.json")
    seen = _reads(monkeypatch)
    p = ix.pages("ms", d)
    assert list(p) == [1, 2, 3]
    assert (p[1]["lines"], p[1]["approved"], p[1]["recognized"]) == (2, 1, True)
    assert p[2]["placement"]["off"] and not p[1]["placement"]["off"]
    assert p[3]["recognized"] is False and p[3]["revision"] is None
    assert pi.progress(p) == {"first": 1, "lines": 6, "approved": 1, "recognized": 2, "off_pages": [2]}
    assert ix.save() and not ix.save()
    seen.clear()
    again = pi.PageIndex(tmp_path / "cache" / "ix.json")  # another container
    assert again.pages("ms", d) == p and True not in seen and not again.save()


def test_changed_deleted_and_just_saved_pages(tmp_path, monkeypatch):
    d = tmp_path / "pages"
    d.mkdir()
    _write(d, 1, [_line(0, "אמן")])
    _write(d, 2, [_line(0, "אמן")])
    ix = pi.PageIndex(tmp_path / "ix.json")
    ix.pages("ms", d)
    _write(d, 1, [_line(0, "אמן", "approved")], age=30, revision=2)
    assert ix.pages("ms", d)[1]["approved"] == 1
    # Saved twice in the same second, same size: the second one must be seen.
    _write(d, 1, [_line(0, "אבג")], age=0, revision=3)
    assert ix.pages("ms", d)[1]["revision"] == 3
    st = (d / "0001.json").stat()
    _write(d, 1, [_line(0, "אבד")], age=0, revision=4)
    os.utime(d / "0001.json", (st.st_mtime, st.st_mtime))
    assert ix.pages("ms", d)[1]["revision"] == 4
    (d / "0002.jpg").unlink()
    (d / "0002.json").unlink()
    assert list(ix.pages("ms", d)) == [1]
    assert ix.save(slugs=set()) and pi.PageIndex(tmp_path / "ix.json")._load() == {}


def test_other_rules_broken_file_and_deadline(tmp_path):
    d = tmp_path / "pages"
    d.mkdir()
    _write(d, 1, [_line(0, "אמן")])
    f = tmp_path / "ix.json"
    for bad in ('{"rules": "old", "pages": {"ms/0001": {"sig": [1, 1], "is": {}}}}', "not json", "[]"):
        f.write_text(bad)
        assert pi.PageIndex(f).pages("ms", d)[1]["lines"] == 1
    ix = pi.PageIndex(f)
    assert ix.pages("ms", d, deadline=time.monotonic() - 1) is None
    assert ix.pages("ms", d, deadline=time.monotonic() + 60)[1]["lines"] == 1
