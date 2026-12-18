"""Where the model goes wrong: a report from the test pages (rule 6: never trained on).

The model reads each approved line of the test pages again, inside the line's own outline,
and its reading is compared with the approved text. The report holds:
- the overall score and the score per page;
- which letters it confuses with which (the approved letter, what it read, how often);
- letters it leaves out and letters it adds;
- the words it gets wrong most often;
- every line, worst first, with the differences marked.

Comparison uses the same normalisation as metrics.py (NFC, single spaces), and nothing else.
"""
from __future__ import annotations

from collections import Counter, defaultdict

from .metrics import normalize, score

TOP = 40
MAX_LINES = 400


def char_ops(hyp: str, ref: str) -> list[tuple[str, str, str]]:
    """Edit operations turning ref into hyp, one character at a time, in order:
    ("same"|"sub"|"del"|"ins", ref_char, hyp_char). "del": the model left out a letter
    of the approved text; "ins": the model read a letter that is not there."""
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]))
    ops = []
    i, j = n, m
    while i or j:
        if i and j and d[i][j] == d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            ops.append(("same" if ref[i - 1] == hyp[j - 1] else "sub", ref[i - 1], hyp[j - 1]))
            i, j = i - 1, j - 1
        elif i and d[i][j] == d[i - 1][j] + 1:
            ops.append(("del", ref[i - 1], ""))
            i -= 1
        else:
            ops.append(("ins", "", hyp[j - 1]))
            j -= 1
    return ops[::-1]


def diff_segments(hyp: str, ref: str) -> list[dict]:
    """The line as runs, for display: {"t": "same"|"diff", "ref": ..., "hyp": ...}.
    A "diff" run joins neighbouring edits, so "כהלכתן" read as "בהלכתן" is one run ב/כ."""
    out: list[dict] = []
    for op, r, h in char_ops(hyp, ref):
        kind = "same" if op == "same" else "diff"
        if out and out[-1]["t"] == kind:
            out[-1]["ref"] += r
            out[-1]["hyp"] += h
        else:
            out.append({"t": kind, "ref": r, "hyp": h})
    return out


def _word_pairs(hyp: str, ref: str) -> list[tuple[str, str]]:
    """(approved word, what the model read) for every approved word it got wrong.
    Word sequences are aligned like letters; a missed word pairs with ""."""
    rw, hw = ref.split(" ") if ref else [], hyp.split(" ") if hyp else []
    n, m = len(rw), len(hw)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (rw[i - 1] != hw[j - 1]))
    out = []
    i, j = n, m
    while i:
        if i and j and d[i][j] == d[i - 1][j - 1] + (rw[i - 1] != hw[j - 1]):
            if rw[i - 1] != hw[j - 1]:
                out.append((rw[i - 1], hw[j - 1]))
            i, j = i - 1, j - 1
        elif i and (not j or d[i][j] == d[i - 1][j] + 1):
            out.append((rw[i - 1], ""))
            i -= 1
        else:
            j -= 1
    return out[::-1]


def build(rows: list[dict]) -> dict:
    """rows: {"page", "line_id", "order", "ref", "hyp"} for every approved test line."""
    subs: Counter = Counter()
    dels: Counter = Counter()
    ins: Counter = Counter()
    example: dict = {}
    words: Counter = Counter()
    word_reads: dict = defaultdict(Counter)
    by_page: dict = defaultdict(list)
    lines = []
    for row in rows:
        ref, hyp = normalize(row["ref"]), normalize(row["hyp"])
        by_page[row["page"]].append((hyp, ref))
        where = {"page": row["page"], "line_id": row["line_id"], "order": row["order"]}
        for op, r, h in char_ops(hyp, ref):
            key = None
            if op == "sub":
                subs[(r, h)] += 1
                key = ("sub", r, h)
            elif op == "del":
                dels[r] += 1
                key = ("del", r, "")
            elif op == "ins":
                ins[h] += 1
                key = ("ins", "", h)
            if key and key not in example:
                example[key] = where
        for r, h in _word_pairs(hyp, ref):
            words[r] += 1
            word_reads[r][h] += 1
        s = score([(hyp, ref)])
        errors = round(s["cer"] * s["chars"]) if s["cer"] is not None else len(hyp)
        lines.append(dict(where, ref=ref, hyp=hyp, cer=s["cer"], errors=errors,
                          segments=diff_segments(hyp, ref)))
    lines.sort(key=lambda l: (-(l["errors"]), -(l["cer"] or 0), l["page"], l["order"]))
    total_errors = sum(subs.values()) + sum(dels.values()) + sum(ins.values())

    def share(n: int) -> float:
        return round(n / total_errors, 4) if total_errors else 0.0

    orig = [r for r in rows if r.get("original") is not None]
    original = None
    if orig:
        original = dict(score([(normalize(r["original"]), normalize(r["ref"])) for r in orig]),
                        models=sorted({r.get("original_model") or "?" for r in orig}))
    return {
        "score": score([(normalize(r["hyp"]), normalize(r["ref"])) for r in rows]),
        # What the engine read when the pages were first recognised, on the same lines: the
        # number to compare with, to see what training changed.
        "original": original,
        "errors": {"total": total_errors, "substituted": sum(subs.values()),
                   "missed": sum(dels.values()), "added": sum(ins.values())},
        "pages": [dict(page=p, **score(pairs)) for p, pairs in sorted(by_page.items())],
        "confusions": [{"ref": r, "hyp": h, "count": c, "share": share(c), "example": example[("sub", r, h)]}
                       for (r, h), c in subs.most_common(TOP)],
        "missed": [{"char": r, "count": c, "share": share(c), "example": example[("del", r, "")]}
                   for r, c in dels.most_common(TOP)],
        "added": [{"char": h, "count": c, "share": share(c), "example": example[("ins", "", h)]}
                  for h, c in ins.most_common(TOP)],
        "words": [{"word": w, "count": c, "read_as": [{"text": t, "count": k} for t, k in word_reads[w].most_common(3)]}
                  for w, c in words.most_common(TOP)],
        "lines": lines[:MAX_LINES],
        "lines_total": len(lines),
        "lines_perfect": sum(1 for l in lines if l["errors"] == 0),
    }
