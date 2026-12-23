"""How many lines of each page a shared model would learn from, kept ready.

The models screen counted them by reading every page of every permitted manuscript, again for each
model, while the API answers one request at a time: about 40 seconds in which every other screen
waited too (23.12.2026, STATUS.md). The count is the one training itself uses (pagejson.training_page);
only a page that changed is read again. Deleting the file loses nothing.

Works on top of the page index (page_index.py), which already knows each page file's size and time."""

from __future__ import annotations

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .page_index import CHUNK, READERS, PageIndex
from .pagejson import training_page


def _rules() -> str:
    here = Path(__file__).parent
    return hashlib.sha256(b"".join((here / n).read_bytes() for n in ("train_lines.py", "pagejson.py", "textmarks.py"))
                          ).hexdigest()[:16]


RULES = _rules()


class TrainLines:
    def __init__(self, path: Path, pages: PageIndex):
        self.path = path
        self.pages = pages
        self.known: dict[str, list] | None = None  # {"<slug>/<nnnn>": [size, seconds, lines]}
        self.changed = False

    def _load(self) -> dict[str, list]:
        if self.known is None:
            self.known = {}
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                if d.get("rules") == RULES:
                    self.known = d["pages"]
            except (OSError, ValueError, KeyError, AttributeError):
                pass  # none yet, or unreadable: made again
        return self.known

    def count(self, slug: str, pages_dir: Path, skip: set[int], deadline: float | None = None) -> int:
        """Lines of the manuscript a model would learn from, without the pages in `skip`. Past the
        deadline (time.monotonic) pages not counted yet give their approved lines, which may be a
        few more; without a deadline the number is exact."""
        known = self._load()
        total = 0
        todo: list[tuple[int, list | None, int]] = []
        for n, s in self.pages.pages(slug, pages_dir).items():
            if n in skip or not s["approved_text"]:
                continue
            key = f"{slug}/{n:04d}"
            sig = (self.pages.entries or {}).get(key, {}).get("sig")
            e = known.get(key)
            if sig and e and e[:2] == sig:
                total += e[2]
            else:
                todo.append((n, sig, s["approved_text"]))
        if todo:
            with ThreadPoolExecutor(READERS) as pool:
                for i in range(0, len(todo), CHUNK):
                    if deadline is not None and time.monotonic() > deadline:
                        return total + sum(about for *_, about in todo[i:])
                    part = todo[i:i + CHUNK]
                    texts = pool.map(lambda t: (pages_dir / f"{t[0]:04d}.json").read_bytes(), part)
                    for (n, sig, _), text in zip(part, texts):
                        lines = len(training_page(json.loads(text))["lines"])
                        total += lines
                        if sig:  # not one saved this moment: it could be saved again within the same second
                            known[f"{slug}/{n:04d}"] = [*sig, lines]
                            self.changed = True
        return total

    def save(self) -> bool:
        """Write it if it changed (the caller commits the volume)."""
        if not self.changed:
            return False
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"rules": RULES, "pages": self._load()}), encoding="utf-8")
        tmp.replace(self.path)
        self.changed = False
        return True
