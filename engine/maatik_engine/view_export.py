"""Writes a run of learning_run or blind_run in the proofread-compare layout as well, so the test
site's "ניסוי הגהה" page (experiment_view.py) shows it beside the earlier runs (22.12.2026, the
owner: where do I see the comparison). Copies of what the run already wrote; nothing is asked.

Layout (as proofread_compare writes it): <view_root>/<slug>-<stamp>/
  report.json                        readings.<set>.raw, readings.<set>.proofreaders.<name>
  work/in/NNNN.xml, work/read-<set>/NNNN.xml
  fixes-<set>-<name>.json, doubts-<set>-<name>.json
Line ids lose the "<page>/" that learning_run keys them with (experiment_view keys by line id).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path


def _unkey(f: dict) -> dict:
    lid = str(f.get("line_id") or "")
    return {**f, "line_id": lid.split("/", 1)[1] if "/" in lid else lid}


def write(view_root: Path, folder: str, set_key: str, work_in: Path, work_read: Path, *, manuscript: str,
          raw: dict, reading_model: str, proofreaders: dict[str, dict], gemini: dict | None = None,
          extra: dict | None = None) -> Path:
    """proofreaders: name -> {"res": the run's figures (after, verdicts, usd, answered_lines, label,
    doubts, without_gates, with_preticked), "fixes": [...], "doubts": [...]}."""
    d = view_root / folder
    (d / "work" / "in").mkdir(parents=True, exist_ok=True)
    (d / "work" / f"read-{set_key}").mkdir(parents=True, exist_ok=True)
    for src, dst in ((work_in, d / "work" / "in"), (work_read, d / "work" / f"read-{set_key}")):
        for f in sorted(src.glob("*.xml")):
            shutil.copyfile(f, dst / f.name)
    for name, p in proofreaders.items():
        (d / f"fixes-{set_key}-{name}.json").write_text(
            json.dumps([_unkey(f) for f in p.get("fixes") or []], ensure_ascii=False, indent=1), encoding="utf-8")
        (d / f"doubts-{set_key}-{name}.json").write_text(
            json.dumps([_unkey(f) for f in p.get("doubts") or []], ensure_ascii=False, indent=1), encoding="utf-8")
    report = {"manuscript": manuscript, "kind": "view-export", "gemini": gemini, **(extra or {}),
              "readings": {set_key: {"model": reading_model, "raw": raw,
                                     "proofreaders": {n: p["res"] for n, p in proofreaders.items()}}}}
    (d / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return d
