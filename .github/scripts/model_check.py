"""Was one manuscript part of the test site's general model training? Test site only, read only.
Prints booleans and numbers only (the Actions log is public)."""

import json
import os
import subprocess
import sys


def get(path):
    p = subprocess.run(["modal", "volume", "get", "maatik-test-data", path, "-"], capture_output=True, text=True)
    if p.returncode != 0:
        sys.exit(f"cannot read {path}")
    return json.JSONDecoder().raw_decode(p.stdout[p.stdout.index("{"):])[0]


slug = os.environ["SLUG"]
reg = get("models/registry.json")
for layer, info in reg.items() if isinstance(reg, dict) else []:
    if not isinstance(info, dict):
        continue
    active = info.get("active")
    if not active:
        continue
    try:
        m = get(f"models/{layer}/{active}/metrics.json")
    except SystemExit:
        print(layer, "no metrics")
        continue
    tm = m.get("train_manuscripts")
    ho = m.get("holdout")
    print(json.dumps({"layer": layer, "keys": sorted(m)[:30],
                      "train_list_kept": tm is not None, "in_train": (slug in tm) if tm else None,
                      "holdout_kept": ho is not None, "in_holdout": (slug in ho) if ho else None,
                      "train_lines": m.get("train_lines")}))
