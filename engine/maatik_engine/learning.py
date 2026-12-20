"""What the AI check learns about one manuscript, from what the person approved (test site, the
owner, 20.12.2026: "להתחיל בצעד 1").

Three lists, kept in manuscripts/<slug>/learning/lists.json and built again whenever a page with
approved lines is saved and before every AI check of a page, so they always follow the approvals:
1. the engine's mistakes in this manuscript: what the engine read (engine_text, kept from the
   recognition) against the approved text of the same line: letter swaps and word pairs;
2. this manuscript's glossary: abbreviations and frequent words of its approved text;
3. the AI's own mistakes: corrections of earlier AI checks that the person turned down, or that
   an approved line now shows were wrong (the words it replaced are still there, its words not).
Also the kinds of correction the person turns down more than a third of the time (at least 5
decisions), which the AI check then offers only as doubts.

Nothing here asks an AI or changes a page. The lists hold the manuscript's words, so they stay on
the volume and on the site (behind its password), never in a public log.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from . import fix_gates as fg
from . import pagejson as pj
from . import review
from . import rules_experiment as rx

LEARN_DIR = "learning"
# The engine-score gate's threshold, from the learning pages of ליקוטי הלכות (rules experiment,
# 20.12.2026: it stopped 36 right corrections and 3 harmful ones at high effort); its stops are
# shown ticked (fix_gates.PRETICKED).
SITE_SCORE_OVER = 5.63
NEON = {"model": "gemini-4-neon", "thinking_level": "low", "max_output_tokens": 12000, "input_tokens_guess": 6000}


def _load(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default
    except (OSError, ValueError):
        return default


def _approved(page: dict) -> list[dict]:
    """The page's approved lines as training sees them: without the transcriber's punctuation, and
    without lines where the scan and the text disagree (a hole, an erased word not read)."""
    return pj.training_page(page)["lines"]


def _pages(ms_dir: Path) -> dict[int, dict]:
    out = {}
    for f in sorted((ms_dir / "pages").glob("[0-9][0-9][0-9][0-9].json")):
        p = _load(f)
        if p:
            out[int(f.stem)] = p
    return out


def _reviews(ms_dir: Path) -> list[tuple[int, dict]]:
    """Every AI check kept for the manuscript, the current one of a page and the older ones."""
    out = []
    for f in sorted((ms_dir / "reviews").glob("[0-9][0-9][0-9][0-9]*.json")):
        r = _load(f)
        if isinstance(r, dict) and isinstance(r.get("items"), list):
            out.append((int(f.name[:4]), r))
    return out


def own_mistakes(pages: dict[int, dict], reviews: list[tuple[int, dict]], top: int = 20) -> tuple[list[dict], dict]:
    """(the AI's mistakes, newest first; per kind, how many the person took and turned down)."""
    line_text = {}
    for p in pages.values():
        for l in _approved(p):
            line_text[l["id"]] = l["text"]
    seen, out, kinds = set(), [], {}
    for _, r in sorted(reviews, key=lambda x: x[1].get("at") or "", reverse=True):
        for it in r["items"]:
            k = kinds.setdefault(it.get("kind") or "word", {"right": 0, "harmful": 0})
            if it.get("status") in ("accepted", "applied"):
                k["right"] += 1
            elif it.get("status") == "rejected":
                k["harmful"] += 1
            approved = line_text.get(it.get("line_id"))
            wrong = it.get("status") == "rejected"
            if not wrong and approved is not None and it.get("from") and it.get("to"):
                # the approved line still has the words it replaced, and not its own
                wrong = review._find(approved, it["from"]) >= 0 and review._find(approved, it["to"]) < 0
            key = (it.get("from"), it.get("to"))
            if wrong and key not in seen and it.get("from") and it.get("to"):
                seen.add(key)
                out.append({"from": it["from"], "to": it["to"], "approved": approved or "",
                            "why": "נדחה" if it.get("status") == "rejected" else "הטקסט המאושר אומר אחרת"})
    return out[:top], kinds


def build(ms_dir: Path) -> dict:
    pages = _pages(ms_dir)
    pairs, refs = [], []
    for p in pages.values():
        for l in _approved(p):
            ref = l["text"]
            refs.append(ref)
            if l.get("source") == "engine" and (l.get("engine_text") or "").strip():
                pairs.append((l["engine_text"], ref))
    reviews = _reviews(ms_dir)
    own, kinds = own_mistakes(pages, reviews)
    decided = [{"kind": k, "verdict": v} for k, c in kinds.items() for v in ("right", "harmful") for _ in range(c[v])]
    return {"updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "approved_lines": len(refs), "compared_lines": len(pairs), "reviews": len(reviews),
            "engine_mistakes": rx.engine_mistakes(pairs), "glossary": rx.glossary(refs),
            "own_mistakes": own, "decisions": kinds, "kinds_off": fg.kinds_off(decided),
            "vocab_words": len(fg.vocabulary(refs))}


def refresh(ms_dir: Path) -> dict:
    """Build the lists and keep them in learning/lists.json."""
    data = build(ms_dir)
    d = ms_dir / LEARN_DIR
    d.mkdir(parents=True, exist_ok=True)
    (d / "lists.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data


def prompt_for(data: dict) -> str:
    text = rx.package_text(data["engine_mistakes"], data["glossary"], data["own_mistakes"])
    return review.PROMPT + "\n\n" + text.replace("{", "{{").replace("}", "}}")


def gates_for(ms_dir: Path, data: dict, scorer=None) -> fg.Gates:
    refs = [l["text"] for p in _pages(ms_dir).values() for l in _approved(p)]
    g = fg.Gates(vocab=fg.vocabulary(refs), kinds_off=list(data.get("kinds_off") or []))
    if scorer is not None:
        g.score, g.score_over = scorer, SITE_SCORE_OVER
    return g


def run_review(page: dict, img_path: Path, ms_dir: Path, by: str | None = None, *, workers: int = 4,
               scorer=None, ask=None) -> tuple[dict, dict]:
    """The AI check of a page with Neon (low thinking), the owner's rules and the manuscript's three
    lists, and the code gates. Same record as review.run, with each held correction marked as a
    doubt (doubt, gate, preticked). Nothing goes into the page by itself."""
    from . import proofread_compare as pc

    data = refresh(ms_dir)
    prompt = prompt_for(data)
    gates = gates_for(ms_dir, data, scorer)
    pc.set_gemini_model(NEON["model"])
    for k in ("thinking_level", "max_output_tokens", "input_tokens_guess"):
        pc.GEMINI[k] = NEON[k]
    ask = ask or pc.ask_gemini
    parts = review.bands(page.get("lines", []))

    def one(band):
        got: list = []
        fixes, use, err = ask(img_path, band, prompt=prompt, schema=rx.SCHEMA_DOUBT, raw_out=got)
        doubtful = {rx._doubt_key(f) for _, fs in got for f in fs if isinstance(f, dict) and f.get("doubt")}
        for f in fixes:
            line_no = next(i + 1 for i, l in enumerate(band) if l["id"] == f["line_id"])
            f["doubt"] = (line_no, f["from"], f["to"]) in doubtful
        return fixes, use, err

    t0 = time.monotonic()
    with ThreadPoolExecutor(workers) as ex:
        answers = list(ex.map(one, parts))
    errors = [e for _, _, e in answers if e]
    if parts and len(errors) == len(parts):
        raise RuntimeError(errors[0])
    text_of = {l["id"]: l.get("text") or "" for l in page.get("lines", [])}
    fixes = [f for fs, _, _ in answers for f in fs]
    keep, held = gates.split(fixes, text_of)
    order = {l["id"]: k + 1 for k, l in enumerate(sorted(page.get("lines", []), key=lambda l: l["order"]))}
    by_id = {l["id"]: l for l in page.get("lines", [])}
    items = []
    for f, doubt in [(f, False) for f in keep] + [(f, True) for f in held]:
        l = by_id[f["line_id"]]
        it = {k: v for k, v in f.items() if k not in ("doubt",)}
        it.update({"id": f"r{len(items) + 1}", "line_no": order.get(l["id"]), "kind_label": review.KINDS[f["kind"]],
                   "status": "suggested", "approved_line": l.get("status") == "approved"})
        if doubt:
            it.update({"doubt": True, "gate": f["gate"], "preticked": bool(f.get("preticked"))})
        items.append(it)
    items.sort(key=lambda i: (i["line_no"] or 0))
    use = {"input_tokens": sum(u.get("input_tokens", 0) for _, u, _ in answers),
           "output_tokens": sum(u.get("output_tokens", 0) for _, u, _ in answers),
           "usd": round(sum(u.get("usd", 0.0) for _, u, _ in answers), 4)}
    rec = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "by": by,
           "model": f"{NEON['model']} (חשיבה {NEON['thinking_level']}) + כללים", "bands": len(parts), "errors": errors,
           "usd": use["usd"], "input_tokens": use["input_tokens"], "output_tokens": use["output_tokens"],
           "seconds": round(time.monotonic() - t0, 1), "items": items,
           "learning": {"updated_at": data["updated_at"], "engine_letter_swaps": len(data["engine_mistakes"]["letters"]),
                        "abbreviations": len(data["glossary"]["abbreviations"]), "own_mistakes": len(data["own_mistakes"]),
                        "kinds_off": data["kinds_off"], "engine_score": scorer is not None},
           "lines": [{"line_no": order[l["id"]], "id": l["id"], "text": l.get("text") or "",
                      "engine_text": l.get("engine_text") or "", "status": l.get("status")} for p in parts for l in p]}
    return rec, page
