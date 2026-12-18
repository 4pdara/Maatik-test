"""Shared models: the general Maatik model and one model per script type.

Layers (docs/SPEC.md, "מודלים"):
    general          trained on every permitted manuscript, of every script type
    script-<type>    trained on the permitted manuscripts of one script type
    (per manuscript) calibration from that manuscript's own approved lines (calibrate.py)

Which model reads a page: the manuscript's own calibrated model, else its script type's
model, else the general model, else the base model.

What a shared model may learn from (CLAUDE.md rule 4): only manuscripts whose
training_permission is "owner" (written consent) or "public". A manuscript's test pages
never go into any training, and the manuscripts set aside for measurement ("holdout")
are not trained on at all: the score is what a new customer would get on page one.
"""

from __future__ import annotations

import json
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from . import pagejson as pj
from .calibrate import _write_alto, evaluate, load_json, page_numbers, save_json
from .split import ensure_split
from .train import best_weights, finetune

SCRIPT_TYPES = {
    "moroccan": "מרוקאי",
    "yemenite": "תימני",
    "italian": "איטלקי",
    "baghdadi": "בגדדי / עיראקי",
    "sephardi_eastern": "ספרדי-מזרחי",
    "ashkenazi": "אשכנזי",
    "other": "אחר",
}
PERMISSIONS = ("none", "owner", "public")
ALLOWED = ("owner", "public")

# Training runs on a T4 with 4 cores (modal_app.py). Measured 01.12.2026 (experiments/gpu_vs_cpu):
# the first epoch, which also starts up and prepares the lines, took about 215 s for 264 lines
# (toledano-rh, three runs) and 139 s for 36 lines (a synthetic manuscript): about 127 s fixed
# plus 0.33 s per line. Each further epoch took about 17.4 s for 264 lines (0.066 s per line).
# Reading the held-out lines is not counted. The estimate adds half again on top, since two
# manuscripts are a small sample.
SECONDS_FIXED = 127
SECONDS_PER_LINE_PREP = 0.33
SECONDS_PER_LINE_EPOCH = 0.066
ESTIMATE_MARGIN = 1.5
USD_PER_SECOND_TRAIN = 0.000164 + 4 * 0.0000131 + 8 * 0.00000222  # T4 + 4 cores + 8 GiB


def layer_name(script_type: str | None) -> str:
    return f"script-{script_type}" if script_type else "general"


def registry(models_root: Path) -> dict:
    return load_json(models_root / "registry.json", {}) or {}


def active_weights(models_root: Path, layer: str) -> tuple[Path, str] | None:
    v = registry(models_root).get(layer, {}).get("active")
    if not v:
        return None
    w = best_weights(models_root / layer / v)
    return (w, f"{layer}:{v}") if w else None


def fallback(models_root: Path, manuscript: dict, base: Path, base_label: str) -> tuple[Path, str]:
    """The model for a manuscript that has no calibrated model of its own."""
    st = manuscript.get("script_type")
    if st:
        hit = active_weights(models_root, layer_name(st))
        if hit:
            return hit
    hit = active_weights(models_root, "general")
    return hit if hit else (base, base_label)


def start_model(models_root: Path, layer: str, base: Path, base_label: str) -> tuple[Path, str]:
    """What a new version of `layer` continues from: its own active version, else (for a
    script type) the general model, else the base model."""
    own = active_weights(models_root, layer)
    if own:
        return own
    if layer != "general":
        general = active_weights(models_root, "general")
        if general:
            return general
    return base, base_label


def eligible(manuscripts: dict[str, dict], layer: str) -> list[str]:
    """Slugs a layer may learn from: permitted, of the layer's script type, and not a copy of
    another manuscript (`same_as`: its pages are that manuscript's pages, maybe its test pages)."""
    out = []
    for slug, m in sorted(manuscripts.items()):
        if m.get("training_permission") not in ALLOWED or m.get("same_as"):
            continue
        if layer != "general" and layer_name(m.get("script_type")) != layer:
            continue
        out.append(slug)
    return out


def check_plan(eligible_slugs: list[str], holdout: list[str]) -> str | None:
    """Why a training plan cannot run, or None."""
    if not holdout:
        return "צריך לבחור לפחות כתב יד אחד בצד, למדידה"
    bad = [h for h in holdout if h not in eligible_slugs]
    if bad:
        return f"כתב יד בצד שאין לו הרשאה או שאינו מהסוג הזה: {', '.join(bad)}"
    if not [s for s in eligible_slugs if s not in holdout]:
        return "צריך לפחות כתב יד אחד עם הרשאה לאימון, מלבד אלה שבצד"
    return None


def fix_splits(ms_root: Path, slugs: list[str]) -> dict[str, list[int]]:
    """Rule 6 before a shared model learns from a manuscript: its test pages must already be
    fixed, so that measuring it later (its own calibration) uses pages no model learned from.
    Makes the split with the same function as calibration, once, for every manuscript with
    approved lines and at least 2 pages that has none yet. Returns the splits it made."""
    made = {}
    for slug in slugs:
        ms_dir = ms_root / slug
        mpath = ms_dir / "manuscript.json"
        m = load_json(mpath, {}) or {}
        if m.get("split"):
            continue
        pages = page_numbers(ms_dir)
        if len(pages) < 2:
            continue
        if not any(l.get("status") == "approved" for n in pages
                   for l in (load_json(ms_dir / "pages" / f"{n:04d}.json") or {}).get("lines", [])):
            continue
        made[slug] = ensure_split(m, pages)["test"]
        save_json(mpath, m)
    return made


def collect(ms_root: Path, slugs: list[str], *, skip_test_pages: bool) -> list[tuple[str, int, dict, Path]]:
    """(slug, page, training page, scan) for every page with approved lines."""
    out = []
    for slug in slugs:
        ms_dir = ms_root / slug
        m = load_json(ms_dir / "manuscript.json", {}) or {}
        test = set((m.get("split") or {}).get("test", [])) if skip_test_pages else set()
        for n in page_numbers(ms_dir):
            if n in test:
                continue
            page = load_json(ms_dir / "pages" / f"{n:04d}.json")
            tp = pj.training_page(page)
            if tp["lines"]:
                out.append((slug, n, tp, ms_dir / "pages" / page["image"]["file"]))
    return out


def estimate(lines: int, epochs: int) -> dict:
    seconds = (SECONDS_FIXED + lines * (SECONDS_PER_LINE_PREP + (epochs - 1) * SECONDS_PER_LINE_EPOCH)) * ESTIMATE_MARGIN
    return {"lines": lines, "epochs": epochs, "seconds": round(seconds),
            "usd": round(seconds * USD_PER_SECOND_TRAIN, 2)}


def train(ms_root: Path, models_root: Path, layer: str, holdout: list[str], base: Path, base_label: str, *,
          epochs: int = 6, lrate: float = 0.0001, threads: int = 6, workers: int = 2,
          device: str = "cpu", started_by: str | None = None) -> dict:
    t0 = time.monotonic()
    manuscripts = {d.name: load_json(d / "manuscript.json", {}) or {} for d in sorted(ms_root.iterdir())
                   if d.is_dir() and (d / "manuscript.json").exists()}
    slugs = eligible(manuscripts, layer)
    problem = check_plan(slugs, holdout)
    if problem:
        raise ValueError(problem)
    train_slugs = [s for s in slugs if s not in holdout]

    start, start_label = start_model(models_root, layer, base, base_label)
    versions = [int(p.name[1:]) for p in (models_root / layer).glob("v*") if p.name[1:].isdigit()]
    version = f"v{max(versions, default=0) + 1}"
    out = models_root / layer / version

    fix_splits(ms_root, train_slugs)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        train_pages = collect(ms_root, train_slugs, skip_test_pages=True)
        if not train_pages:
            raise ValueError("אין שורות מאושרות בכתבי היד לאימון")
        files = [_write_alto(tp, img, tmp / f"train-{slug}-{n:04d}.xml") for slug, n, tp, img in train_pages]
        # Validation (which picks the best epoch): every fifth page, spread across manuscripts.
        val = files[2::5] if len(files) >= 5 else files[-1:]
        fit = [f for f in files if f not in val] or files
        train_lines = sum(len(tp["lines"]) for _, _, tp, _ in train_pages)

        # Measurement: every approved line of the manuscripts set aside, per manuscript and in total.
        held = collect(ms_root, holdout, skip_test_pages=False)
        held_files = {h: [_write_alto(tp, img, tmp / f"hold-{slug}-{n:04d}.xml") for slug, n, tp, img in held if slug == h]
                      for h in holdout}
        all_held = [f for fs in held_files.values() for f in fs]
        if not all_held:
            raise ValueError("לכתבי היד שבצד אין שורות מאושרות למדידה")
        before = evaluate(start, all_held, tmp / "eval-before", threads)
        before_each = {h: evaluate(start, fs, tmp / f"eval-before-{h}", threads) for h, fs in held_files.items() if fs}

        result = finetune(start, fit, out, fmt="alto", eval_files=val, epochs=epochs, lrate=lrate,
                          threads=threads, workers=workers, device=device)
        weights = best_weights(out)
        after = evaluate(weights, all_held, tmp / "eval-after", threads) if weights else None
        after_each = ({h: evaluate(weights, fs, tmp / f"eval-after-{h}", threads) for h, fs in held_files.items() if fs}
                      if weights else {})

    promoted = bool(after and after["cer"] is not None and before["cer"] is not None and after["cer"] < before["cer"])
    metrics = {
        "layer": layer, "version": version, "trained_from": start_label,
        "created_at": datetime.now(timezone.utc).isoformat(), "started_by": started_by,
        "train_manuscripts": train_slugs, "holdout": holdout, "train_lines": train_lines,
        "train_pages": len(train_pages), "before": before, "after": after,
        "before_by_manuscript": before_each, "after_by_manuscript": after_each,
        "promoted": promoted,
        "settings": {"epochs": epochs, "lrate": lrate, "frozen_batchnorm": True, "device": device},
        "training": result, "seconds": round(time.monotonic() - t0, 2),
    }
    save_json(out / "metrics.json", metrics)
    if promoted:
        reg = registry(models_root)
        reg[layer] = {"active": version, "since": metrics["created_at"]}
        save_json(models_root / "registry.json", reg)
    return metrics


def summary(models_root: Path, manuscripts: dict[str, dict]) -> dict:
    """Every shared layer: active version, versions with their scores, and who may train it."""
    reg = registry(models_root)
    layers = ["general"] + [layer_name(t) for t in SCRIPT_TYPES]
    out = []
    for layer in layers:
        versions = []
        for v in sorted((models_root / layer).glob("v*"), key=lambda p: int(p.name[1:]) if p.name[1:].isdigit() else 0):
            met = load_json(v / "metrics.json")
            if met:
                met.get("training", {}).pop("log_tail", None)
                versions.append(met)
        el = eligible(manuscripts, layer)
        if layer != "general" and not versions and not el:
            continue
        out.append({"layer": layer, "label": "המודל הכללי" if layer == "general" else f"מודל {SCRIPT_TYPES[layer[7:]]}",
                    "active": reg.get(layer, {}).get("active"), "versions": versions, "eligible": el})
    return {"layers": out, "script_types": SCRIPT_TYPES, "permissions": list(PERMISSIONS)}


def may_borrow(target: dict, source_slug: str, source: dict) -> bool:
    """May a manuscript be read with another manuscript's calibrated model?

    Yes when it is the same manuscript (a copy made for a comparison: `same_as` names the
    source), or when the source may teach the shared models anyway (rule 4: owner or public).
    Otherwise what one customer's pages taught stays with that customer's manuscript."""
    return target.get("same_as") == source_slug or source.get("training_permission") in ("owner", "public")
