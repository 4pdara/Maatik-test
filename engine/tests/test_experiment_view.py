"""The "ניסוי הגהה" page's data: built from what an experiment wrote, nothing else."""

import json

import pytest

from maatik_engine import experiment_view as ev
from maatik_engine import pagejson as pj
from tests.test_pagejson import KRAKEN_ALTO


def _page():
    p = pj.from_kraken_alto(KRAKEN_ALTO, "0006.jpg", "base:ppocrv6-small")
    for l, t in zip(p["lines"], ("שלום עליכם", 'ב"ה')):
        l["text"], l["status"] = t, "approved"
    return p


def _write_run(d, reading, page, engine_texts, fixes, answered, report_extra=None):
    (d / "work" / "in").mkdir(parents=True, exist_ok=True)
    (d / "work" / "in" / "0006.xml").write_text(pj.to_alto(page), encoding="utf-8")
    read = json.loads(json.dumps(page))
    for l, t in zip(read["lines"], engine_texts):
        l["text"] = t
    (d / "work" / f"read-{reading}").mkdir(parents=True, exist_ok=True)
    (d / "work" / f"read-{reading}" / "0006.xml").write_text(pj.to_alto(read), encoding="utf-8")
    report = {"claude_model": "claude-opus-5-5", "claude_effort": "high",
              "gemini": {"model": "gemini-4-neon", "thinking_level": "low"},
              "readings": {reading: {"raw": {"cer": 0.2}, "proofreaders": {}}}}
    for pname, fx in fixes.items():
        report["readings"][reading]["proofreaders"][pname] = {"answered_lines": answered, "after": {"cer": 0.1},
                                                              "verdicts": {"right": 1}, "usd": 0.5}
        (d / f"fixes-{reading}-{pname}.json").write_text(json.dumps(fx, ensure_ascii=False), encoding="utf-8")
    report.update(report_extra or {})
    (d / "report.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")


def test_view_shows_engine_approved_and_each_ai(tmp_path):
    page = _page()
    lid = page["lines"][0]["id"]
    root = tmp_path / "compare"
    fix = {"line_id": lid, "from": "שלומ", "to": "שלום", "kind": "letter", "why": "סופית",
           "mechanical": False, "verdict": "right", "before": "שלומ עליכם", "after": "שלום עליכם",
           "approved": "שלום עליכם"}
    _write_run(root / "ms-1-20261220T012550Z", "base", page, ["שלומ עליכם", 'ב"ה'],
               {"gemini": [fix]}, answered=2)
    # an older run that covered fewer lines is not chosen for Gemini, but is for Claude
    _write_run(root / "ms-1-20261219T210444Z", "base", page, ["שלומ עליכם", 'ב"ה'],
               {"gemini": [], "claude": [dict(fix, verdict="not_applied")]}, answered=1)
    v = ev.view("ms-1", "base", root, tmp_path / "silver")
    assert v["runs"]["gemini"]["run"] == "ms-1-20261220T012550Z"
    assert v["runs"]["claude"]["run"] == "ms-1-20261219T210444Z"
    assert v["runs"]["gemini"]["model"] == "gemini-4-neon, חשיבה low"
    first = next(l for l in v["lines"] if l["line_id"] == lid)
    assert first["engine"] == "שלומ עליכם" and first["approved"] == "שלום עליכם"
    assert first["ai"]["gemini"]["text"] == "שלום עליכם"
    assert first["ai"]["gemini"]["fixes"][0]["verdict"] == "right"
    assert first["ai"]["claude"]["text"] == "שלומ עליכם"  # a fix that did not apply changes nothing
    assert first["page"] == 6 and len(first["box"]) == 4 and first["page_size"][0] > 0
    assert v["pages"] == [6]


def test_view_with_no_runs_is_empty_and_unknown_set_refused(tmp_path):
    v = ev.view("ms-1", "general", tmp_path / "a", tmp_path / "b")
    assert v["lines"] == [] and v["runs"] == {}
    assert ev.view("ms-1", "silver", tmp_path / "a", tmp_path / "b")["lines"] == []
    with pytest.raises(ValueError):
        ev.view("ms-1", "other", tmp_path / "a", tmp_path / "b")


def test_slugs_lists_manuscripts_with_results(tmp_path):
    page = _page()
    _write_run(tmp_path / "c" / "ms-1-20261220T012550Z", "base", page, ["a", "b"], {"gemini": []}, answered=2)
    assert ev.slugs(tmp_path / "c", tmp_path / "s") == ["ms-1"]
