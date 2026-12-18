"""Continue training (fine-tune) a recognition model with ketos.

Never overwrites: every run writes into its own new output directory.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path


def finetune(
    base_model: Path,
    train_files: list[Path],
    out_dir: Path,
    *,
    fmt: str = "path",
    eval_files: list[Path] | None = None,
    epochs: int = 3,
    min_epochs: int | None = None,
    lag: int = 3,
    batch_size: int = 8,
    accumulate: int = 1,
    threads: int = 2,
    workers: int = 0,
    device: str = "cpu",
    lrate: float | None = None,
    augment: bool = False,
    timeout: float | None = None,
) -> dict:
    """fmt 'path': line images with .gt.txt; fmt 'alto': page ALTO files.

    With min_epochs set, training stops early (after at least min_epochs) when
    validation stops improving for `lag` epochs, and runs at most `epochs`.
    With timeout set (seconds), ketos is stopped after that long; the epochs it had
    finished are still reported, so a capped run still gives timings.
    """
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"{out_dir} is not empty; a model is never overwritten")
    out_dir.mkdir(parents=True, exist_ok=True)
    # ketos runs through a wrapper that keeps BatchNorm frozen (see ketos_frozen_bn.py).
    cmd = [
        sys.executable, "-m", "maatik_engine.ketos_frozen_bn",
        "-d", device, "--threads", str(threads), "--workers", str(workers),
        "train", "-f", fmt, "-i", str(base_model), "--resize", "union",
        "-u", "NFD", "--base-dir", "R", "-N", str(epochs), "-B", str(batch_size),
        "--accumulate-grad-batches", str(accumulate), "-o", str(out_dir),
    ]
    # Earlier failures (models that read single lines badly, CER up to 97%) were the
    # BatchNorm running statistics being re-estimated from the fine-tuning batches;
    # ketos_frozen_bn keeps them fixed.
    if min_epochs is None:
        cmd += ["-q", "fixed"]
    else:
        # ppocrv6 defaults to a cosine schedule, which needs a known number of steps
        # and crashes (OverflowError) under early stopping; use a constant rate there.
        cmd += ["-q", "early", "--min-epochs", str(min_epochs), "--lag", str(lag),
                "--schedule", "constant"]
    if lrate is not None:
        cmd += ["-r", str(lrate)]
    if augment:
        cmd += ["--augment"]
    if eval_files:
        listing = out_dir / "eval_files.txt"
        listing.write_text("\n".join(str(p) for p in eval_files) + "\n", encoding="utf-8")
        cmd += ["-e", str(listing)]
    cmd += [str(p) for p in train_files]
    t0 = time.monotonic()
    env = dict(os.environ)
    pkg_root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = pkg_root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    started = time.time()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout)
        exit_code, out, err, timed_out = proc.returncode, proc.stdout, proc.stderr, False
    except subprocess.TimeoutExpired as e:
        exit_code, out, err, timed_out = None, _text(e.stdout), _text(e.stderr), True
    seconds = round(time.monotonic() - t0, 2)
    log = (out + "\n" + err)[-6000:]
    (out_dir / "ketos.log").write_text(log, encoding="utf-8")
    progress = epoch_progress(out_dir, started)
    for ckpt in out_dir.glob("*.ckpt"):
        ckpt.unlink()  # keep only exported weights
    weights = sorted(p.name for p in out_dir.glob("*.safetensors"))
    result = {
        "exit_code": exit_code,
        "timed_out": timed_out,
        "seconds": seconds,
        "max_epochs": epochs,
        "files": len(train_files),
        "weights": weights,
        "epochs": progress,
    }
    if exit_code != 0 or not weights:
        result["log_tail"] = log[-2000:]
    return result


def _text(b) -> str:
    return b.decode("utf-8", "replace") if isinstance(b, bytes) else (b or "")


def epoch_progress(out_dir: Path, started: float) -> list[dict]:
    """Epochs ketos finished, from its checkpoint_<epoch>-<val accuracy>.ckpt files,
    with the seconds from the start of training to each one."""
    out = []
    for f in out_dir.glob("checkpoint_*.ckpt"):
        m = re.match(r"checkpoint_(\d+)-([0-9.]+)\.ckpt$", f.name)
        if m:
            out.append({"epoch": int(m.group(1)) + 1, "val_accuracy": float(m.group(2)),
                        "seconds": round(f.stat().st_mtime - started, 1)})
    return sorted(out, key=lambda e: e["epoch"])


def best_weights(out_dir: Path) -> Path | None:
    """ketos names the exported model best_<score>.safetensors; take the highest."""
    best = sorted(out_dir.glob("best_*.safetensors"),
                  key=lambda p: float(p.stem.split("_", 1)[1]) if p.stem.split("_", 1)[1].replace(".", "", 1).isdigit() else -1)
    return best[-1] if best else None
