"""What the lists of pages show for each page (lines, approved, does the split look right), kept
ready instead of being worked out from the page JSON at every visit.

The page JSON stays the only source of truth. An entry holds the size and time of the file it was
made from, and is made again when they differ, so nothing that writes a page has to know about
this index. The index is a cache: deleting it loses nothing.

Measured 22.12.2026 on 76 manuscripts and 848 pages: the home page read and compared every page of
the library at each visit, for 49 seconds and more (STATUS.md)."""

from __future__ import annotations

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .pagejson import poor_lines
from .placement import page_report

PAGE = "[0-9][0-9][0-9][0-9]"
# A page saved this moment could be saved again within the same second, with the same size: its
# entry is used but not kept.
SETTLED_SECONDS = 3.0
# The files are on network storage: read a few together (first reading of a file is slow there).
READERS = 8
CHUNK = 16


def _rules() -> str:
    """Changes when the code that makes the entries changes, so old entries are not used."""
    here = Path(__file__).parent
    return hashlib.sha256(b"".join((here / n).read_bytes() for n in ("page_index.py", "pagejson.py", "placement.py"))
                          ).hexdigest()[:16]


RULES = _rules()


def summary(page: dict | None) -> dict:
    """What a list of pages shows for one page (None: not recognised yet)."""
    lines = page["lines"] if page else []
    return {"poor_lines": poor_lines(page) if page else False,
            "recognized": page is not None, "lines": len(lines),
            "approved": sum(l["status"] == "approved" for l in lines),
            # Approved lines with text: what a training learns from.
            "approved_text": sum(l["status"] == "approved" and l["text"].strip() != "" for l in lines),
            # Lines whose text looks like another line's; "off": the split slipped.
            "placement": page_report(page) if page else None,
            "revision": page["revision"] if page else None}


class PageIndex:
    def __init__(self, path: Path):
        self.path = path
        self.entries: dict[str, dict] | None = None  # {"<slug>/<nnnn>": {"sig": [size, seconds], "is": summary}}
        self.changed = False

    def _load(self) -> dict[str, dict]:
        if self.entries is None:
            self.entries = {}
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                if d.get("rules") == RULES:
                    self.entries = d["pages"]
            except (OSError, ValueError, KeyError, AttributeError):
                pass  # none yet, or unreadable: made again
        return self.entries

    def pages(self, slug: str, pages_dir: Path, deadline: float | None = None) -> dict[int, dict] | None:
        """{page number: summary} of every page with a scan, in order. None when the deadline
        (time.monotonic) passed before all were ready; what was made is kept for the next time."""
        known = self._load()
        names = {f.name for f in pages_dir.iterdir()} if pages_dir.exists() else set()
        scans = sorted(f.stem for f in pages_dir.glob(PAGE + ".jpg"))
        out: dict[int, dict] = {}
        todo: list[tuple[str, list[int]]] = []
        for stem in scans:
            if f"{stem}.json" not in names:
                out[int(stem)] = summary(None)
                continue
            st = (pages_dir / f"{stem}.json").stat()
            sig = [st.st_size, int(st.st_mtime)]
            e = known.get(f"{slug}/{stem}")
            if e and e["sig"] == sig:
                out[int(stem)] = e["is"]
            else:
                todo.append((stem, sig))
        if todo:
            with ThreadPoolExecutor(READERS) as pool:
                for i in range(0, len(todo), CHUNK):
                    if deadline is not None and time.monotonic() > deadline:
                        return None
                    part = todo[i:i + CHUNK]
                    texts = pool.map(lambda t: (pages_dir / f"{t[0]}.json").read_bytes(), part)
                    for (stem, sig), text in zip(part, texts):
                        s = summary(json.loads(text))
                        out[int(stem)] = s
                        if time.time() - sig[1] > SETTLED_SECONDS:
                            known[f"{slug}/{stem}"] = {"sig": sig, "is": s}
                            self.changed = True
        return dict(sorted(out.items()))

    def save(self, slugs: set[str] | None = None) -> bool:
        """Write the index if it changed (the caller commits the volume). With `slugs`, entries of
        manuscripts that are gone are dropped."""
        if not self.changed:
            return False
        e = self._load()
        if slugs is not None:
            self.entries = e = {k: v for k, v in e.items() if k.split("/")[0] in slugs}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"rules": RULES, "pages": e}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)
        self.changed = False
        return True


def progress(pages: dict[int, dict]) -> dict:
    """What a manuscript's card on the home page shows."""
    return {"first": min(pages, default=None),
            "lines": sum(p["lines"] for p in pages.values()),
            "approved": sum(p["approved"] for p in pages.values()),
            "recognized": sum(p["recognized"] for p in pages.values()),
            # Pages where the split of the transcription has slipped (several lines with another line's text).
            "off_pages": [n for n, p in pages.items() if (p["placement"] or {}).get("off")]}
