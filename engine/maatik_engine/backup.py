"""Backups of the volume (the owner, 16.12.2026: "back up everything to my Drive, every week").

The data is split into parts, so a weekly run uploads only what changed: one part per manuscript
(its pages, models, training files, transcriptions, reports, logs) and one "system" part (users,
invites, the shared models, the dictionary and lexicons, the activity and assistant logs, deleted
pages). Left out: the scan images (the owner keeps them, and the National Library has them: "the
scans themselves need no backup", 16.12.2026), training checkpoints, and experiments, checks and
feasibility runs, which are measurements that can be run again.

parts() lists the parts with a stamp that changes when any file in them changes (path, size and
modification time), and write_tar() writes one part as a gzip tar."""

from __future__ import annotations

import hashlib
import tarfile
from pathlib import Path

SKIP_TOP = {"experiments", "checks", "feasibility", "manuscripts"}
SKIP_SUFFIX = {".ckpt", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".pdf"}


def _files(root: Path, name: str) -> list[Path]:
    if name != "system" and "/" not in name and not name.startswith(".") and (root / "manuscripts" / name).is_dir():
        base = [root / "manuscripts" / name]
    elif name == "system":
        base = [p for p in root.iterdir() if p.name not in SKIP_TOP]
    else:
        raise ValueError("no such part")
    out = []
    for b in base:
        if b.is_file() and b.suffix.lower() not in SKIP_SUFFIX:
            out.append(b)
        elif b.is_dir():
            out += [f for f in b.rglob("*") if f.is_file() and f.suffix.lower() not in SKIP_SUFFIX]
    return sorted(out)


def parts(root: Path) -> list[dict]:
    names = ["system"] + sorted(d.name for d in (root / "manuscripts").iterdir() if d.is_dir())
    out = []
    for n in names:
        try:
            files = _files(root, n)
        except ValueError:
            continue
        h = hashlib.sha1()
        total = 0
        for f in files:
            st = f.stat()
            total += st.st_size
            h.update(f"{f.relative_to(root)}|{st.st_size}|{int(st.st_mtime)}\n".encode())
        out.append({"name": n, "files": len(files), "bytes": total, "stamp": h.hexdigest()[:16]})
    return out


def write_tar(root: Path, name: str, dest: Path) -> int:
    """The part as a gzip tar at dest, paths relative to the volume's root. Returns its size."""
    files = _files(root, name)
    with tarfile.open(dest, "w:gz", compresslevel=6) as tar:
        for f in files:
            tar.add(f, arcname=str(f.relative_to(root)), recursive=False)
    return dest.stat().st_size
