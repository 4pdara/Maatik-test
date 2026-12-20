"""Claude and Gemini on the same lines: the lines of the newest Gemini run's answered bands,
scored for both from their saved corrections. Numbers only."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
from maatik_engine import pagejson as pj  # noqa: E402
from maatik_engine import review  # noqa: E402
from maatik_engine.calibrate import _texts_by_line_id  # noqa: E402
from maatik_engine.metrics import score  # noqa: E402
from maatik_engine.proofread_compare import apply_fixes  # noqa: E402

VOL, ENV = "maatik-test-data", "maatik-test"
slug, claude_run, gemini_run = os.environ["SLUG"], os.environ["CLAUDE_RUN"], os.environ["GEMINI_RUN"]
root = f"experiments/proofread-compare"
tmp = Path(tempfile.mkdtemp())


def get(remote: str) -> Path:
    dest = tmp / remote.replace("/", "_")
    subprocess.run(["modal", "volume", "get", VOL, remote, str(dest), "-e", ENV], check=True, capture_output=True)
    return dest


g_fixes = json.loads(get(f"{root}/{slug}-{gemini_run}/fixes-base-gemini.json").read_text())
c_fixes = json.loads(get(f"{root}/{slug}-{claude_run}/fixes-base-claude.json").read_text())
report = json.loads(get(f"{root}/{slug}-{gemini_run}/report.json").read_text())
offset = report.get("band_offset") or 0
n = report.get("max_bands") or 0
pages = report["test_pages"]
bands = []
for p in pages:
    page = json.loads(get(f"manuscripts/{slug}/pages/{p:04d}.json").read_text())
    tp = pj.training_page(page)
    hyp = _texts_by_line_id(get(f"{root}/{slug}-{claude_run}/work/read-base/{p:04d}.xml").read_text())
    for l in tp["lines"]:
        l["hyp"], l["ref"] = hyp.get(l["id"], ""), l["text"]
        l["text"] = l["hyp"]
    bands += review.bands(tp["lines"])
chosen = bands[offset:offset + n] if n else bands[offset:]
lines = [l for b in chosen for l in b]
out = {"bands": len(chosen), "lines": len(lines), "raw": score([(l["hyp"], l["ref"]) for l in lines])}
for name, fixes in (("claude", c_fixes), ("gemini", g_fixes)):
    by = {}
    for f in fixes:
        by.setdefault(f["line_id"], []).append(f)
    pairs, verdicts = [], {"right": 0, "harmful": 0, "neutral": 0, "not_applied": 0}
    for l in lines:
        after, judged = apply_fixes(l["hyp"], l["ref"], by.get(l["id"], []))
        pairs.append((after, l["ref"]))
        for j in judged:
            verdicts[j["verdict"]] += 1
    out[name] = {"after": score(pairs), "verdicts": verdicts}
print(json.dumps(out, indent=1))
