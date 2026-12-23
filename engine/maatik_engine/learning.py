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

from . import abbrev
from . import fix_gates as fg
from . import pagejson as pj
from . import review
from . import rules_experiment as rx
from . import rules_v2

LEARN_DIR = "learning"
# The engine-score gate's threshold, from the learning pages of ליקוטי הלכות (rules experiment,
# 20.12.2026: it stopped 36 right corrections and 3 harmful ones at high effort); its stops are
# shown ticked (fix_gates.PRETICKED). Since 22.12.2026 the site sets the threshold per manuscript
# (score_threshold below) and this fixed one is only for the experiments that ask for it.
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


def _reviews(ms_dir: Path, model: str | None = None) -> list[tuple[int, dict]]:
    """Every AI check kept for the manuscript, the current one of a page and the older ones; with
    `model`, only the checks that model made (22.12.2026: a model learns from its own rejected
    corrections only, never from another model's)."""
    out = []
    for f in sorted((ms_dir / "reviews").glob("[0-9][0-9][0-9][0-9]*.json")):
        r = _load(f)
        if isinstance(r, dict) and isinstance(r.get("items"), list):
            if model and r.get("model") and not str(r["model"]).startswith(model):
                continue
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
            approved = line_text.get(it.get("line_id"))
            if it.get("status") in ("accepted", "applied"):
                k["right"] += 1
            elif it.get("status") == "rejected":
                k["harmful"] += 1
            elif it.get("status") == "auto" and approved is not None:
                # put in by itself (23.12.2026): right once its line is approved with it
                v = _verdict(it, approved)
                if v:
                    k[v] += 1
            wrong = it.get("status") == "rejected"
            if not wrong and approved is not None and it.get("from") and it.get("to"):
                # the approved line still has the words it replaced, and not its own
                wrong = review._find(approved, it["from"]) >= 0 and review._find(approved, review.plain(it["to"])) < 0
            key = (it.get("from"), it.get("to"))
            if wrong and key not in seen and it.get("from") and it.get("to"):
                seen.add(key)
                out.append({"from": it["from"], "to": it["to"], "approved": approved or "",
                            "why": "נדחה" if it.get("status") == "rejected" else "הטקסט המאושר אומר אחרת"})
    return out[:top], kinds


def _verdict(it: dict, approved: str | None) -> str | None:
    """right / harmful for a correction of an AI check, from the person's decision on it, or else
    from the approved line (its words there or not); None when neither tells."""
    if it.get("status") in ("accepted", "applied"):
        return "right"
    if it.get("status") == "rejected":
        return "harmful"
    if approved is None or not it.get("from") or not it.get("to"):
        return None
    has_from = review._find(approved, it["from"]) >= 0
    has_to = review._find(approved, review.plain(it["to"])) >= 0
    if has_to and not has_from:
        return "right"
    if has_from and not has_to:
        return "harmful"
    return None


def score_threshold(pages: dict[int, dict], reviews: list[tuple[int, dict]], reader: str | None) -> dict:
    """The image-fit gate's threshold for this manuscript (22.12.2026, the owner: "כן, להוסיף"):
    from the corrections of earlier AI checks whose engine score was kept (score_delta, under the
    model named in score_model), judged by the person or by the approved line, and only those
    scored by the model that reads the manuscript now (`reader`). fix_gates.threshold_from: the
    lowest score above which at least half broke a word, with at least 5 there; None (the gate
    off) when the approvals show no such place."""
    line_text = {l["id"]: l["text"] for p in pages.values() for l in _approved(p)}
    pts = []
    for _, r in reviews:
        for it in r["items"]:
            d = it.get("score_delta")
            if not isinstance(d, (int, float)) or (reader and it.get("score_model") != reader):
                continue
            v = _verdict(it, line_text.get(it.get("line_id")))
            if v:
                pts.append((float(d), v))
    return {"score_over": fg.threshold_from(pts), "score_points": len(pts),
            "score_harmful": sum(1 for _, v in pts if v == "harmful"), "score_model": reader}


def build(ms_dir: Path, reader: str | None = None) -> dict:
    pages = _pages(ms_dir)
    pairs, refs = [], []
    for p in pages.values():
        for l in _approved(p):
            ref = l["text"]
            refs.append(ref)
            if l.get("source") == "engine" and (l.get("engine_text") or "").strip():
                pairs.append((l["engine_text"], ref))
    reviews = _reviews(ms_dir, NEON["model"])
    own, kinds = own_mistakes(pages, reviews)
    decided = [{"kind": k, "verdict": v} for k, c in kinds.items() for v in ("right", "harmful") for _ in range(c[v])]
    return {"updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **score_threshold(pages, reviews, reader),
            "approved_lines": len(refs), "compared_lines": len(pairs), "reviews": len(reviews),
            "engine_mistakes": rx.engine_mistakes(pairs), "glossary": rx.glossary(refs),
            "own_mistakes": own, "decisions": kinds, "kinds_off": fg.kinds_off(decided),
            "vocab_words": len(fg.vocabulary(refs))}


def refresh(ms_dir: Path, reader: str | None = None) -> dict:
    """Build the lists and keep them in learning/lists.json. reader: the name of the model that
    reads the manuscript now, for the image-fit threshold (kept from the last call without it)."""
    if reader is None:
        reader = (_load(ms_dir / LEARN_DIR / "lists.json", {}) or {}).get("score_model")
    data = build(ms_dir, reader)
    d = ms_dir / LEARN_DIR
    d.mkdir(parents=True, exist_ok=True)
    (d / "lists.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data


def rules_of(ms_dir: Path) -> str:
    """Which rules the AI check of this manuscript uses: manuscript.json "review_rules", v1 (the
    site's request with the owner's rules) unless set to v2 (rules_v2.py)."""
    meta = _load(ms_dir / "manuscript.json", {}) or {}
    r = meta.get("review_rules")
    return r if r in rules_v2.VERSIONS else rules_v2.DEFAULT


def prompt_for(data: dict, rules: str = "v1") -> str:
    if rules == "v2":
        return rules_v2.prompt_with(data["engine_mistakes"], data["glossary"], data["own_mistakes"])
    text = rx.package_text(data["engine_mistakes"], data["glossary"], data["own_mistakes"])
    return review.PROMPT + "\n\n" + text.replace("{", "{{").replace("}", "}}")


def gates_for(ms_dir: Path, data: dict, scorer=None) -> fg.Gates:
    """The code gates for the next check. The image-fit gate only with this manuscript's own
    threshold (score_threshold); off while its approvals show none."""
    refs = [l["text"] for p in _pages(ms_dir).values() for l in _approved(p)]
    g = fg.Gates(vocab=fg.vocabulary(refs), kinds_off=list(data.get("kinds_off") or []))
    if scorer is not None and data.get("score_over") is not None:
        g.score, g.score_over = scorer, float(data["score_over"])
    return g


def score_deltas(fixes: list[dict], text_of: dict[str, str], scorer) -> None:
    """Keep on each correction how much less likely the engine finds the line with it
    (score_delta), so later approvals can set this manuscript's threshold."""
    if scorer is None:
        return
    for f in fixes:
        before = text_of.get(f["line_id"], "")
        after = review.replace_once(before, f["from"], review.plain(f["to"]))
        if after is None:
            continue
        try:
            d = scorer(f["line_id"], after) - scorer(f["line_id"], before)
        except Exception:  # noqa: BLE001
            continue
        if d == d:  # not NaN
            f["score_delta"] = round(d, 3)


def run_review(page: dict, img_path: Path, ms_dir: Path, by: str | None = None, *, workers: int = 4,
               scorer=None, ask=None, reader: str | None = None) -> tuple[dict, dict]:
    """The AI check of a page with Neon (low thinking), the owner's rules and the manuscript's three
    lists, and the code gates. Same record as review.run, with each held correction marked as a
    doubt (doubt, gate, preticked). Nothing goes into the page by itself."""
    from . import proofread_compare as pc

    data = refresh(ms_dir, reader)
    rules = rules_of(ms_dir)
    prompt = prompt_for(data, rules)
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
    score_deltas(fixes, text_of, scorer)
    if scorer is not None and reader:
        for f in fixes:
            if "score_delta" in f:
                f["score_model"] = reader
    keep, held = gates.split(fixes, text_of)
    # abbreviation marks against this manuscript's approved text (abbrev.py, 23.12.2026), on the
    # words no AI correction covers; offered as doubts
    index = abbrev.Index([l["text"] for p in _pages(ms_dir).values() for l in _approved(p)])
    for l in page.get("lines", []):
        t = l.get("text") or ""
        if not t.strip() or l.get("region") == "decoration":
            continue
        skip = abbrev.covered(t, [f["from"] for f in fixes if f["line_id"] == l["id"]])
        for f in abbrev.fixes(l["id"], t, index, skip):
            held.append({**f, "preticked": "abbreviation" in fg.PRETICKED})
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
           "model": f"{NEON['model']} (חשיבה {NEON['thinking_level']}) + כללים", "rules": rules, "bands": len(parts), "errors": errors,
           "usd": use["usd"], "input_tokens": use["input_tokens"], "output_tokens": use["output_tokens"],
           "seconds": round(time.monotonic() - t0, 1), "items": items,
           "learning": {"updated_at": data["updated_at"], "engine_letter_swaps": len(data["engine_mistakes"]["letters"]),
                        "abbreviations": len(data["glossary"]["abbreviations"]), "own_mistakes": len(data["own_mistakes"]),
                        "kinds_off": data["kinds_off"], "engine_score": gates.score is not None,
                        "score_over": data.get("score_over"), "score_points": data.get("score_points", 0),
                        "score_model": reader},
           "lines": [{"line_no": order[l["id"]], "id": l["id"], "text": l.get("text") or "",
                      "engine_text": l.get("engine_text") or "", "status": l.get("status")} for p in parts for l in p]}
    return rec, page
