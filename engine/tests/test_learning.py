"""The site's own learning: the manuscript's three lists follow the approvals, and the AI check
of a page uses them, the owner's rules and the code gates (no AI is asked here)."""

import json

from maatik_engine import learning as ln
from maatik_engine import pagejson as pj
from tests.test_pagejson import KRAKEN_ALTO


def _ms(tmp_path, approved=True):
    ms = tmp_path / "ms-x"
    (ms / "pages").mkdir(parents=True)
    p = pj.from_kraken_alto(KRAKEN_ALTO, "0001.jpg", "general:v6")
    for l, (eng, t) in zip(p["lines"], (("שלומ עליכמ", "שלום עליכם"), ('ב"ה', 'ב"ה'))):
        l["engine_text"], l["text"], l["status"] = eng, t, "approved" if approved else "pending"
    (ms / "pages" / "0001.json").write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    return ms, p


def test_lists_follow_the_approved_text(tmp_path):
    ms, p = _ms(tmp_path)
    data = ln.refresh(ms)
    assert ["מ", "ם", 2] in [r[:3] for r in data["engine_mistakes"]["letters"]]
    # with how many times the engine read that letter (rules v2: 22.12.2026)
    assert next(r for r in data["engine_mistakes"]["letters"] if r[:2] == ["מ", "ם"])[3] >= 2
    assert ['ב"ה', 1] in data["glossary"]["abbreviations"]
    assert data["approved_lines"] == 2 and data["compared_lines"] == 2
    kept = json.loads((ms / "learning" / "lists.json").read_text(encoding="utf-8"))
    assert kept["engine_mistakes"] == data["engine_mistakes"]


def test_nothing_learned_before_approval(tmp_path):
    ms, _ = _ms(tmp_path, approved=False)
    data = ln.refresh(ms)
    assert data["approved_lines"] == 0 and not data["engine_mistakes"]["letters"] and not data["own_mistakes"]


def test_own_mistakes_from_rejections_and_approved_lines(tmp_path):
    ms, p = _ms(tmp_path)
    ids = [l["id"] for l in p["lines"]]
    (ms / "reviews").mkdir()
    rev = {"at": "2026-12-20T10:00:00+00:00", "items": [
        # turned down by the person
        {"id": "r1", "line_id": ids[1], "from": 'ב"ה', "to": "בה", "kind": "quotes", "status": "rejected"},
        # never decided, but the approved line kept the words it replaced
        {"id": "r2", "line_id": ids[0], "from": "עליכם", "to": "עליהם", "kind": "letter", "status": "suggested"},
        # taken, and the approved line has its words: right
        {"id": "r3", "line_id": ids[0], "from": "שלומ", "to": "שלום", "kind": "final", "status": "accepted"}]}
    (ms / "reviews" / "0001.json").write_text(json.dumps(rev, ensure_ascii=False), encoding="utf-8")
    data = ln.refresh(ms)
    got = {(o["from"], o["to"]) for o in data["own_mistakes"]}
    assert got == {('ב"ה', "בה"), ("עליכם", "עליהם")}
    assert data["decisions"]["quotes"] == {"right": 0, "harmful": 1}
    assert data["decisions"]["final"] == {"right": 1, "harmful": 0}
    assert "you changed" in ln.prompt_for(data)


def test_kind_turned_down_often_becomes_doubt(tmp_path):
    ms, p = _ms(tmp_path)
    (ms / "reviews").mkdir()
    items = [{"id": f"r{i}", "line_id": p["lines"][0]["id"], "from": f"א{i}", "to": f"ב{i}", "kind": "letter",
              "status": "rejected" if i < 3 else "accepted"} for i in range(6)]
    (ms / "reviews" / "0001.json").write_text(json.dumps({"at": "x", "items": items}), encoding="utf-8")
    assert ln.refresh(ms)["kinds_off"] == ["letter"]


def test_review_marks_gated_fixes_as_doubts(tmp_path):
    ms, p = _ms(tmp_path)
    for l in p["lines"]:
        l["status"] = "pending"
        l["text"] = l["engine_text"]
    calls = []

    def fake_ask(img, band, prompt=None, schema=None, raw_out=None):
        calls.append(prompt)
        fixes, raw = [], []
        for i, l in enumerate(band):
            if "שלומ" in l["text"]:
                raw.append({"line": i + 1, "from": "שלומ", "to": "שלום", "kind": "final", "why": "", "doubt": False})
                raw.append({"line": i + 1, "from": "עליכמ", "to": "עליכם", "kind": "final", "why": "", "doubt": True})
                fixes += [{"line_id": l["id"], "from": "שלומ", "to": "שלום", "kind": "final", "why": ""},
                          {"line_id": l["id"], "from": "עליכמ", "to": "עליכם", "kind": "final", "why": ""}]
        if raw_out is not None:
            raw_out.append((band, raw))
        return fixes, {"input_tokens": 10, "output_tokens": 5, "usd": 0.01}, None

    scores = {"שלום עליכמ": 9.0}
    scorer = lambda lid, text: scores.get(text, 1.0)
    # No earlier checks: this manuscript has no image-fit threshold yet, so that gate is off, and
    # each correction keeps its score for the next ones (22.12.2026).
    rec, _ = ln.run_review(json.loads(json.dumps(p)), ms / "pages" / "0001.jpg", ms, "owner", workers=1,
                           scorer=scorer, ask=fake_ask, reader="v9")
    first = {(i["from"], i["to"]): i for i in rec["items"]}
    assert not first[("שלומ", "שלום")].get("doubt") and first[("שלומ", "שלום")]["score_delta"] == 8.0
    assert first[("שלומ", "שלום")]["score_model"] == "v9" and rec["learning"]["score_over"] is None
    # Earlier checks of this manuscript, scored by the model that reads it: taken ones low, turned
    # down ones high. The threshold comes from them; a check scored by another model does not count.
    (ms / "reviews").mkdir()
    items = [{"id": f"r{i}", "line_id": "l_x", "from": f"א{i}", "to": f"ב{i}", "kind": "letter", "status": st,
              "score_delta": d, "score_model": "v9"}
             for i, (d, st) in enumerate([(1, "accepted"), (1.5, "accepted"), (2, "accepted"), (2.5, "accepted"),
                                          (3, "accepted"), (3.5, "accepted"), (8, "rejected"), (9, "rejected"), (10, "rejected")])]
    items.append({**items[0], "id": "r99", "score_delta": 0.5, "score_model": "general:v6", "status": "rejected"})
    (ms / "reviews" / "0001.json").write_text(json.dumps({"at": "x", "items": items}), encoding="utf-8")
    data = ln.refresh(ms, "v9")
    assert data["score_over"] == 2.5 and data["score_points"] == 9
    rec, page = ln.run_review(p, ms / "pages" / "0001.jpg", ms, "owner", workers=1,
                              scorer=scorer, ask=fake_ask, reader="v9")
    assert calls and "Rules for these manuscripts" in calls[0]
    by = {(i["from"], i["to"]): i for i in rec["items"]}
    # the image-fit check stopped the first one: offered as a doubt, ticked
    assert by[("שלומ", "שלום")]["doubt"] and by[("שלומ", "שלום")]["gate"] == "engine_score"
    assert by[("שלומ", "שלום")]["preticked"]
    # the AI's own doubt: offered, not ticked
    assert by[("עליכמ", "עליכם")]["gate"] == "ai_doubt" and not by[("עליכמ", "עליכם")]["preticked"]
    assert all(i["status"] == "suggested" for i in rec["items"])
    assert rec["usd"] == 0.01 and "gemini-4-neon" in rec["model"]
    assert (ms / "learning" / "lists.json").exists()


def test_auto_counts_only_once_its_line_is_approved():
    """23.12.2026: a correction put in by itself (status auto) is no decision yet: right for the
    lists once the line is approved with it, nothing before."""
    from maatik_engine import learning as ln
    it = {"id": "1", "line_id": "a", "from": "כיחטאנו", "to": "כי חטאנו", "kind": "split", "status": "auto"}
    pending = {1: {"lines": [{"id": "a", "text": "כי חטאנו", "status": "pending"}]}}
    approved = {1: {"lines": [{"id": "a", "text": "כי חטאנו", "status": "approved"}]}}
    _, kinds = ln.own_mistakes(pending, [(1, {"items": [it]})])
    assert kinds["split"] == {"right": 0, "harmful": 0}
    _, kinds = ln.own_mistakes(approved, [(1, {"items": [it]})])
    assert kinds["split"] == {"right": 1, "harmful": 0}
