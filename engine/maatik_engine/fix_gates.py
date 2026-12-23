"""Code gates on an AI proofreader's corrections (the owner, 20.12.2026: "בא נכניס קודם את הכללים",
"גם את הכללים האלו"). A correction a gate stops is not taken: it is kept as a doubt, to be shown
to the person, never written into the text. Nothing here asks an AI.

Gates, each with the name it leaves on the doubt:
- "ai_doubt"    the proofreader itself marked the correction as doubtful;
- "ambiguous"   the words it replaces stand more than once in the line, so which one is meant is
                not known (22.12.2026: never the first one blindly);
- "big_change"  it changes more than half of the letters of the words it replaces;
- "number"      it changes a number written in letters (סי"ג, י"א, ס"ז): references stay;
- "dictionary"  it turns words that are in the approved text of this manuscript into a word
                that is not (the approved text is the brake);
- "kind_off"    its kind (letter, split, word...) broke more than a third of the approved words
                it touched on the learning pages of this manuscript;
- "engine_sure" the engine read every word it changes with a confidence at or above a threshold
                found on the learning pages;
- "engine_score" the engine's model finds the corrected line much less likely for the line image
                than the line as read, by more than a threshold found on the learning pages.
Corrections that only move a space or quote marks (review.mechanical) pass the letter gates.

A doubt from a gate in PRETICKED is shown already ticked: the person only unticks the few that are
wrong (the owner's pick, 20.12.2026, for the engine's score: on Opus at high effort it stopped 36
right corrections and 3 harmful ones). It is still a doubt: nothing goes in without the person.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Callable

from . import review

_LETTER_VALUE = {c: v for c, v in zip("אבגדהוזחטיכלמנסעפצקרשת",
                                     [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 200, 300, 400])}
_LETTER_VALUE.update({"ך": 20, "ם": 40, "ן": 50, "ף": 80, "ץ": 90})
_QUOTE = re.compile("[\"'״׳]")
# 23.12.2026, the owner ("וגם את הבדיקות"): the number and the duplicate-word gates too: on
# ליקוטי הלכות 17-21 (v1) their doubts were 5 right fixes and none that broke a word.
PRETICKED = {"engine_score", "number", "ambiguous"}


def _dist(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def inserts_words(frm: str, to: str) -> bool:
    """Does the correction only add whole words (a word written above the line, or one the engine
    missed) and keep every word it replaces as it was, in order?"""
    old, new = frm.split(), review.plain(to).split()
    if len(new) <= len(old):
        return False
    it = iter(new)
    return all(any(w == x for x in it) for w in old)


def big_change(frm: str, to: str, limit: float = 0.5, kind: str | None = None) -> bool:
    """More than half of the letters changed. Not a correction that only adds whole words of kind
    "word" (an insertion above the line: 22.12.2026), and not one that only strikes words."""
    if review.mechanical(frm, to):
        return False
    if kind == "word" and inserts_words(frm, to):
        return False
    a, b = review.letters(frm), review.letters(review.plain(to))
    return bool(a) and _dist(a, b) > limit * max(len(a), len(b))


def number_like(word: str) -> bool:
    """A number written in letters with its quote mark: one to four letters whose values do not
    rise (ק"כ, י"א, תר"ט, א'), as in סי"ג or דף ס"ז. טו/טז are numbers too."""
    if not _QUOTE.search(word):
        return False
    w = review.letters(word)
    if not 1 <= len(w) <= 4 or any(c not in _LETTER_VALUE for c in w):
        return False
    vals = [_LETTER_VALUE[c] for c in w]
    return all(a >= b for a, b in zip(vals, vals[1:])) or w in ("טו", "טז")


def touches_number(frm: str, to: str) -> bool:
    return any(number_like(t) for t in frm.split()) and review.letters(frm) != review.letters(review.plain(to))


def dictionary_brake(frm: str, to: str, vocab: set[str]) -> bool:
    """The words replaced are all in the approved text and a new word is not."""
    if not vocab or review.mechanical(frm, to):
        return False
    old = [review.letters(w) for w in frm.split()]
    new = [review.letters(w) for w in review.plain(to).split()]
    return all(w in vocab for w in old if w) and any(w and w not in vocab for w in new)


def vocabulary(texts: list[str]) -> set[str]:
    return {review.letters(w) for t in texts for w in t.split() if review.letters(w)}


def kinds_off(judged: list[dict], least: int = 5, worst: float = 1 / 3) -> list[str]:
    """Kinds of correction that broke more than `worst` of what they touched (right + harmful)."""
    out = []
    for kind in {j.get("kind") for j in judged}:
        r = sum(1 for j in judged if j.get("kind") == kind and j.get("verdict") == "right")
        h = sum(1 for j in judged if j.get("kind") == kind and j.get("verdict") == "harmful")
        if r + h >= least and h / (r + h) > worst:
            out.append(kind)
    return sorted(out)


def threshold_from(scored: list[tuple[float, str]], least: int = 5, bad_share: float = 0.5) -> float | None:
    """The lowest value v such that, of the learning corrections scoring v or more (at least
    `least` of them), at least `bad_share` broke an approved word. None when there is none, and
    the gate stays off: it is only switched on where the learning pages show it would help."""
    pts = [(s, v) for s, v in scored if v in ("right", "harmful") and not math.isnan(s)]
    values = sorted({s for s, _ in pts})
    for i, cut in enumerate(values):
        tail = [v for s, v in pts if s >= cut]
        if len(tail) < least:
            return None
        if sum(1 for v in tail if v == "harmful") / len(tail) >= bad_share:
            # a threshold that stops every learning correction stops nothing in particular
            return cut if i > 0 else None
    return None


def words_touched(line: str, frm: str) -> list[int]:
    """Indexes of the line's words that `frm` covers (frm is whole words of the line)."""
    i = review._find(line, frm)
    if i < 0:
        return []
    start = len(line[:i].split()) if line[:i].strip() else 0
    if i > 0 and not line[i - 1].isspace():
        start -= 1
    return list(range(start, start + len(frm.split())))


@dataclass
class Gates:
    vocab: set[str] = field(default_factory=set)
    kinds_off: list[str] = field(default_factory=list)
    sure_at: float | None = None             # engine word confidence at or above: no change
    score_over: float | None = None          # engine likelihood drop over this: no change
    word_conf: dict[str, list[float]] = field(default_factory=dict)   # line id -> per word
    score: Callable[[str, str], float] | None = None                    # (line id, text) -> -log p

    def why(self, fix: dict, line_text: str) -> str | None:
        frm, to = fix["from"], fix["to"]
        if fix.get("doubt"):
            return "ai_doubt"
        if fix.get("ambiguous") or (line_text and review.occurrences(line_text, frm) > 1):
            return "ambiguous"
        if big_change(frm, to, kind=fix.get("kind")):
            return "big_change"
        if touches_number(frm, to):
            return "number"
        if dictionary_brake(frm, to, self.vocab):
            return "dictionary"
        if fix.get("kind") in self.kinds_off and not review.mechanical(frm, to):
            return "kind_off"
        if self.sure_at is not None and not review.mechanical(frm, to):
            confs = self.word_conf.get(fix["line_id"]) or []
            idx = words_touched(line_text, frm)
            if idx and all(i < len(confs) and confs[i] >= self.sure_at for i in idx):
                return "engine_sure"
        if self.score_over is not None and self.score is not None:
            after = review.replace_once(line_text, frm, review.plain(to))
            if after is not None:
                d = self.score(fix["line_id"], after) - self.score(fix["line_id"], line_text)
                if d > self.score_over:
                    return "engine_score"
        return None

    def split(self, fixes: list[dict], line_text: dict[str, str]) -> tuple[list[dict], list[dict]]:
        """(taken, held as doubts with the gate's name)."""
        keep, held = [], []
        for f in fixes:
            g = self.why(f, line_text.get(f["line_id"], ""))
            if g:
                held.append({**f, "gate": g, "preticked": g in PRETICKED})
            else:
                keep.append(f)
        return keep, held


def min_word_conf(line_text: str, frm: str, confs: list[float]) -> float:
    idx = words_touched(line_text, frm)
    vals = [confs[i] for i in idx if i < len(confs)]
    return min(vals) if vals else float("nan")
