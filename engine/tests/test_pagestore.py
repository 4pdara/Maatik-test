import json

import pytest

from maatik_engine import pagestore


def _ms(tmp_path):
    ms = tmp_path / "ms"
    (ms / "pages").mkdir(parents=True)
    (ms / "manuscript.json").write_text(json.dumps({"name": "x", "split": {"test": [2], "train": [1, 3]},
                                                    "page_labels": {"1": "101A"}}), encoding="utf-8")
    for n in (1, 2, 3):
        (ms / "pages" / f"{n:04d}.jpg").write_bytes(b"\xff\xd8" + bytes([n]))
        (ms / "pages" / f"{n:04d}.json").write_text(json.dumps({"lines": [
            {"status": "approved"}, {"status": "pending"}]}), encoding="utf-8")
    (ms / "pages" / "0001.ppocrv6-small.alto.xml").write_text("<alto/>")
    (ms / "pages" / "0001.thumb.jpg").write_bytes(b"t")
    (ms / "pages" / "0010.jpg").write_bytes(b"\xff\xd8")  # 0010 must not be taken for 0001
    return ms


def test_delete_moves_every_file_of_the_page_aside(tmp_path):
    ms = _ms(tmp_path)
    e = pagestore.delete_page(ms, 1, by="yosef")
    assert pagestore.page_files(ms, 1) == []
    assert (ms / "pages" / "0010.jpg").exists() and (ms / "pages" / "0002.jpg").exists()
    kept = sorted(p.name for p in (ms / e["dir"]).iterdir())
    assert kept == ["0001.jpg", "0001.json", "0001.ppocrv6-small.alto.xml", "0001.thumb.jpg"]
    m = json.loads((ms / "manuscript.json").read_text())
    assert m["deleted_pages"][0]["page"] == 1 and m["deleted_pages"][0]["label"] == "101A"
    assert m["deleted_pages"][0]["approved"] == 1 and m["deleted_pages"][0]["by"] == "yosef"
    assert m["split"] == {"test": [2], "train": [1, 3]}  # the split never changes
    assert pagestore.deleted_numbers(m) == {1}


def test_restore_brings_the_same_files_back(tmp_path):
    ms = _ms(tmp_path)
    pagestore.delete_page(ms, 2)
    pagestore.restore_page(ms, 2, by="yosef")
    assert (ms / "pages" / "0002.jpg").read_bytes() == b"\xff\xd8\x02"
    m = json.loads((ms / "manuscript.json").read_text())
    assert m["deleted_pages"][0]["restored_by"] == "yosef" and pagestore.deleted_numbers(m) == set()
    assert not (ms / "deleted" / m["deleted_pages"][0]["dir"].split("/")[-1]).exists()


def test_delete_missing_and_restore_twice_are_refused(tmp_path):
    ms = _ms(tmp_path)
    with pytest.raises(FileNotFoundError):
        pagestore.delete_page(ms, 7)
    with pytest.raises(FileNotFoundError):
        pagestore.restore_page(ms, 3)
    pagestore.delete_page(ms, 3)
    (ms / "pages" / "0003.jpg").write_bytes(b"\xff\xd8new")
    with pytest.raises(FileExistsError):
        pagestore.restore_page(ms, 3)


def _whole_ms(root, slug, name=None, same_as=None, runs=True):
    import json as _j
    d = root / slug / "pages"
    d.mkdir(parents=True)
    meta = {k: v for k, v in {"name": name, "same_as": same_as}.items() if v}
    (root / slug / "manuscript.json").write_text(_j.dumps(meta, ensure_ascii=False))
    (d / "0001.jpg").write_bytes(b"x" * 1000)
    (d / "0001.json").write_text("{}")
    (root / slug / "models").mkdir()
    (root / slug / "models" / "v1.safetensors").write_bytes(b"m" * 500)
    if runs:
        (root / slug / "runs.jsonl").write_text('{"kind": "recognize", "usd": 0.001}\n')


def test_delete_manuscript_erases_it_and_keeps_only_the_cost_log(tmp_path):
    import json as _j
    from maatik_engine.pagestore import delete_manuscript

    root, logs = tmp_path / "manuscripts", tmp_path / "deleted"
    _whole_ms(root, "ms-a", name="אגרות")
    rec = delete_manuscript(root, "ms-a", logs, confirm=" אגרות ", by="owner")
    assert not (root / "ms-a").exists()
    assert rec["pages"] == 1 and rec["bytes"] >= 1500 and rec["by"] == "owner"
    kept = list(logs.glob("ms-a-*.runs.jsonl"))
    assert len(kept) == 1 and "recognize" in kept[0].read_text()
    line = _j.loads((logs / "manuscripts.jsonl").read_text().splitlines()[0])
    assert line["name"] == "אגרות" and line["slug"] == "ms-a"


def test_delete_manuscript_needs_the_exact_name_and_no_copies(tmp_path):
    import pytest
    from maatik_engine.pagestore import delete_manuscript

    root, logs = tmp_path / "manuscripts", tmp_path / "deleted"
    _whole_ms(root, "src", name="טולידאנו")
    _whole_ms(root, "copy", name="עותק", same_as="src")
    _whole_ms(root, "morocco-a", runs=False)  # no name: the slug is the name
    with pytest.raises(ValueError):
        delete_manuscript(root, "src", logs, confirm="טולידאנ")
    with pytest.raises(PermissionError):
        delete_manuscript(root, "src", logs, confirm="טולידאנו")
    assert (root / "src").exists()
    with pytest.raises(FileNotFoundError):
        delete_manuscript(root, "nope", logs, confirm="nope")
    delete_manuscript(root, "copy", logs, confirm="עותק")
    delete_manuscript(root, "src", logs, confirm="טולידאנו")  # the copy is gone now
    delete_manuscript(root, "morocco-a", logs, confirm="morocco-a")
    assert sorted(p.name for p in root.iterdir()) == []
