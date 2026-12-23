"""The run log (CLAUDE.md rule 2: every run with its duration and estimated cost).

A log is named by its old file, e.g. /data/manuscripts/<slug>/runs.jsonl. New records are not
appended to that file: each record is its own small file beside it, in runs.d/ (15.12.2026: runs
in parallel containers appended to the same file on the Modal volume, and each container's
commit overwrote the others'; in one hour of reading, 19 of dozens of recognitions and 68 doubt
runs were left, so the log showed less than half of what Modal billed). Files with different
names do not overwrite one another. read() gives the old file's lines and the new records
together, oldest first."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .kept_files import KeptFiles


def records_dir(log: Path) -> Path:
    return log.parent / "runs.d" if log.name == "runs.jsonl" else log.parent / (log.stem + ".d")


def write(log: Path, record: dict) -> Path:
    """One record as its own file; the name starts with the time, so names sort by time."""
    d = records_dir(log)
    d.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = d / f"{stamp}-{uuid.uuid4().hex[:8]}.json"
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    return path


def read(log: Path, kept: KeptFiles | None = None) -> list[dict]:
    """The old file's records, then the new ones by time. Lines or files that are not JSON are
    skipped. With `kept`, only records not seen before are opened."""
    out: list[dict] = []
    try:
        for line in log.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        pass
    d = records_dir(log)
    if d.is_dir() and kept:
        # Copies: some readers add to a record.
        out += [dict(r) for r in kept.read(sorted(d.glob("*.json")), json.loads) if isinstance(r, dict)]
    elif d.is_dir():
        for f in sorted(d.glob("*.json")):
            try:
                out.append(json.loads(f.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
    return out


def as_jsonl(log: Path) -> str:
    """The whole log as JSON lines (what the old file held), for reading or keeping a copy."""
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in read(log))
