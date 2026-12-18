"""The words of approved lines, as dictionary words (Moti's ask, 15.12.2026; Uriel: "לפתוח",
16.12.2026). A word the person approved in a line is not marked as doubtful any more, on every
page of every manuscript, like a word added with "הוסף למילון".

The index (/data/lexicon/approved-words.json) keeps, for each page, the forms of its approved
lines, so it is always rebuilt from the page itself: saving a page replaces that page's entry,
and taking a line's approval back (or deleting the page) takes its words out again, unless
another approved line still has them. A word the person takes out on the dictionary page stays
out ("removed") until it is added by hand again.

    {"pages": {"<slug>/<page>": ["form", ...]}, "removed": {"form": {"at": ..., "by": ...}},
     "built_at": ...}

Only words the lexicon hardly knows are kept (modal_app.APPROVED_RULE): measured 16.12.2026
(scripts/approved_dict_experiment.py) on 4,533 approved lines, putting every approved word in hid
2,860 real misreadings to take away 1,085 false marks; words the lexicons have 49 times or less
took away 139 false marks and hid 9 misreadings when kept to their own manuscript.
"""

from __future__ import annotations

from collections import Counter
from typing import Callable, Iterable

from .doubt import valid_user_word
from .metrics import normalize

# Lines whose text is not the author's running text: not dictionary words.
SKIP_REGIONS = ("decoration", "signature", "folio", "catchword")


def page_key(slug: str, page: int) -> str:
    return f"{slug}/{int(page):04d}"


def page_forms(page: dict | None, keep: Callable[[str], bool] | None = None) -> list[str]:
    """The dictionary forms of the words of a page's approved lines, sorted, each once."""
    out = set()
    for l in (page or {}).get("lines", []):
        if l.get("status") != "approved" or l.get("region") in SKIP_REGIONS:
            continue
        for w in normalize(l.get("text") or "").split(" "):
            f = valid_user_word(w) if w else None
            if f and (keep is None or keep(f)):
                out.add(f)
    return sorted(out)


def empty() -> dict:
    return {"pages": {}, "removed": {}}


def set_page(index: dict, slug: str, page: int, forms: Iterable[str]) -> dict:
    """The index with this page's entry replaced (dropped when it has no words)."""
    pages = dict(index.get("pages", {}))
    forms = sorted(set(forms))
    k = page_key(slug, page)
    if forms:
        pages[k] = forms
    else:
        pages.pop(k, None)
    return {**index, "pages": pages}


def drop_manuscript(index: dict, slug: str) -> dict:
    pre = f"{slug}/"
    return {**index, "pages": {k: v for k, v in index.get("pages", {}).items() if not k.startswith(pre)}}


def counts(index: dict, slug: str | None = None) -> Counter:
    """{form: number of pages whose approved lines have it}, removed words left out; with
    `slug`, only that manuscript's pages."""
    removed = index.get("removed", {})
    pre = f"{slug}/" if slug else ""
    return Counter(f for k, fs in index.get("pages", {}).items() if k.startswith(pre) for f in fs if f not in removed)


def known(index: dict, slug: str | None = None) -> set[str]:
    return set(counts(index, slug))


def remove(index: dict, f: str, at: str, by: str) -> dict:
    return {**index, "removed": {**index.get("removed", {}), f: {"at": at, "by": by}}}


def unremove(index: dict, f: str) -> dict:
    removed = dict(index.get("removed", {}))
    removed.pop(f, None)
    return {**index, "removed": removed}



# ---------------------------------------------------------------- how often the lexicon knows a word
# The API's container is small (512 MB): it cannot load the lexicons (millions of forms). Their
# summed counts are kept in an SQLite file, built once on a bigger worker, and looked up a few
# words at a time.
def build_count_db(path, lexicons: list[dict[str, int]]) -> int:
    """Write {form: sum of counts} of the lexicons to an SQLite file (replaced). Returns the
    number of forms."""
    import sqlite3
    from pathlib import Path

    path = Path(path)
    total: Counter = Counter()
    for lx in lexicons:
        total.update(lx)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.execute("CREATE TABLE counts (form TEXT PRIMARY KEY, n INTEGER NOT NULL) WITHOUT ROWID")
    con.executemany("INSERT INTO counts VALUES (?, ?)", total.items())
    con.commit()
    con.close()
    tmp.replace(path)
    return len(total)


def lexicon_counts(path, forms: Iterable[str]) -> dict[str, int]:
    """How many times the lexicons have each form (0 when not at all), from the SQLite file."""
    import sqlite3
    from pathlib import Path

    forms = sorted(set(forms))
    out = {f: 0 for f in forms}
    if not forms:
        return out
    con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro&immutable=1", uri=True)
    try:
        for i in range(0, len(forms), 500):
            part = forms[i:i + 500]
            q = f"SELECT form, n FROM counts WHERE form IN ({','.join('?' * len(part))})"
            out.update(dict(con.execute(q, part).fetchall()))
    finally:
        con.close()
    return out
