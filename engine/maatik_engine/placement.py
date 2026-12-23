"""Lines whose text is very far from what the engine read on them: most likely text of another
line put there (a transcription split wrong), or the wrong line typed. The same rule as the
editor's web/src/lib/placement.ts. Read lines differ from the right text by 10-30% (worse hands
up to about half); text of a neighbouring line differs by 60% and more (check_import,
06.12.2026).

A page is "off" when this happens on several of its lines (3 or more, and at least 15% of them):
then the split of the transcription over the page has most likely slipped, not just one line."""

from __future__ import annotations

import re
import unicodedata

try:  # the same distance, about 300 times faster (measured 22.12.2026); not in every image
    from rapidfuzz.distance.Levenshtein import distance as edit_distance
except ImportError:
    from .metrics import edit_distance

SUSPECT_FROM = 0.6
PAGE_OFF_LINES = 3
PAGE_OFF_SHARE = 0.15

_Q = str.maketrans({"״": '"', "“": '"', "”": '"', "׳": "'", "‘": "'", "’": "'"})


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s or "").translate(_Q)).strip()


def far(text: str, reading: str) -> bool:
    """Is `text` very far from what the engine read (both long enough to tell)?"""
    t, e = _norm(text), _norm(reading)
    if len(t.replace(" ", "")) < 6 or len(e.replace(" ", "")) < 6:
        return False
    if t == e:
        return False
    return edit_distance(e, t) / max(len(t), len(e)) >= SUSPECT_FROM


def suspect(line: dict) -> bool:
    """A waiting line whose text is very far from what the engine read on it, or whose text the
    split held back for that reason (`unplaced`: it shows what the engine read)."""
    if line.get("status") == "approved" or line.get("source") != "engine" or line.get("region") != "main":
        return False
    if line.get("unplaced"):
        return True
    return far(line.get("text") or "", line.get("engine_text") or "")


def page_report(page: dict | None) -> dict:
    """{"suspect": n, "main": lines of text, "off": the split on this page has slipped}."""
    lines = [l for l in (page or {}).get("lines", []) if l.get("region") == "main"]
    n = sum(suspect(l) for l in lines)
    return {"suspect": n, "main": len(lines),
            "off": n >= PAGE_OFF_LINES and n >= PAGE_OFF_SHARE * max(len(lines), 1)}
