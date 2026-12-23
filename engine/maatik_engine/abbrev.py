"""Abbreviation marks against the manuscript's own approved text (the owner, 23.12.2026: after the
analysis of what is left after the AI check, where a missing or extra ׳/״ was the largest kind:
30 of 127 wrong words on ליקוטי הלכות 17-21, 19 of them unmarked). No AI.

The approved text of a manuscript says how its writer marks its abbreviations: ז״ל, מוהר״ר, ר׳.
A word read with the same letters and without a mark, where this manuscript almost always marks
them, is offered as a doubt with the marked form; a word read with a mark whose letters this
manuscript almost always writes plain, likewise without it; and a mark in another place than the
manuscript ever puts it, with its usual place. ׳ and ״ count as one sign (the owner, 22.12.2026),
so a geresh against gershayim is never offered. Each offer is a doubt (gate "abbreviation"):
nothing goes in by itself.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict

_MARK = "׳״'\"“”‘’"
_ONE = str.maketrans({c: "״" for c in _MARK})
_TOKEN = re.compile(r"^[א-ת" + _MARK + r"]+$")
EDGE = re.compile(r"^[.,:;!?()\[\]]+|[.,:;!?()\[\]]+$")
# how much more often one way must be seen than the other, and at least how often
RATIO, LEAST = 3, 2


def _norm(w: str) -> str:
    return unicodedata.normalize("NFC", w).translate(_ONE)


def _letters(w: str) -> str:
    return "".join(c for c in w if "א" <= c <= "ת")


def _marked(w: str) -> bool:
    return any(c in _MARK for c in w)


class Index:
    """How the approved text writes each run of letters: marked forms and plain words, counted."""

    def __init__(self, texts: list[str] = ()):
        self.marked: dict[str, Counter] = defaultdict(Counter)
        self.plain: Counter = Counter()
        for t in texts:
            self.add(t)

    def add(self, text: str) -> None:
        for raw in (text or "").split():
            w = _norm(EDGE.sub("", raw))
            if not _TOKEN.match(w or "x") or not w:
                continue
            key = _letters(w)
            if not key:
                continue
            if _marked(w):
                self.marked[key][w] += 1
            else:
                self.plain[key] += 1

    def offer(self, word: str) -> str | None:
        """The form this manuscript writes these letters in, when it is clearly not `word`'s."""
        w = _norm(EDGE.sub("", word))
        if not w or not _TOKEN.match(w):
            return None
        key = _letters(w)
        if len(key) < 1:
            return None
        forms = self.marked.get(key) or Counter()
        n_marked, n_plain = sum(forms.values()), self.plain.get(key, 0)
        if not _marked(w):
            if n_marked >= LEAST and n_plain * RATIO < n_marked:
                return forms.most_common(1)[0][0]
            return None
        if n_plain >= LEAST and n_marked * RATIO < n_plain:
            return key
        best, n = forms.most_common(1)[0] if forms else (None, 0)
        # the mark in a place this manuscript never puts it, where it has a usual place
        if best and w not in forms and n >= LEAST and n * 1.0 >= RATIO * max(1, n_plain):
            return best
        return None


def fixes(line_id: str, text: str, index: Index, skip: set[int] | None = None) -> list[dict]:
    """Doubts for the words of a line whose abbreviation mark differs from the manuscript's usual
    one. skip: indexes of the line's words that an AI correction already covers."""
    out = []
    words = (text or "").split()
    seen: Counter = Counter(words)
    for i, raw in enumerate(words):
        if skip and i in skip:
            continue
        core = EDGE.sub("", raw)
        to = index.offer(core)
        if not to:
            continue
        new = raw.replace(core, to, 1)
        if _norm(new) == _norm(raw):
            continue
        fix = {"line_id": line_id, "from": raw, "to": new, "kind": "quotes",
               "why": "סימן ראשי התיבות כמו בשאר כתב היד", "mechanical": True, "doubt": True, "gate": "abbreviation"}
        if seen[raw] > 1:
            fix["ambiguous"] = True
        out.append(fix)
    return out


def covered(text: str, frms: list[str]) -> set[int]:
    """Indexes of the line's words that any of these corrections' `from` covers."""
    from .fix_gates import words_touched

    out: set[int] = set()
    for f in frms:
        out.update(words_touched(text, f))
    return out
