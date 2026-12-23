"""The whole-manuscript learning run: each page learns only from the pages before it."""

import json

from maatik_engine import learning_run as lr
from maatik_engine import pagejson as pj
from maatik_engine import review
from tests.test_pagejson import KRAKEN_ALTO


def _ms(tmp_path, n_pages=3):
    ms = tmp_path / "ms-x"
    (ms / "pages").mkdir(parents=True)
    for n in range(1, n_pages + 1):
        p = pj.from_kraken_alto(KRAKEN_ALTO, f"{n:04d}.jpg", "general:v6")
        for l, t in zip(p["lines"], ("שלום עליכם", 'ב"ה')):
            l["text"], l["status"] = t, "approved"
        (ms / "pages" / f"{n:04d}.json").write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
        (ms / "pages" / f"{n:04d}.jpg").write_bytes(b"\xff\xd8")
    return ms


def _fake_read(model, altos, work, threads):
    work.mkdir(parents=True, exist_ok=True)
    rows = []
    for a in altos:
        for l in pj.from_alto(a.read_text(encoding="utf-8"))["lines"]:
            rows.append((a.stem, l["id"], l["text"], l["text"].replace("שלום", "שלומ")))
    return rows


def test_parse_runs():
    assert lr.parse_runs("gemini-helium:low, gemini-4-neon:low") == [("gemini-helium", "low", "v1"), ("gemini-4-neon", "low", "v1")]
    assert lr.parse_runs("gemini-4-neon:low:v1,gemini-4-neon:low:v2") == [("gemini-4-neon", "low", "v1"), ("gemini-4-neon", "low", "v2")]
    for bad in ("", "gemini-helium", "gpt:low", "gemini-helium:max", "gemini-helium:low,gemini-helium:low",
                "gemini-4-neon:low:v3", "gemini-4-neon:low:v2:x", "gemini-4-neon:low,gemini-4-neon:low:v1"):
        try:
            lr.parse_runs(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_dry_run_asks_nothing_and_prices_the_plan(tmp_path, monkeypatch):
    monkeypatch.setattr(lr, "read_lines", _fake_read)
    asked = []
    rep = lr.run(_ms(tmp_path), tmp_path / "m", [1, 2, 3], tmp_path / "out",
                 [("gemini-helium", "low"), ("gemini-4-neon", "low")], max_usd=1.0, dry=True,
                 ask=lambda *a: asked.append(a))
    assert asked == [] and rep["dry"] and rep["lines"] == 6 and rep["bands"] == 3
    helium, neon = rep["plan"]
    assert helium["expected_usd"] < neon["expected_usd"] and helium["worst_usd"] < neon["worst_usd"]
    assert "results" not in rep


def test_each_page_learns_only_from_the_pages_before(tmp_path, monkeypatch):
    monkeypatch.setattr(lr, "read_lines", _fake_read)
    prompts = []

    def fake_ask(img, band, prompt):
        prompts.append(prompt)
        fixes = []
        for i, l in enumerate(band):
            if "שלומ" in l["text"]:
                fixes.append({"line": i + 1, "from": "שלומ", "to": "שלום", "kind": "final", "why": ""})
            if 'ב"ה' in l["text"] and 'you changed "ב"ה"' not in prompt:
                # a mistake it stops making once it has seen it on an earlier page
                fixes.append({"line": i + 1, "from": 'ב"ה', "to": "בה", "kind": "quotes", "why": ""})
        out = review.clean_fixes(fixes, band)
        for f in out:
            f["doubt"] = False
        return out, {"input_tokens": 10, "output_tokens": 10, "usd": 0.01}, None

    rep = lr.run(_ms(tmp_path), tmp_path / "m", [1, 2, 3], tmp_path / "out", [("gemini-helium", "low")],
                 max_usd=5.0, workers=1, ask=fake_ask, scorer=None)
    res = rep["results"]["helium_low"]
    assert res["pages_done"] == [1, 2, 3] and not res["stopped_at_cap"]
    # page 1 starts with the owner's rules only; page 2 knows its own mistake from page 1
    assert "Your own past mistakes" not in prompts[0] and "Your own past mistakes" in prompts[1]
    assert res["per_page"][0]["no_gates"]["verdicts"]["harmful"] == 1
    assert res["per_page"][1]["no_gates"]["verdicts"]["harmful"] == 0
    assert res["per_page"][1]["learned"]["own_mistakes"] == 1
    assert res["no_gates"]["verdicts"] == {"right": 3, "harmful": 1, "neutral": 0, "not_applied": 0}
    assert res["usd"] == 0.03 and rep["ai_usd"] == 0.03
    assert (tmp_path / "out" / "fixes-helium_low.json").exists()


def test_stops_before_a_page_that_would_pass_the_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(lr, "read_lines", _fake_read)
    ms = _ms(tmp_path)
    ok = lambda img, band, prompt: ([], {"usd": 0.001}, None)
    # Helium's worst request (6,000 in, 12,000 out) is about 0.099$: room for two pages, not three
    rep = lr.run(ms, tmp_path / "m", [1, 2, 3], tmp_path / "out", [("gemini-helium", "low")],
                 max_usd=0.2, workers=1, ask=ok, scorer=None)
    res = rep["results"]["helium_low"]
    # real use is tiny, so each page's reservation is given back after it
    assert res["pages_done"] == [1, 2, 3] and not res["stopped_at_cap"]
    rep = lr.run(ms, tmp_path / "m", [1, 2, 3], tmp_path / "out2", [("gemini-helium", "low")],
                 max_usd=0.15, workers=1, ask=lambda img, band, prompt: ([], {}, "timeout"), scorer=None)
    res = rep["results"]["helium_low"]
    assert res["pages_done"] == [1] and res["stopped_at_cap"]  # a failed request stays counted


def test_v1_against_v2_with_the_learned_threshold_and_the_view(tmp_path, monkeypatch):
    """The A/B of 22.12.2026: the same pages under rules v1 and v2, the image-fit threshold learned
    from the pages done (off until they show one), and both written for the "ניסוי הגהה" page."""
    monkeypatch.setattr(lr, "read_lines", _fake_read)
    prompts = []

    def fake_ask(img, band, prompt):
        prompts.append(prompt)
        out = review.clean_fixes([{"line": i + 1, "from": "שלומ", "to": "שלום", "kind": "final", "why": ""}
                                  for i, l in enumerate(band) if "שלומ" in l["text"]], band)
        for f in out:
            f["doubt"] = False
        return out, {"input_tokens": 10, "output_tokens": 10, "usd": 0.01}, None

    view = tmp_path / "view"
    rep = lr.run(_ms(tmp_path), tmp_path / "m", [1, 2, 3], tmp_path / "out",
                 lr.parse_runs("gemini-4-neon:low:v1,gemini-4-neon:low:v2"), max_usd=5.0, workers=1, ask=fake_ask,
                 scorer=lambda lid, text: 1.0, score_gate="learned", view_root=view, view_set="calib")
    v1, v2 = rep["results"]["neon_low"], rep["results"]["neon_low_v2"]
    assert v1["rules"] == "v1" and v2["rules"] == "v2"
    assert "Rules for these manuscripts" in prompts[0] and "DECISION ORDER" in prompts[3]
    # every correction right: no threshold is learned, so the image-fit gate stays off
    assert all(p["learned"]["score_over"] is None for p in v1["per_page"])
    assert v1["no_gates"]["verdicts"]["right"] == 3 and "quotes_same" in v1["no_gates"]
    d = view / "out"
    rep_v = json.loads((d / "report.json").read_text(encoding="utf-8"))
    assert set(rep_v["readings"]["calib"]["proofreaders"]) == {"neon_low", "neon_low_v2"}
    fixes = json.loads((d / "fixes-calib-neon_low_v2.json").read_text(encoding="utf-8"))
    assert fixes and "/" not in fixes[0]["line_id"]
    assert sorted(f.name for f in (d / "work" / "in").glob("*.xml")) == ["0001.xml", "0002.xml", "0003.xml"]
    assert lr.run_name("gemini-4-neon", "low", "v2") == "neon_low_v2"


def test_the_view_shows_what_is_still_wrong(tmp_path, monkeypatch):
    """The "ניסוי הגהה" page: each run's words still wrong, with their class and kind."""
    from maatik_engine import experiment_view as ev

    monkeypatch.setattr(lr, "read_lines", _fake_read)

    def none_taken(img, band, prompt):
        return [], {"usd": 0.0}, None

    view = tmp_path / "view"
    lr.run(_ms(tmp_path), tmp_path / "m", [1, 2], tmp_path / "ms-x-20261222T000000Z",
           [("gemini-4-neon", "low")], max_usd=5.0, workers=1, ask=none_taken, scorer=None, view_root=view, view_set="calib")
    # the reading the view shows: work/read-calib (the fake reader wrote no files: write them)
    d = view / "ms-x-20261222T000000Z"
    for f in (d / "work" / "in").glob("*.xml"):
        (d / "work" / "read-calib" / f.name).write_text(f.read_text(encoding="utf-8").replace("שלום", "שלומ"), encoding="utf-8")
    out = ev.view("ms-x", "calib", view, tmp_path / "silver")
    res = out["runs"]["neon_low"]["residual"]
    assert res["wrong_words"] == 2 and res["classes"] == {"hidden": 2} and not res["engine_marks"]
    wrong = [s for l in out["lines"] for s in l["ai"]["neon_low"]["residual"]]
    assert wrong and wrong[0]["kind"] == "final_letter" and wrong[0]["class"] == "hidden"
