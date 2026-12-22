"""The blind transcription: Gemini reads the strips without the engine's text (no AI asked here)."""

import json

from maatik_engine import blind_run as br
from tests.test_learning_run import _fake_read, _ms


def test_dry_prices_and_asks_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(br, "read_lines", _fake_read)
    asked = []
    rep = br.run(_ms(tmp_path), tmp_path / "m", [1, 2], tmp_path / "out", max_usd=1.0, dry=True,
                 asker=lambda *a: asked.append(a))
    assert asked == [] and rep["bands"] == 2 and rep["lines"] == 4
    assert rep["plan"]["expected_usd"] < rep["plan"]["worst_usd"]
    assert "blind" not in rep


def test_blind_reading_is_scored_and_compared_with_the_engine(tmp_path, monkeypatch):
    monkeypatch.setattr(br, "read_lines", _fake_read)
    prompts = []

    def fake(img, band):
        prompts.append(band)
        # reads the first line right, the second with geresh for gershayim (not counted)
        return ({l["id"]: ("שלום עליכם" if "שלומ" in l["text"] else "ב׳ה") for l in band},
                {"input_tokens": 10, "output_tokens": 10, "usd": 0.02}, None)

    view = tmp_path / "view"
    rep = br.run(_ms(tmp_path), tmp_path / "m", [1, 2], tmp_path / "out", max_usd=1.0, dry=False, workers=1,
                 asker=fake, view_root=view)
    assert all("text" in l for b in prompts for l in b)       # the strips are the check's strips
    assert rep["blind"]["quotes_same"]["wer"] == 0 and rep["blind"]["plain"]["wer"] > 0
    ag = rep["agreement"]
    # engine "שלומ עליכם" against blind "שלום עליכם": agree on one word (right), differ on one
    assert ag["agree_words"] == 4 and ag["agree_accuracy"] == 1.0
    assert ag["differ_words"] == 2 and ag["differ_engine_accuracy"] == 0.0 and ag["differ_blind_accuracy"] == 1.0
    assert rep["usd"] == 0.04
    v = json.loads((view / "out" / "report.json").read_text(encoding="utf-8"))
    assert "neon_blind" in v["readings"]["calib"]["proofreaders"]


def test_the_cap_stops_before_a_strip(tmp_path, monkeypatch):
    monkeypatch.setattr(br, "read_lines", _fake_read)
    rep = br.run(_ms(tmp_path), tmp_path / "m", [1, 2, 3], tmp_path / "out", max_usd=0.25, dry=False, workers=1,
                 asker=lambda img, band: ({}, {}, "timeout"))
    assert rep["stopped_at_cap"] and rep["answered_lines"] == 0
