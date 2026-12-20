"""A whole manuscript, page after page, the way the test site learns (the owner, 21.12.2026: "בא
נבדוק את הליום על כתב יד שלם שלומד מהטעויות שלו ... להשוות אותו לניאון").

The general model reads every page once. Then, for each proofreader (a Gemini model and thinking
level), the pages are proofread in order, as if the person checked one page at a time:
  - before a page, the package is built only from the pages already done: the owner's rules, the
    engine's mistakes on those pages, their glossary, and this proofreader's OWN mistakes on them
    (its corrections that broke an approved word), as learning.py builds it on the site;
  - the code gates also learn only from the pages done: the dictionary brake from their approved
    text, the kinds of correction that failed there, and the image-fit check (engine score) with
    the site's fixed threshold (learning.SITE_SCORE_OVER), its doubts ticked;
  - after the page, its approved text stands for the person's approval: the corrections are
    judged against it and become the proofreader's mistakes for the next pages.
The first page starts with the owner's rules alone. Every page is measured before anything from
it is learned, so no page is ever both learned from and measured.

Each request's worst cost is reserved before a page is sent, and nothing is sent past max_usd.
dry=True asks no AI: it reads, counts the lines and bands, and gives the worst and the expected
cost of every proofreader, so the owner can approve an exact cap first.
Writes report.json (numbers only) and, per proofreader, fixes-<name>.json and doubts-<name>.json.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from . import fix_gates as fg
from . import proofread_compare as pc
from . import review
from . import rules_experiment as rx
from .calibrate import _write_alto, read_lines
from .learning import SITE_SCORE_OVER
from .metrics import score

LABELS = {"gemini-4-neon": "Neon", "gemini-helium": "Helium"}
# measured per request (one band, about 6 lines), rules experiment 20.12.2026, ליקוטי הלכות 17-21:
# Neon low 1.71$ / 25 bands, Helium low 0.61$ / 25 bands; Neon medium probe 0.24$ for one band.
# Helium medium and high are not measured yet: guessed from Neon's medium/low ratio (3.5x, 7x).
EXPECTED_PER_BAND = {("gemini-4-neon", "low"): 0.0685, ("gemini-helium", "low"): 0.0242,
                     ("gemini-4-neon", "medium"): 0.24, ("gemini-helium", "medium"): 0.085,
                     ("gemini-helium", "high"): 0.17}


def parse_runs(text: str) -> list[tuple[str, str]]:
    """"gemini-helium:low,gemini-4-neon:low" -> [(model, level), ...]."""
    out = []
    for part in [p.strip() for p in text.split(",") if p.strip()]:
        model, _, level = part.partition(":")
        if model not in LABELS or level not in ("low", "medium", "high"):
            raise ValueError(f"bad run {part!r}: model {sorted(LABELS)}, level low/medium/high")
        out.append((model, level))
    if not out or len(set(out)) != len(out):
        raise ValueError("give one or more different runs")
    return out


def _state(done: list[int], hyp: dict, ref: dict, page_lines: dict, judged: list[dict]) -> tuple[str, fg.Gates, dict]:
    """The request and the gates for the next page, from the pages done so far only."""
    lids = [l for n in done for l in page_lines[n]]
    mistakes = rx.engine_mistakes([(hyp[l], ref[l]) for l in lids])
    gloss = rx.glossary([ref[l] for l in lids])
    # newest mistakes first, as the site lists them
    own = rx.own_mistakes(list(reversed(judged)))
    text = rx.package_text(mistakes, gloss, own)
    gates = fg.Gates(vocab=fg.vocabulary([ref[l] for l in lids]), kinds_off=fg.kinds_off(judged))
    info = {"letters": len(mistakes["letters"]), "word_pairs": len(mistakes["words"]),
            "abbreviations": len(gloss["abbreviations"]), "own_mistakes": len(own),
            "kinds_off": gates.kinds_off, "chars": len(text)}
    return review.PROMPT + "\n\n" + text.replace("{", "{{").replace("}", "}}"), gates, info


def _ask(img: Path, band: list[dict], prompt: str) -> tuple[list[dict], dict, str | None]:
    got: list = []
    fixes, use, err = pc.ask_gemini(img, band, prompt=prompt, schema=rx.SCHEMA_DOUBT, raw_out=got)
    doubtful = {rx._doubt_key(f) for _, fs in got for f in fs if isinstance(f, dict) and f.get("doubt")}
    for f in fixes:
        line_no = next(i + 1 for i, l in enumerate(band) if l["id"] == f["line_id"])
        f["doubt"] = (line_no, f["from"], f["to"]) in doubtful
    return fixes, use, err


def _sub(d: dict, keys) -> dict:
    return {k: d[k] for k in keys if k in d}


def run(ms_dir: Path, model: Path, pages: list[int], out_dir: Path, runs: list[tuple[str, str]], *,
        max_usd: float, max_output: int = 12000, workers: int = 4, threads: int = 3, dry: bool = False,
        ask=None, scorer=None) -> dict:
    t0 = time.monotonic()
    if len(set(pages)) != len(pages) or not pages:
        raise ValueError("give the pages once each")
    out_dir.mkdir(parents=True, exist_ok=True)
    ask = ask or _ask
    loaded = rx._pages(ms_dir, pages)
    (out_dir / "work" / "in").mkdir(parents=True, exist_ok=True)
    altos = [_write_alto(tp, img, out_dir / "work" / "in" / f"{n:04d}.xml") for n, tp, img in loaded]
    rows = read_lines(model, altos, out_dir / "work" / "read", threads)
    # line ids are only unique inside a page: every line is keyed "<page>/<id>"
    hyp = {f"{stem}/{lid}": h for stem, lid, _, h in rows}
    ref = {f"{stem}/{lid}": r for stem, lid, r, _ in rows}
    page_lines = {n: [f"{n:04d}/{l['id']}" for l in tp["lines"] if f"{n:04d}/{l['id']}" in ref] for n, tp, _ in loaded}
    bands_of = {n: review.bands([dict(l, id=f"{n:04d}/{l['id']}", text=hyp[f"{n:04d}/{l['id']}"])
                                 for l in tp["lines"] if f"{n:04d}/{l['id']}" in ref])
                for n, tp, _ in loaded}
    img_of = {n: img for n, _, img in loaded}
    n_bands = sum(len(b) for b in bands_of.values())
    raw = score([(hyp[l], ref[l]) for l in ref])
    pages_info = [{"page": n, "lines": len(page_lines[n]), "bands": len(bands_of[n]),
                   "raw": score([(hyp[l], ref[l]) for l in page_lines[n]])} for n in pages]

    pc.GEMINI["max_output_tokens"] = max_output
    pc.GEMINI["input_tokens_guess"] = 6000  # the request with a full package is about 4,500 tokens
    plan = []
    for m, level in runs:
        pc.set_gemini_model(m)
        per = EXPECTED_PER_BAND.get((m, level))
        plan.append({"run": f"{m}:{level}", "worst_usd": round(pc.worst_cost("gemini") * n_bands, 2),
                     "expected_usd": round(per * n_bands, 2) if per else None})
    report = {"kind": "learning-run", "manuscript": ms_dir.name, "pages": pages, "lines": len(ref),
              "words": raw["words"], "bands": n_bands, "reading_model": model.name, "raw": raw,
              "max_usd": max_usd, "max_output_tokens": max_output, "dry": dry, "plan": plan,
              "pages_info": pages_info, "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if dry:
        report["seconds"] = round(time.monotonic() - t0, 1)
        (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        return report

    if scorer is None:
        scorer, err = rx.engine_scorer(model, altos)
        report["engine_score_error"] = err
    spent = 0.0
    results = {}
    for m, level in runs:
        name = f"{LABELS[m].lower()}_{level}"
        pc.set_gemini_model(m)
        pc.GEMINI["thinking_level"] = level
        worst = pc.worst_cost("gemini")
        done: list[int] = []
        judged_all: list[dict] = []          # every correction it gave, judged alone: what it learns from
        taken = {"no_gates": [], "preticked": [], "gates": []}
        doubts_all: list[dict] = []
        per_page, errors, use_sum = [], 0, {"input_tokens": 0, "output_tokens": 0, "usd": 0.0}
        stopped = False
        for n in pages:
            if spent + worst * len(bands_of[n]) > max_usd:
                stopped = True
                break
            prompt, gates, info = _state(done, hyp, ref, page_lines, judged_all)
            if scorer is not None:
                gates.score = lambda key, text: scorer(key.split("/", 1)[1], text)
                gates.score_over = SITE_SCORE_OVER
            reserved = worst * len(bands_of[n])
            spent += reserved
            with ThreadPoolExecutor(workers) as ex:
                answers = list(ex.map(lambda b: ask(img_of[n], b, prompt), bands_of[n]))
            used = sum(u.get("usd") or 0.0 for _, u, _ in answers)
            failed = [e for _, _, e in answers if e]
            # a failed request stays counted at its worst: it may have been billed anyway
            spent += -reserved + sum(u.get("usd") or 0.0 for _, u, e in answers if not e) + worst * len(failed)
            errors += len(failed)
            for k in ("input_tokens", "output_tokens"):
                use_sum[k] += sum(u.get(k) or 0 for _, u, _ in answers)
            use_sum["usd"] += used
            every = [f for fs, _, _ in answers for f in fs]
            hp = {l: hyp[l] for l in page_lines[n]}
            rp = {l: ref[l] for l in page_lines[n]}
            keep, held = gates.split(every, hp)
            sets = {"no_gates": [f for f in every if not f.get("doubt")], "gates": keep,
                    "preticked": keep + [f for f in held if f.get("preticked")]}
            row = {"page": n, "lines": len(rp), "raw": score([(hp[l], rp[l]) for l in rp]), "learned": info,
                   "usd": round(used, 4), "errors": len(failed)}
            for k, fs in sets.items():
                _, res = rx._judge(fs, hp, rp)
                row[k] = {**res["after"], "verdicts": res["verdicts"]}
                taken[k] += fs
            alone = [{**f, "verdict": rx._verdict_alone(f, hp, rp), "approved": rp[f["line_id"]], "page": n}
                     for f in every]
            doubts_all += [{**f, "verdict": rx._verdict_alone(f, hp, rp), "page": n} for f in held]
            judged_all += alone
            per_page.append(row)
            done.append(n)
            print(f"[{name}] page {n}: " + json.dumps({k: _sub(row[k], ("cer", "wer")) for k in sets}
                                                      | {"usd": row["usd"], "own": info["own_mistakes"]}), flush=True)
        measured = [l for p in done for l in page_lines[p]]
        h, r = {l: hyp[l] for l in measured}, {l: ref[l] for l in measured}
        total = {}
        for k, fs in taken.items():
            judged, res = rx._judge(fs, h, r)
            total[k] = {**res["after"], "verdicts": res["verdicts"]}
            if k == "gates":
                (out_dir / f"fixes-{name}.json").write_text(json.dumps(judged, ensure_ascii=False, indent=1), encoding="utf-8")
        (out_dir / f"doubts-{name}.json").write_text(json.dumps(doubts_all, ensure_ascii=False, indent=1), encoding="utf-8")
        half = len(done) // 2
        halves = {}
        for tag, part in (("first_half", done[:half]), ("second_half", done[half:])):
            ls = [l for p in part for l in page_lines[p]]
            if ls:
                hh, rr = {l: hyp[l] for l in ls}, {l: ref[l] for l in ls}
                fs = [f for f in taken["no_gates"] if f["line_id"] in rr]
                halves[tag] = {"pages": part, "raw": score([(hh[l], rr[l]) for l in rr]),
                               "no_gates": rx._judge(fs, hh, rr)[1]["after"]}
        results[name] = {"model": m, "level": level, "label": f"{LABELS[m]}, חשיבה {level}",
                         "pages_done": done, "stopped_at_cap": stopped, "errors": errors,
                         "raw": score([(h[l], r[l]) for l in r]) if r else None, **total,
                         "halves": halves, "per_page": per_page,
                         **{k: (round(v, 4) if k == "usd" else v) for k, v in use_sum.items()}}
        if pc.RAW:
            (out_dir / f"raw-{name}.json").write_text(json.dumps(pc.RAW, ensure_ascii=False, indent=1), encoding="utf-8")
            pc.RAW.clear()
    report.update(results=results, ai_usd=round(sum(x["usd"] for x in results.values()), 4),
                  seconds=round(time.monotonic() - t0, 1))
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report
