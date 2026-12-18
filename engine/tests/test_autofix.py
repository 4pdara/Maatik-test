"""autofix (moved from modal_app 15.12.2026): the split and added lines, with Kraken's cutting and
reading stood in for (the Kraken steps have their own checks)."""
from maatik_engine import autofix, recognize
from tests.test_columns import page_two_columns


def fake_kraken(monkeypatch):
    def outlines(image, baselines, others):
        out = []
        for bl in baselines:
            xs, ys = [p[0] for p in bl], [p[1] for p in bl]
            out.append([[min(xs), min(ys) - 35], [max(xs), min(ys) - 35], [max(xs), max(ys) + 8], [min(xs), max(ys) + 8]])
        return out

    def reread(page, ids, image, model, work, threads=2):
        return {i: [{"text": f"read-{k}", "box": None, "conf": 0.9}] for k, i in enumerate(ids)}

    monkeypatch.setattr(recognize, "outlines_from_baselines", outlines)
    monkeypatch.setattr(recognize, "reread_lines", reread)


def test_split_columns_into_cuts_outlines_and_reads_the_pieces(monkeypatch, tmp_path):
    fake_kraken(monkeypatch)
    p = page_two_columns()
    r = autofix.split_columns_into(p, tmp_path / "x.jpg", tmp_path / "m", "test:v1")
    assert r == {"split": 2, "pieces": 4, "uncut": 0}
    pieces = [l for l in p["lines"] if l.get("auto_split")]
    assert len(pieces) == 4 and all(l["text"].startswith("read-") for l in pieces)
    assert all(l["model_version"] == "test:v1" for l in pieces)


def test_split_columns_into_leaves_a_one_column_page(monkeypatch, tmp_path):
    fake_kraken(monkeypatch)
    from tests.test_columns import line
    p = {"image": {"width": 1700, "height": 1000}, "lines": [line(f"a{i}", 100, 1600, 100 + 60 * i) for i in range(10)]}
    assert autofix.split_columns_into(p, tmp_path / "x.jpg", tmp_path / "m", "v") == {"split": 0}


def test_poly_area():
    assert autofix.poly_area([[0, 0], [10, 0], [10, 5], [0, 5]]) == 50
    assert autofix.poly_area([[0, 0], [1, 1]]) == 0.0
