"""Copy two models from production into the test site, read-only on the production side.

Approved by the owner on 18.12.2026: the active general model and line finder v5.
Production (volume maatik-data, workspace default environment) is only read with
`modal volume get` and `modal volume ls`. Everything written goes to volume maatik-test-data
in the maatik-test environment. No manuscript, page, transcription or user is copied, and
metrics.json is reduced to its plain values (no lists of manuscripts or lines).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PROD_VOLUME = "maatik-data"
TEST_VOLUME = "maatik-test-data"
TEST_ENV = "maatik-test"
LINE_FINDER_VERSION = "v5"
MARK = "maatik-data (read-only copy)"


def _prod_env() -> dict:
    env = dict(os.environ)
    env.pop("MODAL_ENVIRONMENT", None)  # production runs in the workspace default environment
    return env


def prod(*args: str) -> subprocess.CompletedProcess:
    assert args[0] in ("get", "ls"), "production is only read"
    return subprocess.run(["modal", "volume", args[0], PROD_VOLUME, *args[1:]],
                          env=_prod_env(), capture_output=True, text=True)


def test(*args: str) -> subprocess.CompletedProcess:
    assert args[0] in ("get", "put", "ls", "create")
    vol = [] if args[0] == "create" else [TEST_VOLUME]
    if args[0] == "create":
        args = (args[0], TEST_VOLUME, *args[1:])
    env = dict(os.environ, MODAL_ENVIRONMENT=TEST_ENV)
    return subprocess.run(["modal", "volume", args[0], *vol, *args[1:], "-e", TEST_ENV],
                          env=env, capture_output=True, text=True)


def must(p: subprocess.CompletedProcess, what: str) -> str:
    if p.returncode != 0:
        sys.exit(f"{what} failed:\n{p.stdout[-2000:]}\n{p.stderr[-2000:]}")
    return p.stdout


def read_json(text: str):
    """`modal volume get ... -` can print more after the file, so read only the first JSON value."""
    return json.JSONDecoder().raw_decode(text.lstrip())[0]


def names(listing: str) -> list[str]:
    out = []
    for item in read_json(listing or "[]"):
        if isinstance(item, dict):
            v = next((item[k] for k in item if k.lower() in ("filename", "path", "name")), "")
        else:
            v = str(item)
        if v:
            out.append(Path(str(v)).name)
    return out


def best(files: list[str]) -> str | None:
    def score(n: str) -> float:
        s = n[len("best_"):-len(".safetensors")]
        try:
            return float(s)
        except ValueError:
            return -1.0
    cands = [n for n in files if n.startswith("best_") and n.endswith(".safetensors")]
    return sorted(cands, key=score)[-1] if cands else None


_DROP = object()


def _clean(v):
    """Numbers, short strings and dicts of them; lists (manuscripts, lines) are dropped."""
    if isinstance(v, (int, float, bool)) or v is None or (isinstance(v, str) and len(v) <= 120):
        return v
    if isinstance(v, dict):
        out = {k: c for k, x in v.items() if "manuscript" not in k and (c := _clean(x)) is not _DROP}
        return out
    return _DROP


def plain(metrics: dict) -> dict:
    """metrics.json without lists of manuscripts or lines, per-manuscript scores or the training
    log, but with the scores (before/after) the models page shows."""
    return {k: c for k, v in metrics.items()
            if "manuscript" not in k and k != "training" and (c := _clean(v)) is not _DROP}


def main() -> None:
    force = os.environ.get("FORCE_COPY") == "true"
    work = Path(tempfile.mkdtemp())

    # Once only: after the first copy the test site keeps its own models and never reads
    # production again, so a later deploy does not overwrite a model trained in the test site.
    done = test("get", "models/copied_from_production.json", "-")
    if not force and done.returncode == 0 and done.stdout.strip():
        print("The models were already copied once. Nothing to do; production is not read.")
        return

    test_reg: dict = {}
    got = test("get", "models/registry.json", "-")
    if got.returncode == 0 and got.stdout.strip():
        test_reg = read_json(got.stdout)

    prod_reg = read_json(must(prod("get", "models/registry.json", "-"), "Reading production registry"))
    general_v = prod_reg.get("general", {}).get("active")
    if not general_v:
        sys.exit("Production has no active general model")

    test("create")  # fine if it already exists
    for layer, version in (("general", general_v), ("segmentation", LINE_FINDER_VERSION)):
        files = names(must(prod("ls", f"models/{layer}/{version}", "--json"), f"Listing {layer}/{version}"))
        weights = best(files)
        if not weights:
            sys.exit(f"No model file in {layer}/{version}")
        local = work / layer / version
        local.mkdir(parents=True)
        must(prod("get", f"models/{layer}/{version}/{weights}", str(local / weights)), f"Copying {layer}/{version}")
        metrics = {}
        if "metrics.json" in files:
            metrics = plain(read_json(must(prod("get", f"models/{layer}/{version}/metrics.json", "-"), "metrics")))
        metrics["copied_from"] = MARK
        (local / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=1), encoding="utf-8")
        for f in sorted(local.iterdir()):
            must(test("put", str(f), f"models/{layer}/{version}/", "--force"), f"Writing {layer}/{version}/{f.name}")
        since = prod_reg.get(layer, {}).get("since") if layer == "general" else None
        test_reg[layer] = {"active": version, "since": since or metrics.get("created_at"), "copied_from": MARK}
        print(f"Copied {layer}/{version} ({weights})")

    reg_file = work / "registry.json"
    reg_file.write_text(json.dumps(test_reg, ensure_ascii=False, indent=1), encoding="utf-8")
    must(test("put", str(reg_file), "models/registry.json", "--force"), "Writing test registry")
    marker = work / "copied_from_production.json"
    marker.write_text(json.dumps({"general": general_v, "segmentation": LINE_FINDER_VERSION,
                                  "from": MARK}, indent=1), encoding="utf-8")
    must(test("put", str(marker), "models/copied_from_production.json", "--force"), "Writing marker")
    print("Done: general", general_v, "and line finder", LINE_FINDER_VERSION, "are active in the test site.")


if __name__ == "__main__":
    main()
