"""Words the engine read without the space between them ("ארבעמאות" for "ארבע מאות").

The recognition model writes the space between words as one more letter, and where a hand
leaves little room between two words it often leaves the space out. The doubt marks (doubt.py)
did not catch such a word when the joined form happens to be in the lexicon ("ארבעמאות" is
printed that way in some books), and the readings offered (suggest.py) were single words near
the joined one, never the two words.

Here: the ways to cut a word into two forms of the lexicon (each at least two letters, the
first one given its final letter, quote signs of abbreviations allowed: "לפך" can be "לפ"ק"
when a letter may change). The language model (BEREL) then weighs the two words against the
joined one in the line (doubt.candidate_scores). The thresholds are measured
(engine/scripts/joined_experiment.py). Nothing is changed by itself: a split is only offered.
"""
from __future__ import annotations

from collections import defaultdict

# Measured on the approved lines of 13 manuscripts, 13.12.2026 (engine/scripts/joined_experiment.py,
# STATUS.md): of 181 joined words nothing marked, 40 get marked; of 23,317 words the engine read
# right, about 32 (0.14%) get marked for nothing.
JOINED = {
    "part_min_count": 20,     # each of the two words at least this common in the lexicon
    "joined_max_count": 50,   # a joined form more common than this is left alone, unless marked
    "mark_margin": 4.0,       # the model's preference for the two words, to mark the word
    "offer_margin": 4.0,      # for a word marked anyway: to offer the two words (first)
}

# Two-letter words that stand alone; a two-letter part must be one of these (otherwise "ובשברים"
# is offered as "וב שברים": prefixes are two-letter forms too). LEFT_NOT: not as the first word,
# they are mostly two prefixes ("להירבה" is not "לה ירבה").
SHORT_WORDS = {"של", "על", "כי", "לא", "כל", "מה", "אל", "זה", "הם", "הן", "גם", "אם", "כן", "יש", "לו",
               "לה", "בו", "בה", "רע", "די", "כד", "לי", "עד", "אך", "את", "או", "מי", "זו", "לך", "בי",
               "פה", "שם", "אז", "נא", "מן", "דע", "חי", "בן", "בת", "אב", "אח", "יד", "דם", "עם", "רב"}
LEFT_NOT = {"לה", "בה", "לך", "לי", "בי", "בו", "לו", "מה"}


def abbreviation(w: str) -> bool:
    return any(c in "\"'" for c in w)


def good_part(w: str, first: bool) -> bool:
    """A part a split may have: a whole word (two letters only for the short words), or an
    abbreviation of three letters or more with gershayim (לפ"ק, not ע"ש or וכ')."""
    if abbreviation(w):
        return '"' in w and letters(w) >= 3
    if letters(w) == 2:
        return w in SHORT_WORDS and not (first and w in LEFT_NOT)
    return True

FINAL = {"כ": "ך", "מ": "ם", "נ": "ן", "פ": "ף", "צ": "ץ"}
MEDIAL = {v: k for k, v in FINAL.items()}
LETTERS = set("אבגדהוזחטיכךלמםנןסעפףצץקרשת")


def plain(w: str) -> str:
    """The key a form is looked up by: no quote signs, no final letters."""
    return "".join(MEDIAL.get(c, c) for c in w if c in LETTERS)


def with_final(w: str) -> str:
    """The word written as a word ends: its last letter final, the ones before it not."""
    if not w:
        return w
    body = "".join(MEDIAL.get(c, c) for c in w[:-1])
    return body + FINAL.get(w[-1], w[-1])


def letters(w: str) -> int:
    return sum(c in LETTERS for c in w)


class SplitIndex:
    """The lexicon's forms by their plain key (the most common spelling of each), and, for the
    near look-up, by every key with one letter left out."""

    def __init__(self, counts: dict[str, int], *, min_count: int = 20, near: bool = True):
        self.min_count = min_count
        best: dict[str, tuple[int, str]] = {}
        words: dict[str, tuple[int, str]] = {}
        for w, c in counts.items():
            if c < min_count or letters(w) < 2:
                continue
            k = plain(w)
            if k not in best or c > best[k][0]:
                best[k] = (c, w)
            if letters(w) == len(w) and (k not in words or c > words[k][0]):
                words[k] = (c, w)
        self.forms = {k: (w, c) for k, (c, w) in best.items()}
        # Whole words only (no abbreviations, no quote signs): for marking a word unasked.
        self.words = {k: (w, c) for k, (c, w) in words.items()}
        self.counts = counts
        self.deletes: dict[str, list[str]] | None = None
        if near:
            self.deletes = defaultdict(list)
            for k in self.forms:
                if len(k) >= 3:
                    for i in range(len(k)):
                        self.deletes[k[:i] + k[i + 1:]].append(k)

    def exact(self, part: str, abbrev: bool = True) -> tuple[str, int] | None:
        return (self.forms if abbrev else self.words).get(plain(part))

    def near(self, part: str) -> tuple[str, int, float] | None:
        """The most common form one letter from `part` (a look-alike letter counting half), for
        parts of three letters or more; (form, count, distance)."""
        from .suggest import letter_distance

        k = plain(part)
        if len(k) < 3 or self.deletes is None:
            return None
        keys = set(self.deletes.get(k, ()))
        for i in range(len(k)):
            d = k[:i] + k[i + 1:]
            if d in self.forms:
                keys.add(d)
            keys.update(self.deletes.get(d, ()))
        best = None
        for key in keys:
            dist = letter_distance(k, key)
            if dist > 1.0:
                continue
            w, c = self.forms[key]
            if best is None or (dist, -c) < (best[2], -best[1]):
                best = (w, c, dist)
        return best


def splits(word: str, index: SplitIndex, *, near: bool = False, abbrev: bool = True,
           limit: int = 3) -> list[tuple[str, int, float]]:
    """("first second", the smaller count of the two, letters changed) for the ways to cut
    `word` into two forms of the lexicon, the commonest first. Each part has at least two
    letters. near=True: each part may also be one letter from a form (abbreviations included),
    one part only. abbrev=False: whole words only, the word itself without quote signs."""
    if not abbrev and any(c in "\"'" for c in word):
        return []
    w = "".join(c for c in word if c in LETTERS or c in "\"'")
    out: dict[str, tuple[int, float]] = {}
    pos = [i for i, c in enumerate(w) if c in LETTERS]
    for cut in range(2, len(pos) - 1):
        a, b = w[:pos[cut]], w[pos[cut]:]
        if letters(a) < 2 or letters(b) < 2:
            continue
        if letters(a) == 2 and (with_final(a) not in SHORT_WORDS or with_final(a) in LEFT_NOT):
            continue
        if letters(b) == 2 and b not in SHORT_WORDS:
            continue
        ea, eb = index.exact(with_final(a), abbrev), index.exact(b, abbrev)
        found = []
        if ea and eb:
            found.append((ea[0], eb[0], min(ea[1], eb[1]), 0.0))
        elif near and abbrev:
            na = ea and (ea[0], ea[1], 0.0) or index.near(with_final(a))
            nb = eb and (eb[0], eb[1], 0.0) or index.near(b)
            if na and nb and na[2] + nb[2] <= 1.0:
                found.append((na[0], nb[0], min(na[1], nb[1]), na[2] + nb[2]))
        for x, y, c, d in found:
            if not (good_part(x, True) and good_part(y, False)):
                continue
            text = f"{x} {y}"
            if text not in out or (d, -c) < (out[text][1], -out[text][0]):
                out[text] = (c, d)
    rows = [(t, c, d) for t, (c, d) in out.items()]
    rows.sort(key=lambda r: (r[2], -r[1]))
    return rows[:limit]


def align_joins(hyp: list[str], ref: list[str]) -> list[tuple[str, tuple[str, ...]]]:
    """For measurement: each word of hyp (the engine) with what it stands for in ref (approved):
    ("same"|"sub", (word,)), ("joined", (w1, w2)) when it reads as two approved words, or
    ("extra", ()) when nothing. Joined: the two words without the space are at most a letter
    or two (one in short words) from what the engine read, final letters not counting."""
    from .suggest import letter_distance

    n, m = len(hyp), len(ref)
    INF = float("inf")
    d = [[INF] * (m + 1) for _ in range(n + 1)]
    back: list[list[tuple | None]] = [[None] * (m + 1) for _ in range(n + 1)]
    d[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            if d[i][j] == INF:
                continue
            here = d[i][j]
            steps = []
            if i < n and j < m:
                steps.append((i + 1, j + 1, 0.0 if hyp[i] == ref[j] else 1.0, "same" if hyp[i] == ref[j] else "sub"))
            if i < n and j + 1 < m:
                h, joined = plain(hyp[i]), plain(ref[j] + ref[j + 1])
                dist = letter_distance(h, joined)
                if dist <= (1.0 if len(joined) < 7 else 2.0):
                    steps.append((i + 1, j + 2, 0.9 + 0.3 * dist, "joined"))
            if i < n:
                steps.append((i + 1, j, 1.0, "extra"))
            if j < m:
                steps.append((i, j + 1, 1.0, "missing"))
            for ni, nj, cost, op in steps:
                if here + cost < d[ni][nj]:
                    d[ni][nj] = here + cost
                    back[ni][nj] = (i, j, op)
    out: list[tuple[str, tuple[str, ...]]] = [("extra", ())] * n
    i, j = n, m
    while (i, j) != (0, 0):
        pi, pj, op = back[i][j]
        if op in ("same", "sub"):
            out[pi] = (op, (ref[pj],))
        elif op == "joined":
            out[pi] = ("joined", (ref[pj], ref[pj + 1]))
        i, j = pi, pj
    return out
