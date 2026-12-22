"""The rules package experiment: lists built from learning pages only, runs A and B kept apart."""

import json
import sys
import types

from maatik_engine import pagejson as pj
from maatik_engine import review
from maatik_engine import rules_experiment as rx
from tests.test_pagejson import KRAKEN_ALTO


def test_engine_mistakes_counts_letter_swaps_and_words():
    m = rx.engine_mistakes([("דעיל אמר", "לעיל אמר"), ("כדעיל", "כלעיל"), ("דעיל", "לעיל")])
    assert ["ד", "ל", 3, 3] in m["letters"]          # wrong 3 times, read 3 times
    assert ["דעיל", "לעיל", 2, 2] in m["words"]


def test_glossary_and_package_text():
    g = rx.glossary(['עכת"ד אמר ז"ל', 'עכת"ד אמר', "אמר"])
    assert g["abbreviations"][0] == ['עכת"ד', 2]
    assert ["אמר", 3] in g["words"]
    text = rx.package_text({"letters": [["ד", "ל", 3]], "words": []}, g,
                           [{"from": "א", "to": "ב", "approved": "א {x}"}])
    assert "Rules for these manuscripts" in text and 'עכת"ד' in text and "you changed" in text
    # braces in the package do not break the request's format()
    prompt = review.PROMPT + "\n\n" + text.replace("{", "{{").replace("}", "}}")
    assert "{x}" in prompt.format(n=1, lines="1: א")


def _ms(tmp_path):
    ms = tmp_path / "ms-x"
    (ms / "pages").mkdir(parents=True)
    for n in (1, 2):
        p = pj.from_kraken_alto(KRAKEN_ALTO, f"{n:04d}.jpg", "general:v6")
        for l, t in zip(p["lines"], ("שלום עליכם", 'ב"ה')):
            l["text"], l["status"] = t, "approved"
        (ms / "pages" / f"{n:04d}.json").write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
        (ms / "pages" / f"{n:04d}.jpg").write_bytes(b"\xff\xd8")
    return ms


def _fakes(monkeypatch, calls):
    def fake_read(model, altos, work, threads):
        work.mkdir(parents=True, exist_ok=True)
        rows = []
        for a in altos:
            for l in pj.from_alto(a.read_text(encoding="utf-8"))["lines"]:
                rows.append((a.stem, l["id"], l["text"], l["text"].replace("שלום", "שלומ")))
        return rows

    def fake_ask(client, img, band, *, effort=None, prompt=None, schema=None, raw_out=None):
        calls.append((effort, prompt is not None))
        fixes = []
        for i, l in enumerate(band):
            if "שלומ" in (l.get("text") or ""):
                fixes.append({"line": i + 1, "from": "שלומ", "to": "שלום", "kind": "final", "why": "", "doubt": bool(prompt)})
            if 'ב"ה' in (l.get("text") or "") and not prompt:
                fixes.append({"line": i + 1, "from": 'ב"ה', "to": "בה", "kind": "quotes", "why": ""})
        if raw_out is not None:
            raw_out.append((band, fixes))
        return review.clean_fixes(fixes, band), {"input_tokens": 10, "output_tokens": 10, "usd": 0.01}, None

    monkeypatch.setattr(rx, "read_lines", fake_read)
    monkeypatch.setattr(rx.review, "ask_band", fake_ask)
    monkeypatch.setattr(rx, "engine_scorer", lambda model, altos: (None, "no kraken here"))
    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=lambda **k: object()))


def test_run_keeps_a_and_b_apart_and_holds_doubts(tmp_path, monkeypatch):
    ms = _ms(tmp_path)
    calls = []
    _fakes(monkeypatch, calls)
    out = tmp_path / "run"
    rep = rx.run(ms, tmp_path / "model.mlmodel", [1], [2], out, efforts=("low",), max_usd=5.0, workers=1)
    a = json.loads((out / "fixes-general-claude.json").read_text(encoding="utf-8"))
    b = json.loads((out / "fixes-general-claude_rules_low.json").read_text(encoding="utf-8"))
    assert {f["verdict"] for f in a} == {"right", "harmful"}
    assert b == []  # B's only correction was doubtful: held apart, not taken
    doubts = json.loads((out / "doubts-general-claude_rules_low.json").read_text(encoding="utf-8"))
    assert [(d["verdict"], d["gate"]) for d in doubts] == [("right", "ai_doubt")]
    pkg = json.loads((out / "package.json").read_text(encoding="utf-8"))
    assert pkg["own_mistakes"] and pkg["own_mistakes"][0]["from"] == 'ב"ה'
    pr = rep["readings"]["general"]["proofreaders"]
    assert pr["claude_rules_low"]["fixes"] == 0 and pr["claude_rules_low"]["doubts"]["ai_doubt"]["right"] == 1
    assert rep["gates"]["engine_score_error"] == "no kraken here" and rep["gates"]["engine_score_over"] is None
    assert "Check word boundaries first" in (out / "package.txt").read_text(encoding="utf-8")
    assert (out / "work" / "in" / "0002.xml").exists()
    assert not (out / "fixes-general-claude.A.json").exists()


def test_reuse_pays_only_for_b(tmp_path, monkeypatch):
    ms = _ms(tmp_path)
    calls = []
    _fakes(monkeypatch, calls)
    first = tmp_path / "first"
    rx.run(ms, tmp_path / "m", [1], [2], first, efforts=("low",), workers=1)
    calls.clear()
    second = tmp_path / "second"
    rep = rx.run(ms, tmp_path / "m", [1], [2], second, efforts=("low", "medium", "high"), workers=1, reuse_from=first)
    assert all(with_prompt for _, with_prompt in calls)          # no learning pass, no run A
    assert sorted({e for e, _ in calls}) == ["high", "low", "medium"]
    assert rep["reused_from"] == "first" and rep["same_reading_as_reused"]
    assert json.loads((second / "fixes-general-claude.json").read_text(encoding="utf-8")) == \
        json.loads((first / "fixes-general-claude.json").read_text(encoding="utf-8"))
    for e in ("low", "medium", "high"):
        assert (second / f"doubts-general-claude_rules_{e}.json").exists()


def test_experiment_page_shows_both_runs(tmp_path, monkeypatch):
    from maatik_engine import experiment_view as ev

    test_run_keeps_a_and_b_apart_and_holds_doubts(tmp_path, monkeypatch)
    root = tmp_path / "compare"
    root.mkdir()
    (tmp_path / "run").rename(root / "ms-x-20261220T200000Z")
    v = ev.view("ms-x", "general", root, tmp_path / "silver")
    assert set(v["runs"]) == {"claude", "claude_rules_low"}
    assert v["runs"]["claude_rules_low"]["label"] == "Claude עם כללים, חשיבה low"
    line = next(l for l in v["lines"] if l["ai"]["claude_rules_low"]["doubts"])
    assert line["ai"]["claude_rules_low"]["doubts"][0]["gate"] == "ai_doubt"


def test_neon_probe_reserves_worst_case_and_reports(tmp_path, monkeypatch):
    calls = []
    _fakes(monkeypatch, calls)
    ms = _ms(tmp_path)
    run_dir = tmp_path / "run"
    rx.run(ms, tmp_path / "m", [1], [2], run_dir, efforts=("low",), workers=1)
    # the engine's reading of the test page, as kraken writes it (here: the engine read "שלומ")
    alto = (run_dir / "work" / "in-general" / "0002.xml").read_text(encoding="utf-8")
    (run_dir / "work" / "read-general" / "0002.xml").write_text(alto.replace("שלום", "שלומ"), encoding="utf-8")
    asked = []

    def fake_gemini(img, band, prompt=None, schema=None, raw_out=None):
        asked.append((rx.pc.GEMINI["thinking_level"], rx.pc.GEMINI["max_output_tokens"], "Rules for these" in prompt))
        raw = [{"line": 1, "from": "שלומ", "to": "שלום", "kind": "final", "why": "", "doubt": False}]
        if raw_out is not None:
            raw_out.append((band, raw))
        return review.clean_fixes(raw, band), {"input_tokens": 4000, "output_tokens": 9000, "thought_tokens": 8000,
                                               "usd": 0.147}, None

    monkeypatch.setattr(rx.pc, "ask_gemini", fake_gemini)
    rep = rx.neon_probe(run_dir, tmp_path / "probe", max_usd=1.0)
    assert [a[:2] for a in asked] == [("medium", 32000), ("high", 32000)] and all(a[2] for a in asked)
    assert rep["levels"]["high"]["answered"] and rep["levels"]["medium"]["verdicts"]["right"] == 1
    assert rep["worst_per_request"] < 0.5 and rep["usd"] == 0.294
    # a cap smaller than one request's worst case sends nothing
    asked.clear()
    rep = rx.neon_probe(run_dir, tmp_path / "probe2", max_usd=0.3)
    assert asked == [] and rep["levels"]["medium"]["skipped"]


def test_gemini_b_run_uses_the_claude_package(tmp_path, monkeypatch):
    calls = []
    _fakes(monkeypatch, calls)
    ms = _ms(tmp_path)
    first = tmp_path / "first"
    rx.run(ms, tmp_path / "m", [1], [2], first, efforts=("low",), workers=1)
    asked = []

    def fake_gemini(img, band, prompt=None, schema=None, raw_out=None):
        asked.append((rx.pc.GEMINI["thinking_level"], rx.pc.GEMINI["model"], "you changed" in prompt))
        raw = [{"line": i + 1, "from": "שלומ", "to": "שלום", "kind": "final", "why": "", "doubt": False}
               for i, l in enumerate(band) if "שלומ" in (l.get("text") or "")]
        if raw_out is not None:
            raw_out.append((band, raw))
        return review.clean_fixes(raw, band), {"input_tokens": 4500, "output_tokens": 5000, "usd": 0.09}, None

    monkeypatch.setattr(rx.pc, "ask_gemini", fake_gemini)
    calls.clear()
    out = tmp_path / "neon"
    rep = rx.run(ms, tmp_path / "m", [1], [2], out, efforts=("low",), workers=1, reuse_from=first,
                 proofreader="gemini", gemini_max_output=10000)
    assert calls == [] and asked == [("low", "gemini-4-neon", True)]
    pr = rep["readings"]["general"]["proofreaders"]
    assert set(pr) == {"claude", "gemini_rules_low"} and pr["gemini_rules_low"]["verdicts"]["right"] == 1
    assert pr["gemini_rules_low"]["label"] == "Neon עם כללים, חשיבה low"
    assert (out / "fixes-general-gemini_rules_low.json").exists() and not (out / "fixes-general-gemini.json").exists()
    assert json.loads((out / "fixes-general-claude.json").read_text(encoding="utf-8")) == \
        json.loads((first / "fixes-general-claude.json").read_text(encoding="utf-8"))
    with __import__("pytest").raises(ValueError):
        rx.run(ms, tmp_path / "m", [1], [2], tmp_path / "x", proofreader="gemini")
    # Helium keeps its own name and price, so the page shows it beside Neon
    asked.clear()
    out_h = tmp_path / "helium"
    rep = rx.run(ms, tmp_path / "m", [1], [2], out_h, efforts=("low",), workers=1, reuse_from=first,
                 proofreader="gemini", gemini_model="gemini-helium")
    assert asked == [("low", "gemini-helium", True)] and rx.pc.GEMINI["usd_per_mtok_out"] == 7.50
    pr = rep["readings"]["general"]["proofreaders"]
    assert "helium_rules_low" in pr and pr["helium_rules_low"]["label"] == "Helium עם כללים, חשיבה low"
    assert (out_h / "fixes-general-helium_rules_low.json").exists()
    rx.pc.set_gemini_model("gemini-4-neon")
