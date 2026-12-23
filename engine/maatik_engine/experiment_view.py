"""What the AI proofreading experiments did, line by line, for the test site's "ניסוי הגהה" page.

Reads only what the experiments already wrote on the volume (proofread_compare and silver_train):
the lines given to the engine (work/in), what the engine read (work/read-*), and each AI's
corrections as they were judged against the approved text (fixes-*.json). Nothing is written,
nothing is sent anywhere, and no AI is asked anything.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import pagejson as pj
from .calibrate import _texts_by_line_id
from .metrics import score
from . import fix_gates as fg

PROOFREADERS = ("gemini", "claude", "claude_rules")  # this order first, then any other
SETS = {
    "base": "קריאה של מודל הבסיס, עמודי הבדיקה",
    "general": "קריאה של המודל הכללי, עמודי הבדיקה",
    "calib": "קריאה של המודל המכויל לכתב היד, עמודי הבדיקה",
    "silver": "עמודי הכסף לאימון, קריאה של מודל הבסיס",
}


def _load(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default
    except (OSError, ValueError):
        return default


def _box(points: list) -> list[int]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return [min(xs), min(ys), max(xs), max(ys)]


def _slug_of(run_dir: Path) -> str:
    # <slug>-<stamp>, the stamp being like 20261220T012550Z
    return run_dir.name.rsplit("-", 1)[0]


def _model_label(report: dict, pname: str) -> str | None:
    if pname.startswith("claude"):
        m, e = report.get("claude_model"), report.get("claude_effort")
        return f"{m}, חשיבה {e}" if m and e else m
    g = report.get("gemini") or {}
    m, t = g.get("model"), g.get("thinking_level")
    return f"{m}, חשיבה {t}" if m and t else m


def compare_runs(root: Path, slug: str) -> dict[tuple[str, str], Path]:
    """For each reading and AI, the run that covered most lines (the newest on a tie)."""
    best: dict[tuple[str, str], tuple[tuple, Path]] = {}
    for d in sorted(root.glob(f"{slug}-*")) if root.exists() else []:
        if _slug_of(d) != slug:
            continue
        report = _load(d / "report.json")
        if not report:
            continue
        for rname, reading in (report.get("readings") or {}).items():
            for pname, res in (reading.get("proofreaders") or {}).items():
                if not (d / f"fixes-{rname}-{pname}.json").exists():
                    continue
                key = (res.get("answered_lines") or 0, d.name)
                if (rname, pname) not in best or key > best[(rname, pname)][0]:
                    best[(rname, pname)] = (key, d)
    return {k: v[1] for k, v in best.items()}


def silver_run(root: Path, slug: str) -> Path | None:
    runs = [d for d in sorted(root.glob(f"{slug}-*")) if root.exists()
            and _slug_of(d) == slug and (d / "fixes-silver-gemini.json").exists()]
    return runs[-1] if runs else None


def slugs(compare_root: Path, silver_root: Path) -> list[str]:
    out = set()
    for root, mark in ((compare_root, "report.json"), (silver_root, "fixes-silver-gemini.json")):
        if root.exists():
            out |= {_slug_of(d) for d in root.iterdir() if (d / mark).exists()}
    return sorted(out)


def _lines(work: Path, read_dir: str) -> tuple[list[dict], dict[str, str]]:
    """The approved lines given to the engine, with their place on the page, and what it read."""
    lines, hyp = [], {}
    for src in sorted((work / "in").glob("*.xml")):
        page = pj.from_alto(src.read_text(encoding="utf-8"))
        n = int(src.stem)
        size = [page["image"]["width"], page["image"]["height"]]
        for i, l in enumerate(page["lines"]):
            pts = l.get("boundary") or l.get("baseline") or [[0, 0]]
            lines.append({"page": n, "line_id": l["id"], "order": l.get("order") or i + 1, "box": _box(pts),
                          "page_size": size, "approved": l["text"]})
        out = work / read_dir / src.name
        if out.exists():
            hyp.update(_texts_by_line_id(out.read_text(encoding="utf-8")))
    return lines, hyp


def _ai(fixes: list[dict], engine: str) -> dict:
    text = engine
    shown = []
    for f in fixes:
        if f.get("verdict") != "not_applied" and "after" in f:
            text = f["after"]
        shown.append({k: f.get(k) for k in ("from", "to", "kind", "why", "verdict")})
    return {"text": text, "fixes": shown}


def _with_preticked(lines: list[dict], fixes: dict[str, list], doubts: dict[str, list]) -> dict:
    """The score if the person takes every correction and every doubt shown ticked."""
    from .proofread_compare import apply_fixes

    pairs, verdicts = [], {"right": 0, "harmful": 0, "neutral": 0, "not_applied": 0}
    for l in lines:
        fs = [f for f in fixes.get(l["line_id"], []) if f.get("verdict") != "not_applied"]
        fs += [f for f in doubts.get(l["line_id"], []) if f.get("preticked")]
        text, judged = apply_fixes(l["engine"], l["approved"], fs)
        for j in judged:
            verdicts[j["verdict"]] += 1
        pairs.append((text, l["approved"]))
    return {"after": score(pairs), "fixes": sum(verdicts.values()), "verdicts": verdicts}


def view(slug: str, set_key: str, compare_root: Path, silver_root: Path) -> dict:
    """The lines of one reading, each with the engine's text, the approved text and each AI's
    corrections with their verdict (right / harmful / neutral / not_applied)."""
    if set_key not in SETS:
        raise ValueError("unknown set")
    runs: dict[str, dict] = {}
    fixes_by: dict[str, dict[str, list]] = {}
    doubts_by: dict[str, dict[str, list]] = {}
    if set_key == "silver":
        d = silver_run(silver_root, slug)
        if not d:
            return {"slug": slug, "set": set_key, "label": SETS[set_key], "runs": {}, "lines": []}
        work, read_dir = d / "silver-work", "read"
        summary = _load(d / "silver.json", {})
        report = _load(d / "report.json", {})
        model = _model_label(report, "gemini")
        if not model:
            raw_replies = _load(d / "raw-silver-gemini.json", [])
            model = raw_replies[0].get("model") if raw_replies and isinstance(raw_replies[0], dict) else None
        runs["gemini"] = {"run": d.name, "model": model,
                          "after": summary.get("after_gemini"), "verdicts": summary.get("verdicts"),
                          "usd": summary.get("gemini_usd"), "answered_lines": summary.get("answered_lines")}
        raw = summary.get("raw")
        fixes_by["gemini"] = {}
        for f in _load(d / "fixes-silver-gemini.json", []):
            fixes_by["gemini"].setdefault(f["line_id"], []).append(f)
    else:
        chosen = compare_runs(compare_root, slug)
        work = read_dir = None
        raw = None
        found = [p for r, p in chosen if r == set_key]
        order = [p for p in PROOFREADERS if p in found] + sorted(p for p in found if p not in PROOFREADERS)
        run_dirs = {}
        for pname in order:
            d = chosen.get((set_key, pname))
            run_dirs[pname] = d
            report = _load(d / "report.json", {})
            res = report["readings"][set_key]["proofreaders"][pname]
            runs[pname] = {"run": d.name, "model": _model_label(report, pname), "after": res.get("after"),
                           "verdicts": res.get("verdicts"), "usd": res.get("usd"),
                           "answered_lines": res.get("answered_lines"), "label": res.get("label"),
                           "doubts": res.get("doubts"), "without_gates": res.get("without_gates"),
                           "with_preticked": res.get("with_preticked")}
            for f in _load(d / f"doubts-{set_key}-{pname}.json", []):
                # runs from before the owner's pick (20.12.2026) carry no mark: the gate tells
                f = {**f, "preticked": f.get("preticked", f.get("gate") in fg.PRETICKED)}
                doubts_by.setdefault(pname, {}).setdefault(f["line_id"], []).append(f)
            raw = raw or report["readings"][set_key].get("raw")
            if work is None and (d / "work" / f"read-{set_key}").exists():
                work, read_dir = d / "work", f"read-{set_key}"
            fixes_by[pname] = {}
            for f in _load(d / f"fixes-{set_key}-{pname}.json", []):
                fixes_by[pname].setdefault(f["line_id"], []).append(f)
        if work is None:
            return {"slug": slug, "set": set_key, "label": SETS[set_key], "runs": runs, "lines": []}
    lines, hyp = _lines(work, read_dir)
    for l in lines:
        l["engine"] = hyp.get(l["line_id"], "")
        l["ai"] = {p: {**_ai(fixes_by[p].get(l["line_id"], []), l["engine"]),
                       "doubts": [{k: f.get(k) for k in ("from", "to", "kind", "why", "verdict", "gate", "preticked")}
                                  for f in doubts_by.get(p, {}).get(l["line_id"], [])]} for p in runs}
    # for a run that has doubts shown ticked and no figure for them yet, work it out here
    for p, r in runs.items():
        if r.get("with_preticked") is None and any(f.get("preticked") for fs in doubts_by.get(p, {}).values() for f in fs):
            r["with_preticked"] = _with_preticked(lines, fixes_by[p], doubts_by[p])
    # what is still wrong after each run, word by word, and why (residual.py; 23.12.2026)
    if set_key != "silver":
        from . import residual

        hyp = {l["line_id"]: l["engine"] for l in lines}
        ref = {l["line_id"]: l["approved"] for l in lines}
        for p in runs:
            if p.endswith("_blind"):
                continue
            d = run_dirs.get(p)
            marks = _load(d / f"engine-doubt-{set_key}.json") if d else None
            per, summary = residual.classify(
                hyp, ref, [f for fs in fixes_by[p].values() for f in fs],
                [f for fs in doubts_by.get(p, {}).values() for f in fs], marks)
            runs[p]["residual"] = {**summary, "engine_marks": marks is not None}
            for l in lines:
                l["ai"][p]["residual"] = per.get(l["line_id"], [])
    if raw is None and lines:
        raw = score([(l["engine"], l["approved"]) for l in lines])
    return {"slug": slug, "set": set_key, "label": SETS[set_key], "raw": raw, "runs": runs,
            "pages": sorted({l["page"] for l in lines}), "lines": lines}
