"""Which base model calibrates better: the same calibration from each base, side by side.

For one manuscript, each base model is measured on the test pages, calibrated with the
same settings and the same approved lines as "improve the model" (calibrate.py), and
measured again. Only an experiment: the manuscript is read, never written. Its split
must already exist, its active model does not change, and the trained weights go into a
new directory outside the manuscript (rule 5: nothing is overwritten). Test pages never
go into training (rule 6).
"""

from __future__ import annotations

import json
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from .calibrate import build_sets, evaluate, load_json, page_numbers, save_json, split_validation
from .train import best_weights, finetune


def run(
    ms_dir: Path,
    models: dict[str, Path],
    out_root: Path,
    *,
    epochs: int = 6,
    lrate: float = 0.0001,
    threads: int = 2,
    workers: int = 0,
    train_timeout: float | None = None,
) -> dict:
    if out_root.exists() and any(out_root.iterdir()):
        raise FileExistsError(f"{out_root} is not empty; nothing is overwritten")
    out_root.mkdir(parents=True, exist_ok=True)
    manuscript = load_json(ms_dir / "manuscript.json", {})
    split = manuscript.get("split")
    if not split:
        raise ValueError("no stored split: calibrate the manuscript once first")
    pages = page_numbers(ms_dir)
    report = {
        "slug": ms_dir.name,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "test_pages": split["test"],
        "settings": {"epochs": epochs, "lrate": lrate, "batch_size": 8, "augment": False,
                     "frozen_batchnorm": True, "threads": threads, "workers": workers,
                     "train_timeout": train_timeout},
        "results": [],
    }
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        train_files, test_files, train_lines, test_lines = build_sets(ms_dir, pages, split, tmp)
        fit_files, val_files = split_validation(train_files)
        report.update(train_lines=train_lines, test_lines=test_lines,
                      validation_pages=[int(p.stem) for p in (val_files or [])])
        for name, model in models.items():
            row = {"model": name}
            t = time.monotonic()
            row["before"] = evaluate(model, test_files, tmp / f"before-{name}", threads)
            row["eval_seconds"] = round(time.monotonic() - t, 1)
            print(json.dumps({"model": name, "before": row["before"]}, ensure_ascii=False), flush=True)
            row["training"] = finetune(model, fit_files, out_root / name, fmt="alto", eval_files=val_files,
                                       epochs=epochs, lrate=lrate, threads=threads, workers=workers,
                                       timeout=train_timeout)
            new_model = best_weights(out_root / name)
            if new_model:
                t = time.monotonic()
                row["after"] = evaluate(new_model, test_files, tmp / f"after-{name}", threads)
                row["eval_after_seconds"] = round(time.monotonic() - t, 1)
                row["weights"] = str(new_model.relative_to(out_root))
            else:
                row["after"] = None
            print(json.dumps({k: row[k] for k in ("model", "before", "after")}, ensure_ascii=False), flush=True)
            report["results"].append(row)
            # Written after every model, so a run stopped later still keeps what it measured.
            save_json(out_root / "report.json", report)
    return report
