"""Search and consistent replace across a manuscript's pages.

A "word" here is a run of characters between spaces or punctuation, so that a whole-word
search for "רבנן" finds "רבנן," but not "רבננא". Hebrew geresh and gershayim (׳ ״ and the
plain ' ") are part of a word: "ז״ל" is one word. The maqaf joins two words, so "כל" is
found in "כל־אדם".
"""
from __future__ import annotations

import re
import unicodedata

MAX_FIND = 200
MAX_HITS = 500
# Letters, niqqud and cantillation marks, and the quote signs used inside Hebrew words.
# Not the maqaf (U+05BE), paseq or sof pasuq: "כל" is a whole word in "כל־אדם".
_WORD_CHAR = "[\\w\u0591-\u05BD\u05BF\u05C1\u05C2\u05C4\u05C5\u05C7\u05F3\u05F4'\"]"


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def pattern(find: str, whole: bool) -> re.Pattern:
    find = nfc(find).strip()
    if not find or len(find) > MAX_FIND:
        raise ValueError("find must be 1 to 200 characters")
    body = re.escape(find)
    if whole:
        body = rf"(?<!{_WORD_CHAR}){body}(?!{_WORD_CHAR})"
    return re.compile(body)


def search_page(page: dict, pat: re.Pattern) -> list[dict]:
    """The lines of one page that match, in reading order, with where each match is."""
    out = []
    for l in sorted(page["lines"], key=lambda l: l["order"]):
        spans = [[m.start(), m.end()] for m in pat.finditer(l["text"])]
        if spans:
            out.append({"line_id": l["id"], "order": l["order"], "text": l["text"],
                        "status": l["status"], "spans": spans})
    return out


def replace_in_page(page: dict, pat: re.Pattern, replacement: str, line_ids: set[str]) -> int:
    """Replace in the given lines of a page, in place. Returns how many lines changed.

    Only the text changes. What the engine read (engine_text, words) is kept, and a line's
    approval stays as it was: the replacement is the proofreader's own correction."""
    replacement = nfc(replacement)
    changed = 0
    for l in page["lines"]:
        if l["id"] not in line_ids:
            continue
        new = re.sub(r"\s+", " ", pat.sub(lambda _m: replacement, l["text"])).strip()
        if new != l["text"]:
            l["text"] = new
            if not new:
                l["status"] = "pending"  # an empty line is never approved
            changed += 1
    return changed
