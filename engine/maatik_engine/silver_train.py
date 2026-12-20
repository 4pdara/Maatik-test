"""Stage 2 of the owner's experiment (18-20.12.2026): does training on lines an AI proofread,
but nobody approved ("silver"), help the model as much as training on approved lines ("gold")?

On one manuscript whose pages are all approved, the approved text plays two parts: on the gold
pages it is what the model learns from, and on the silver pages and the test pages it is only
the answer key. The silver pages are read with the base model (in their approved outlines) and
proofread by Gemini with the site's review request; what Gemini gives back becomes their text.

Arms, all from the base model, the same settings, measured on the same test pages:
- base:        no training
- gold:        the gold pages only
- gold_silver: the gold pages and the silver pages as Gemini proofread them
- gold_true:   the gold pages and the silver pages with their approved text (the ceiling: what
               silver would give if the proofreading were perfect)
The best epoch is picked on a gold page held out of training, never on test pages. A difference
under half a point of the error rate is treated as noise.

An experiment only: the manuscript is read, never written. Everything goes under the run's
directory.
"""

from __future__ import annotations

import json
import time
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from . import pagejson as pj
from . import proofread_compare as pc
from .calibrate import _write_alto, evaluate, load_json, page_numbers, read_lines, save_json
from .metrics import score
from .train import best_weights, finetune


def choose_pages(ms_dir: Path, n_gold: int, n_silver: int) -> tuple[list[int], list[int], list[int]]:
    """(gold, silver, test): test pages from the stored split; gold and silver from the other
    pages, in page order, only pages whose lines are all approved."""
    m = load_json(ms_dir / "manuscript.json", {})
    test = list((m.get("split") or {}).get("test") or [])
    if not test:
        raise ValueError("no test pages")
    full = []
    for n in page_numbers(ms_dir):
        if n in test:
            continue
        page = load_json(ms_dir / "pages" / f"{n:04d}.json")
        text_lines = [l for l in page.get("lines", []) if (l.get("text") or "").strip()]
        if text_lines and all(l.get("status") == "approved" for l in text_lines):
            full.append(n)
    if len(full) < n_gold + n_silver:
        raise ValueError(f"only {len(full)} fully approved pages outside the test pages")
    return full[:n_gold], full[n_gold:n_gold + n_silver], test


def _page(ms_dir: Path, n: int) -> tuple[dict, Path]:
    page = load_json(ms_dir / "pages" / f"{n:04d}.json")
    return pj.training_page(page), ms_dir / "pages" / page["image"]["file"]


def prepare_silver(ms_dir: Path, base_model: Path, silver: list[int], out_dir: Path, *,
                   threads: int = 3, workers: int = 4, max_usd: float = 6.0) -> dict:
    """Read the silver pages with the base model and have Gemini proofread them. Writes
    silver/<nnnn>.json (the approved lines' outlines with Gemini's text) and silver.json."""
    t0 = time.monotonic()
    work = out_dir / "silver-work"
    (work / "in").mkdir(parents=True, exist_ok=True)
    pages = []
    for n in silver:
        tp, img = _page(ms_dir, n)
        pages.append((n, tp, img))
    altos = [_write_alto(tp, img, work / "in" / f"{n:04d}.xml") for n, tp, img in pages]
    print(f"[silver] reading {sum(len(tp['lines']) for _, tp, _ in pages)} lines of {len(pages)} pages", flush=True)
    rows = read_lines(base_model, altos, work / "read", threads)
    hyp = {lid: h for _, lid, _, h in rows}
    ref = {lid: r for _, lid, r, _ in rows}
    spent = {"usd": 0.0}
    res = pc._proofread("gemini", pc.ask_gemini, "silver", pages, hyp, ref, out_dir, workers, spent, max_usd)
    corrected, covered = res.pop("_corrected"), set(res.pop("_covered"))
    (out_dir / "silver").mkdir(exist_ok=True)
    kept = dropped = 0
    for n, tp, _ in pages:
        p = deepcopy(tp)
        lines = []
        for l in p["lines"]:
            # a line Gemini never answered for keeps the base reading: it is still unapproved text
            l["text"] = corrected.get(l["id"], hyp.get(l["id"], "")).strip()
            if l["text"]:
                lines.append(l)
                kept += 1
            else:
                dropped += 1
        p["lines"] = lines
        save_json(out_dir / "silver" / f"{n:04d}.json", p)
    summary = {"pages": silver, "lines": kept, "dropped_empty": dropped, "answered_lines": len(covered),
               "raw": score([(hyp[l], ref[l]) for l in ref]), "after_gemini": res["after"],
               "fixes": res["fixes"], "verdicts": res["verdicts"], "gemini_usd": res["usd"],
               "errors": res["error_count"], "stopped_at_cap": res["stopped_at_cap"],
               "seconds": round(time.monotonic() - t0, 1)}
    save_json(out_dir / "silver.json", summary)
    return summary


def train_arms(ms_dir: Path, base_model: Path, gold: list[int], silver: list[int], test: list[int],
               out_dir: Path, *, epochs: int = 8, threads: int = 2, workers: int = 2,
               device: str = "cpu") -> dict:
    t0 = time.monotonic()
    tmp = out_dir / "alto"
    for d in ("gold", "silver", "true", "test"):
        (tmp / d).mkdir(parents=True, exist_ok=True)
    gold_files = []
    for n in gold:
        tp, img = _page(ms_dir, n)
        gold_files.append(_write_alto(tp, img, tmp / "gold" / f"{n:04d}.xml"))
    val = gold_files[-1:]
    fit_gold = gold_files[:-1]
    silver_files, true_files = [], []
    for n in silver:
        tp, img = _page(ms_dir, n)
        true_files.append(_write_alto(tp, img, tmp / "true" / f"{n:04d}.xml"))
        sp = load_json(out_dir / "silver" / f"{n:04d}.json")
        silver_files.append(_write_alto(sp, img, tmp / "silver" / f"{n:04d}.xml"))
    test_files = []
    for n in test:
        tp, img = _page(ms_dir, n)
        if tp["lines"]:
            test_files.append(_write_alto(tp, img, tmp / "test" / f"{n:04d}.xml"))
    done = load_json(out_dir / "report.json", {}) or {}
    report = {"created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "gold_pages": gold, "validation_page": gold[-1], "silver_pages": silver, "test_pages": test,
              "settings": {"epochs": epochs, "lrate": 0.0001, "frozen_batchnorm": True, "device": device,
                           "start": "base model"},
              "silver": load_json(out_dir / "silver.json", {}), "arms": {}}
    # a stopped run keeps the arms it finished; only the missing ones are trained again
    for name, arm in (done.get("arms") or {}).items():
        if arm and arm.get("test"):
            report["arms"][name] = arm
    if "base" not in report["arms"]:
        print("[train] measuring the base model", flush=True)
        report["arms"]["base"] = {"test": evaluate(base_model, test_files, out_dir / "eval-base-run", threads)}
        save_json(out_dir / "report.json", report)
    arms = {"gold": fit_gold, "gold_silver": fit_gold + silver_files, "gold_true": fit_gold + true_files}
    stamp = datetime.now(timezone.utc).strftime("%H%M%S")
    for name, files in arms.items():
        if name in report["arms"]:
            print(f"[train] {name}: already measured", flush=True)
            continue
        partial = out_dir / "models" / name
        if partial.exists():  # an arm a stopped run left half trained: kept aside, never overwritten
            partial.rename(partial.with_name(f"{name}-stopped-{stamp}"))
        for d in (out_dir / f"eval-{name}",):
            if d.exists():
                d.rename(d.with_name(f"{d.name}-stopped-{stamp}"))
        print(f"[train] {name}: {len(files)} pages", flush=True)
        t = time.monotonic()
        training = finetune(base_model, files, out_dir / "models" / name, fmt="alto", eval_files=val,
                            epochs=epochs, lrate=0.0001, threads=threads, workers=workers, device=device)
        w = best_weights(out_dir / "models" / name)
        report["arms"][name] = {"pages": len(files), "seconds": round(time.monotonic() - t, 1),
                                "test": evaluate(w, test_files, out_dir / f"eval-{name}", threads) if w else None,
                                "epochs_run": training.get("epochs") if isinstance(training, dict) else None}
        print(f"[train] {name}: {report['arms'][name]['test']}", flush=True)
        save_json(out_dir / "report.json", report)  # kept after every arm, so a stopped run keeps what it measured
    report["seconds"] = round(time.monotonic() - t0, 1)
    save_json(out_dir / "report.json", report)
    return report
