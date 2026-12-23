"""The saved results of an AI check run, scored again with code changes only (the owner, 23.12.2026:
the abbreviation check and the ticked number / duplicate-word doubts, measured on what Neon already
answered, with no new Neon call). Also where the engine's own doubt marks fall on what is still
wrong. No AI is asked here.

Input: a learning-run folder's reading (work/in, work/read), its corrections that went in
(fixes-<name>.json) and its doubts (doubts-<name>.json); the approved text of the manuscript's
other pages for the abbreviation index (abbrev.py), plus each test page's text once it is done
(the pages in order, as on the site); and optionally the engine's doubt marks per word.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from . import abbrev
from . import fix_gates as fg
from . import residual
from . import review
from .metrics import score


def read_alto(path: Path) -> list[dict]:
    """The lines of an ALTO file in order: id, text and the words with their confidence."""
    out = []
    for tl in ET.parse(path).getroot().iter():
        if tl.tag.endswith("TextLine"):
            words = []
            for s in tl:
                if s.tag.endswith("String"):
                    try:
                        c = float(s.get("WC", "1"))
                    except ValueError:
                        c = 1.0
                    words.append({"text": s.get("CONTENT", ""), "confidence": c})
            out.append({"id": tl.get("ID"), "text": " ".join(w["text"] for w in words), "words": words})
    return out


def load(folder: Path, name: str) -> dict:
    """hyp, ref (keyed "<page>/<line id>"), pages in order, the corrections taken and the doubts."""
    import json

    hyp, ref, order = {}, {}, {}
    pages = []
    for f in sorted((folder / "work" / "in").glob("*.xml")):
        rd = folder / "work" / "read" / f.name
        if not rd.exists():
            continue
        pages.append(f.stem)
        refs = {l["id"]: l["text"] for l in read_alto(f)}
        lines = read_alto(rd)
        order[f.stem] = lines
        for l in lines:
            if l["id"] in refs:
                hyp[f"{f.stem}/{l['id']}"] = l["text"]
                ref[f"{f.stem}/{l['id']}"] = refs[l["id"]]
    taken = json.loads((folder / f"fixes-{name}.json").read_text(encoding="utf-8"))
    doubts = json.loads((folder / f"doubts-{name}.json").read_text(encoding="utf-8"))
    return {"hyp": hyp, "ref": ref, "pages": pages, "lines": order, "taken": taken, "doubts": doubts}


def abbreviation_doubts(data: dict, other_texts: list[str], preticked: bool) -> list[dict]:
    """The abbreviation check on each test page, in order: its index is the other pages' approved
    text and the test pages done before it. Skips words an AI correction or doubt covers."""
    index = abbrev.Index(other_texts)
    by_line: dict[str, list[str]] = {}
    for f in data["taken"] + data["doubts"]:
        by_line.setdefault(f["line_id"], []).append(f["from"])
    out = []
    for page in data["pages"]:
        keys = [k for k in data["hyp"] if k.startswith(f"{page}/")]
        for k in keys:
            t = data["hyp"][k]
            skip = abbrev.covered(t, by_line.get(k, []))
            for f in abbrev.fixes(k, t, index, skip):
                out.append({**f, "preticked": preticked})
        for k in keys:
            index.add(data["ref"][k])
    for f in out:
        before = data["hyp"][f["line_id"]]
        after = review.replace_once(before, f["from"], review.plain(f["to"]))
        r = data["ref"][f["line_id"]]
        if after is None:
            f["verdict"] = "not_applied"
        else:
            d0, d1 = residual.wdist(before, r), residual.wdist(after, r)
            c0, c1 = residual.dist(residual.norm(before), residual.norm(r)), residual.dist(residual.norm(after), residual.norm(r))
            f["verdict"] = "right" if (d1, c1) < (d0, c0) else "harmful" if (d1, c1) > (d0, c0) else "neutral"
    return out


def variant(data: dict, *, pretick: set[str], extra: list[dict] = (), marks: dict | None = None) -> dict:
    doubts = [{**d, "preticked": d.get("gate") in pretick} for d in data["doubts"]] + list(extra)
    per, summary = residual.classify(data["hyp"], data["ref"], data["taken"], doubts, marks)
    # letters too, on the text the person gets by default (׳ and ״ as one sign)
    cur = {}
    for k, h in data["hyp"].items():
        t = h
        for f in [f for f in data["taken"] if f["line_id"] == k and f.get("verdict") != "not_applied"] + \
                 [d for d in doubts if d["line_id"] == k and d.get("preticked")]:
            new = review.replace_once(t, f["from"], review.plain(f["to"]))
            if new is not None:
                t = new
        cur[k] = t
    sc = score([(cur[k], data["ref"][k]) for k in data["ref"]], quotes_same=True)
    pages: dict = {}
    for p in data["pages"]:
        c = Counter()
        for k, spans in per.items():
            if k.startswith(f"{p}/"):
                for s in spans:
                    c[s["class"]] += s["words"]
        shown = sum(1 for d in doubts if d["line_id"].startswith(f"{p}/"))
        pages[p] = {"doubts_shown": shown, **dict(c)}
    return {"letters_pct": round(100 * (1 - sc["cer"]), 1), "words_pct": round(100 * (1 - sc["wer"]), 1),
            **summary, "per_page": pages, "doubts": len(doubts),
            "preticked": sum(1 for d in doubts if d.get("preticked"))}


def run(data: dict, other_texts: list[str], marks: dict | None) -> dict:
    """The variants: as the run was; with the number and duplicate-word doubts ticked; and the
    abbreviation check added, shown as doubts or ticked."""
    old = {"engine_score"}
    new = set(fg.PRETICKED) - {"abbreviation"}
    abbr_shown = abbreviation_doubts(data, other_texts, preticked=False)
    abbr_ticked = [{**f, "preticked": True} for f in abbr_shown]
    v = Counter(f["verdict"] for f in abbr_shown)
    return {
        "lines": len(data["ref"]), "words": sum(len(residual.norm(r).split()) for r in data["ref"].values()),
        "engine_marks": marks is not None,
        "abbreviation_check": {"offers": len(abbr_shown), **dict(v)},
        "variants": {
            "as_run": variant(data, pretick=old, marks=marks),
            "number_and_duplicate_ticked": variant(data, pretick=new, marks=marks),
            "plus_abbreviation_as_doubts": variant(data, pretick=new, extra=abbr_shown, marks=marks),
            "plus_abbreviation_ticked": variant(data, pretick=new, extra=abbr_ticked, marks=marks),
        },
    }
