"""Does a model calibrated on a manuscript read its unseen pages better than the general model?
(the owner, 21.12.2026: "הרץ שלב 1"). No AI.

The active general model is fine-tuned on the approved lines of the chosen training pages only,
with the site's calibration settings (calibrate.calibrate: lrate 0.0001, fixed epochs, frozen
BatchNorm, whole training pages held out for validation), then both models read the test pages,
which never go into training (CLAUDE.md rule 6). It is an experiment: the manuscript's own models,
its active model and its pages are not touched; the new model stays in the run folder, where a
later step (Neon on top of its reading) can take it. The report holds numbers only.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from . import pagejson as pj
from .calibrate import _write_alto, evaluate, load_json, split_validation
from .train import best_weights, finetune


def _altos(ms_dir: Path, pages: list[int], dest: Path) -> tuple[list[Path], int]:
    dest.mkdir(parents=True, exist_ok=True)
    files, lines = [], 0
    for n in pages:
        page = load_json(ms_dir / "pages" / f"{n:04d}.json")
        if not page:
            raise ValueError(f"page {n} is missing")
        tp = pj.training_page(page)
        if not tp["lines"]:
            raise ValueError(f"page {n} has no approved lines")
        files.append(_write_alto(tp, ms_dir / "pages" / page["image"]["file"], dest / f"{n:04d}.xml"))
        lines += len(tp["lines"])
    return files, lines


def run(ms_dir: Path, base_model: Path, train: list[int], test: list[int], out_dir: Path, *,
        epochs: int = 6, lrate: float = 0.0001, threads: int = 2, workers: int = 0, device: str = "cpu",
        train_timeout: float | None = None, _finetune=finetune, _evaluate=evaluate) -> dict:
    if not train or not test or set(train) & set(test):
        raise ValueError("give training pages and test pages, none in both")
    t0 = time.monotonic()
    out_dir.mkdir(parents=True, exist_ok=True)
    train_files, train_lines = _altos(ms_dir, train, out_dir / "work" / "train")
    test_files, test_lines = _altos(ms_dir, test, out_dir / "work" / "test")
    fit, val = split_validation(train_files)
    before = _evaluate(base_model, test_files, out_dir / "work" / "read-general")
    training = _finetune(base_model, fit, out_dir / "model", fmt="alto", eval_files=val, epochs=epochs,
                         lrate=lrate, threads=threads, workers=workers, device=device, timeout=train_timeout)
    new = best_weights(out_dir / "model")
    after = _evaluate(new, test_files, out_dir / "work" / "read-calibrated") if new else None
    report = {"kind": "calib-experiment", "manuscript": ms_dir.name, "base_model": base_model.name,
              "train_pages": train, "validation_pages": [int(p.stem) for p in (val or [])],
              "test_pages": test, "train_lines": train_lines, "test_lines": test_lines,
              "settings": {"epochs": epochs, "lrate": lrate, "device": device, "frozen_batchnorm": True},
              "general": before, "calibrated": after, "calibrated_model": new.name if new else None,
              "training": {**{k: v for k, v in (training or {}).items()
                              if k != "log_tail" and (isinstance(v, (int, float, bool)) or v is None)},
                           "epochs_done": len((training or {}).get("epochs") or []),
                           "failed": bool((training or {}).get("log_tail"))},
              "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "seconds": round(time.monotonic() - t0, 1)}
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report
