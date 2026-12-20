"""The dictionary gate check: a held correction is let through only under the lexicon rules."""

import json

from maatik_engine import dict_gate_check as dg
from maatik_engine import learning_run as lr
from maatik_engine import pagejson as pj
from maatik_engine import review
from tests.test_learning_run import _ms


def _read(model, altos, work, threads):
    work.mkdir(parents=True, exist_ok=True)
    rows = []
    for a in altos:
        page = pj.from_alto(a.read_text(encoding="utf-8"))
        for l in page["lines"]:
            rows.append((a.stem, l["id"], l["text"], l["text"].replace("שלום", "שלומ")))
            l["text"] = l["text"].replace("שלום", "שלומ")
        (work / a.name).write_text(pj.to_alto(page), encoding="utf-8")
    return rows


def test_lexicon_rule_releases_what_the_manuscript_vocabulary_held(tmp_path, monkeypatch):
    monkeypatch.setattr(lr, "read_lines", _read)

    def ask(img, band, prompt):
        fixes = []
        for i, l in enumerate(band):
            if "שלומ" in l["text"]:
                fixes.append({"line": i + 1, "from": "שלומ", "to": "שלום", "kind": "final", "why": ""})
            if "עליכם" in l["text"]:
                # עליכם is in the approved text, עליהם is not: the dictionary gate holds it
                fixes.append({"line": i + 1, "from": "עליכם", "to": "עליהם", "kind": "word", "why": ""})
        out = review.clean_fixes(fixes, band)
        for f in out:
            f["doubt"] = False
        return out, {"usd": 0.0}, None

    out = tmp_path / "run"
    lr.run(_ms(tmp_path), tmp_path / "m", [1, 2, 3], out, [("gemini-helium", "low")], max_usd=5.0,
           workers=1, ask=ask, scorer=None)
    rep = dg.check(out, "helium_low", lambda forms: {f: (30 if f == "עליהם" else 0) for f in forms})
    assert rep["held_by_dictionary"] == 2  # pages 2 and 3 (page 1 had no approved text before it)
    assert rep["held_verdicts"]["harmful"] == 2 and rep["new_words_in_lexicon"] == 1
    m, lx = rep["rules"]["manuscript"], rep["rules"]["lexicon>=20"]
    assert m["released_taken"] == 0 and lx["released_taken"] == 2
    assert lx["gates"]["verdicts"]["harmful"] == m["gates"]["verdicts"]["harmful"] + 2
    assert rep["rules"]["early>=1"]["released_taken"] == 2  # both pages are among the first five
    assert json.dumps(rep)  # numbers only, serialisable
