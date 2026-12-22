"""CER and WER, as defined in docs/SPEC.md ("מדידה").

Normalisation before comparing: Unicode NFC, runs of whitespace to one space,
no leading/trailing spaces. Nothing else: geresh/gershayim, final letters and
spelling stay as they are.
"""

from __future__ import annotations

import re
import unicodedata

_WS = re.compile(r"\s+")


# For the proofreading count only (22.12.2026, the owner: everything is an error except ׳
# against ״): every geresh and gershayim sign as one. The models' own CER/WER stays as it was.
_ONE_QUOTE = str.maketrans({c: "״" for c in "׳״'\"“”‘’"})


def normalize(s: str, quotes_same: bool = False) -> str:
    s = unicodedata.normalize("NFC", s)
    if quotes_same:
        s = s.translate(_ONE_QUOTE)
    return _WS.sub(" ", s).strip()


def edit_distance(a, b) -> int:
    """Levenshtein distance between two sequences (characters or words)."""
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def score(pairs: list[tuple[str, str]], quotes_same: bool = False) -> dict:
    """pairs: (engine_text, approved_text) per line. Returns CER/WER over all lines. quotes_same:
    ׳ and ״ count as one sign (the proofreading count since 22.12.2026)."""
    ce = cn = we = wn = 0
    for hyp, ref in pairs:
        h, r = normalize(hyp, quotes_same), normalize(ref, quotes_same)
        ce += edit_distance(h, r)
        cn += len(r)
        hw, rw = h.split(" ") if h else [], r.split(" ") if r else []
        we += edit_distance(hw, rw)
        wn += len(rw)
    return {
        "cer": round(ce / cn, 4) if cn else None,
        "wer": round(we / wn, 4) if wn else None,
        "lines": len(pairs),
        "chars": cn,
        "words": wn,
    }
