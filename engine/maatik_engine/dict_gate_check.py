"""Would the dictionary gate do better with the big lexicon? (the owner, 21.12.2026: "תריץ את
הבדיקה"). No AI: it reads the corrections an earlier learning run kept (learning_run.py).

The dictionary gate (fix_gates.dictionary_brake) holds a correction when the words it replaces are
all in the manuscript's approved text and a new word is not. In a new manuscript that text is a
few pages, so many right corrections are held. Here every correction that gate held is looked at
again under other rules:
  manuscript   as it ran (the approved text of the pages done before it);
  lexicon>=N   also let it pass when the new words are in the big lexicon (Sefaria and the open
               sources, counts.sqlite) at least N times;
  early>=N     the big lexicon only while fewer than EARLY pages were done, then as it ran.
A released correction still meets the gates that come after the dictionary in fix_gates.Gates.why:
the kinds turned off on that page, and the image-fit check (engine score, the site's threshold,
held ticked). Every rule is scored the same way, so the rules compare with each other; the
"manuscript" row is the run's own number computed again.
The report holds numbers only.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import doubt
from . import fix_gates as fg
from . import pagejson as pj
from . import review
from . import rules_experiment as rx
from .calibrate import _texts_by_line_id
from .learning import SITE_SCORE_OVER
from .metrics import score

EARLY = 5
THRESHOLDS = (1, 5, 20)


def _clean(f: dict) -> dict:
    return {k: f[k] for k in ("line_id", "line", "from", "to", "kind", "why", "doubt") if k in f}


def check(run_dir: Path, name: str, counts, scorer=None) -> dict:
    """counts(forms) -> {form: times in the big lexicon}. scorer(line id, text) -> engine score."""
    rep = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    res = rep["results"][name]
    kinds_off_at = {p["page"]: p["learned"]["kinds_off"] for p in res["per_page"]}
    pages_done = res["pages_done"]
    hyp, ref = {}, {}
    for n in pages_done:
        src = (run_dir / "work" / "in" / f"{n:04d}.xml").read_text(encoding="utf-8")
        read = _texts_by_line_id((run_dir / "work" / "read" / f"{n:04d}.xml").read_text(encoding="utf-8"))
        for l in pj.from_alto(src)["lines"]:
            if l["id"] in read:
                hyp[f"{n:04d}/{l['id']}"], ref[f"{n:04d}/{l['id']}"] = read[l["id"]], l["text"]
    kept = [_clean(f) for f in json.loads((run_dir / f"fixes-{name}.json").read_text(encoding="utf-8"))]
    doubts = json.loads((run_dir / f"doubts-{name}.json").read_text(encoding="utf-8"))
    held_dict = [d for d in doubts if d.get("gate") == "dictionary"]
    other_ticked = [_clean(d) for d in doubts if d.get("preticked") and d.get("gate") != "dictionary"]
    new_words = {doubt.form(w) for d in held_dict for w in d["to"].split() if doubt.form(w)}
    lex = counts(sorted(new_words))
    order = {n: i for i, n in enumerate(pages_done)}

    def in_lexicon(d, least):
        ws = [doubt.form(w) for w in d["to"].split() if review.letters(w)]
        return bool(ws) and all(lex.get(w, 0) >= least for w in ws)

    def after_dictionary(d):
        """None when it is taken, else the gate that holds it (and whether that one is ticked)."""
        if d.get("kind") in kinds_off_at.get(d["page"], []) and not review.mechanical(d["from"], d["to"]):
            return "kind_off"
        if scorer is not None:
            lid = d["line_id"].split("/", 1)[1]
            after = review.replace_once(hyp[d["line_id"]], d["from"], d["to"])
            if after is not None and scorer(lid, after) - scorer(lid, hyp[d["line_id"]]) > SITE_SCORE_OVER:
                return "engine_score"
        return None

    rules = {"manuscript": lambda d: False}
    for t in THRESHOLDS:
        rules[f"lexicon>={t}"] = lambda d, t=t: in_lexicon(d, t)
        rules[f"early>={t}"] = lambda d, t=t: order[d["page"]] < EARLY and in_lexicon(d, t)
    out = {"held_by_dictionary": len(held_dict),
           "held_verdicts": {v: sum(1 for d in held_dict if d["verdict"] == v) for v in ("right", "harmful", "neutral", "not_applied")},
           "new_words": len(new_words), "new_words_in_lexicon": sum(1 for w in new_words if lex.get(w, 0) > 0),
           "rules": {}}
    for rname, release in rules.items():
        taken, ticked, verdicts = [], [], {"right": 0, "harmful": 0, "neutral": 0, "not_applied": 0}
        for d in held_dict:
            if not release(d):
                continue
            g = after_dictionary(d)
            if g is None:
                taken.append(_clean(d))
                verdicts[d["verdict"]] += 1
            elif g == "engine_score":
                ticked.append(_clean(d))
        _, gates = rx._judge(kept + taken, hyp, ref)
        _, pre = rx._judge(kept + taken + other_ticked + ticked, hyp, ref)
        out["rules"][rname] = {"released_taken": len(taken), "released_verdicts": verdicts,
                               "released_ticked": len(ticked),
                               "gates": {**gates["after"], "verdicts": gates["verdicts"]},
                               "preticked": {**pre["after"], "verdicts": pre["verdicts"]}}
    by_gate: dict = {}
    for d in doubts:
        g = by_gate.setdefault(d.get("gate") or "?", {"right": 0, "harmful": 0, "neutral": 0, "not_applied": 0})
        g[d["verdict"]] += 1
    out["doubts_by_gate"] = by_gate
    out["raw"] = score([(hyp[l], ref[l]) for l in ref])
    out["reported"] = {k: {kk: res[k][kk] for kk in ("cer", "wer")} for k in ("no_gates", "preticked", "gates")}
    return out
