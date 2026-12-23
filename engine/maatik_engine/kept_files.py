"""What many small files say, kept together in one file.

The activity log is one file for every start of the API, and the run logs are one file for every run
(so that containers never overwrite one another). Each is quick to read, but there are hundreds and
more, on network storage: the statistics opened them all, one after another, for 13 to 60 seconds,
while every other screen waited (23.12.2026, STATUS.md). Here only a file that is new or changed is
opened. The small files stay the source of truth: deleting the kept file loses nothing."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

READERS = 16
# A file changed this lately may still be written to: used, and kept only in memory.
SETTLED_SECONDS = 3600.0
# The kept file is written again only for this many new files: it is the larger one.
WORTH_SAVING = 20


class KeptFiles:
    def __init__(self, path: Path, root: Path):
        self.path = path
        self.root = root
        self.known: dict[str, list] | None = None  # {"path under root": [size, seconds, value]}
        self.new = 0

    def _load(self) -> dict[str, list]:
        if self.known is None:
            try:
                self.known = json.loads(self.path.read_text(encoding="utf-8"))["files"]
            except (OSError, ValueError, KeyError, TypeError):
                self.known = {}  # none yet, or unreadable: made again
        return self.known

    def read(self, files: Iterable[Path], parse: Callable[[str], object]) -> list:
        """parse(text) of each file, in the order given; a file that cannot be read gives None.
        `parse` must always be the same for the same file, and give what JSON can hold."""
        known, todo, out = self._load(), [], []
        for f in files:
            key = f.relative_to(self.root).as_posix()
            out.append(key)
            try:
                st = os.stat(f)
            except OSError:
                known.pop(key, None)
                continue
            e = known.get(key)
            if not e or e[0] != st.st_size or e[1] != int(st.st_mtime):
                todo.append((f, key, st))

        def one(t):
            try:
                return parse(t[0].read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None

        if todo:
            with ThreadPoolExecutor(READERS) as pool:
                for (_, key, st), value in zip(todo, pool.map(one, todo)):
                    known[key] = [st.st_size, int(st.st_mtime), value]
                    self.new += time.time() - st.st_mtime > SETTLED_SECONDS
        return [known[k][2] if k in known else None for k in out]

    def save(self) -> bool:
        """Write it if enough was added (the caller commits the volume)."""
        if self.new < WORTH_SAVING:
            return False
        old = {k: e for k, e in self._load().items() if time.time() - e[1] > SETTLED_SECONDS}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"files": old}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)
        self.new = 0
        return True
