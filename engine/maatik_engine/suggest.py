"""Readings to offer for a word the engine was unsure of (the doubt marks, doubt.py).

For such a word: the word forms of the lexicon (Sefaria, and the manuscript's own approved
lines) within two letters of what the engine read, letters that look alike in Hebrew
handwriting counting as half a change; ranked by how well each fits its place (BEREL, the
rabbinic-Hebrew language model, with the line before, its line and the line after) and how
common it is. Nothing is changed: the editor shows them, the person chooses (CLAUDE.md rule 3:
only for words the engine marked, the engine's reading is kept, every change can be undone).
"""
from __future__ import annotations

import math
from collections import defaultdict

# Letters a hand often makes alike (and the engine confuses).
LOOKALIKE = {frozenset(p) for p in [
    ("ד", "ר"), ("ה", "ח"), ("ה", "ת"), ("ח", "ת"), ("ו", "י"), ("ו", "ז"), ("ו", "ן"), ("י", "ז"),
    ("ב", "כ"), ("כ", "נ"), ("ג", "נ"), ("ס", "ם"), ("ט", "ס"), ("ט", "מ"), ("ע", "צ"), ("ש", "ע"),
    ("ך", "ר"), ("ך", "ד"), ("ן", "ז"), ("ף", "ץ"), ("ם", "ס"),
]}


def letter_distance(a: str, b: str) -> float:
    """Edit distance, a change between look-alike letters counting 0.5."""
    prev = [float(j) for j in range(len(b) + 1)]
    for i, ca in enumerate(a, 1):
        cur = [float(i)] + [0.0] * len(b)
        for j, cb in enumerate(b, 1):
            sub = 0.0 if ca == cb else (0.5 if frozenset((ca, cb)) in LOOKALIKE else 1.0)
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + sub)
        prev = cur
    return prev[-1]


class LexiconIndex:
    """The lexicon's forms by length, to find the ones near a word quickly."""

    def __init__(self, counts: dict[str, int], *, min_count: int = 2, max_forms: int = 400_000):
        top = sorted(((c, w) for w, c in counts.items() if c >= min_count), reverse=True)[:max_forms]
        self.counts = {w: c for c, w in top}
        self.by_len: dict[int, list[str]] = defaultdict(list)
        for _, w in top:
            self.by_len[len(w)].append(w)

    def near(self, word: str, *, max_letters: int = 2, limit: int = 40) -> list[tuple[str, int]]:
        """(form, count) of the forms at most `max_letters` changes from `word`."""
        from rapidfuzz import process
        from rapidfuzz.distance import Levenshtein

        out: dict[str, int] = {}
        for n in range(max(1, len(word) - max_letters), len(word) + max_letters + 1):
            bucket = self.by_len.get(n)
            if not bucket:
                continue
            for w, _, _ in process.extract(word, bucket, scorer=Levenshtein.distance, score_cutoff=max_letters,
                                           limit=limit):
                out[w] = self.counts[w]
        return sorted(out.items(), key=lambda x: -x[1])[:limit]


def candidates(word: str, index: LexiconIndex, own: dict[str, int] | None = None, *,
               limit: int = 20) -> list[tuple[str, int, float]]:
    """(form, count, letter distance) of the readings to weigh for `word`, the engine's own
    reading among them. `own`: forms of the manuscript's approved lines (names, its spellings),
    counted strongly."""
    from rapidfuzz import process
    from rapidfuzz.distance import Levenshtein

    found = dict(index.near(word))
    if own:
        for w, _, _ in process.extract(word, list(own), scorer=Levenshtein.distance, score_cutoff=2, limit=20):
            found[w] = found.get(w, 0) + 100 * own[w]
    found.setdefault(word, index.counts.get(word, 0) + 100 * (own or {}).get(word, 0))
    rows = [(w, c, letter_distance(word, w)) for w, c in found.items()]
    rows = [r for r in rows if r[2] <= 2.0]
    rows.sort(key=lambda r: (r[2], -r[1]))
    return rows[:limit]


def rank(rows: list[tuple[str, int, float]], lm: list[float], *, freq: float = 0.15,
         dist: float = 1.0) -> list[tuple[str, float]]:
    """Readings best first: the language model's log-probability, plus `freq` times the log of
    how common the form is, less `dist` per letter changed."""
    scored = [(w, l + freq * math.log1p(c) - dist * d) for (w, c, d), l in zip(rows, lm)]
    return sorted(scored, key=lambda x: -x[1])
