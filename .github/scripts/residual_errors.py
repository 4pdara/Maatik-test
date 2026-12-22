"""Where the words still wrong after the AI check come from (the owner, 22.12.2026: "לעשות את
הניתוח"). Free: reads what a learning-run already saved, asks no AI. Prints numbers only (the
Actions log is public): no text of the manuscript.

The text the person gets by default on the site: the engine's reading with the AI's offered
corrections taken and the image-fit doubts that come ticked (as learning_run's "preticked").
Every word still wrong against the approved text (ׁ׳ and ״ as one sign) falls in one of:
  flagged      a doubt shown on that spot (the editor sees it), its suggestion not the right one
  preticked    the spot was changed by a doubt that came ticked (shown as a doubt too)
  blocked      a doubt shown on that spot whose suggestion would have made it right: a code gate
               (or the AI's own doubt) held a right fix back; named by gate
  ai_changed   no doubt there, and an offered correction changed that spot (it went wrong)
  hidden       nothing marked there: the error reaches the client unless the editor finds it
The engine's own doubt marks (the dictionary's) are not in the experiment's files, so some
"hidden" ones may carry an engine mark on the site: hidden is an upper bound.

usage: residual_errors.py <learning-run folder> <run name, e.g. neon_low>
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

STRIKE = re.compile(r"~~([^~]+?)~~")
ONE_QUOTE = str.maketrans({c: "״" for c in "׳״'\"“”‘’"})
FINALS = str.maketrans({"ך": "כ", "ם": "מ", "ן": "נ", "ף": "פ", "ץ": "צ"})


def plain(s: str) -> str:
    return STRIKE.sub(r"\1", s or "")


def norm(s: str) -> str:
    return " ".join(unicodedata.normalize("NFC", s or "").translate(ONE_QUOTE).split())


def letters(s: str) -> str:
    return "".join(c for c in norm(s) if c.isalpha())


def find(text: str, frm: str) -> int:
    for m in re.finditer(re.escape(frm), text):
        a, b = m.start(), m.end()
        if (a == 0 or text[a - 1].isspace()) and (b == len(text) or text[b].isspace() or not text[b].isalpha()):
            return a
    return -1


def replace_once(text: str, frm: str, to: str) -> str | None:
    i = find(text, frm)
    return None if i < 0 else text[:i] + to + text[i + len(frm):]


def dist(a, b) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def wdist(a: str, b: str) -> int:
    return dist(norm(a).split(), norm(b).split())


def texts(path: Path) -> dict[str, str]:
    out = {}
    for tl in ET.parse(path).getroot().iter():
        if tl.tag.endswith("TextLine"):
            out[tl.get("ID")] = " ".join(s.get("CONTENT", "") for s in tl if s.tag.endswith("String"))
    return out


def kind(got: str, want: str) -> str:
    """What kind of error a wrong span is (the text as given against the approved)."""
    if not got.strip():
        return "word_missing"
    if not want.strip():
        return "word_extra"
    g, w = norm(got), norm(want)
    gl, wl = letters(g), letters(w)
    if gl == wl:
        if g.replace(" ", "") == w.replace(" ", ""):
            return "word_boundary"
        if g.count(" ") == w.count(" "):
            return "abbreviation_mark"
        return "boundary_and_mark"
    spaces_differ = g.count(" ") != w.count(" ")
    if gl.translate(FINALS) == wl.translate(FINALS):
        return "final_letter" + ("+boundary" if spaces_differ else "")
    d = dist(gl, wl)
    if d == 1 and len(gl) == len(wl):
        return "one_letter_swap" + ("+boundary" if spaces_differ else "")
    if d == 1:
        return "one_letter_missing_or_extra" + ("+boundary" if spaces_differ else "")
    if len(g.split()) > 1 or len(w.split()) > 1:
        return "several_words"
    return "several_letters"


def main(folder: Path, name: str) -> None:
    hyp, ref = {}, {}
    for f in sorted((folder / "work" / "in").glob("*.xml")):
        for lid, t in texts(f).items():
            ref[f"{f.stem}/{lid}"] = t
        rp = folder / "work" / "read" / f.name
        if rp.exists():
            for lid, t in texts(rp).items():
                hyp[f"{f.stem}/{lid}"] = t
    ref = {k: v for k, v in ref.items() if k in hyp}
    taken_all = json.loads((folder / f"fixes-{name}.json").read_text(encoding="utf-8"))
    doubts_all = json.loads((folder / f"doubts-{name}.json").read_text(encoding="utf-8"))
    taken, pre, shown = defaultdict(list), defaultdict(list), defaultdict(list)
    for f in taken_all:
        taken[f["line_id"]].append(f)
    for d in doubts_all:
        (pre if d.get("preticked") else shown)[d["line_id"]].append(d)

    cats = Counter()
    by_kind = defaultdict(Counter)
    blocked_by_gate = Counter()
    flagged_by_gate = Counter()
    per_page = defaultdict(Counter)
    raw_words = sum(len(norm(r).split()) for r in ref.values())
    for lid, r in ref.items():
        page = lid.split("/")[0]
        cur = hyp[lid]
        changed = []          # spans of the text the AI changed (by an offered fix or a ticked doubt)
        for src, fs in (("offer", taken[lid]), ("preticked", pre[lid])):
            for f in fs:
                new = replace_once(cur, f["from"], plain(f["to"]))
                if new is not None:
                    cur = new
                    changed.append((src, norm(plain(f["to"])).split()))
        per_page[page]["doubts_shown"] += len(shown[lid]) + len(pre[lid])
        per_page[page]["preticked_doubts"] += len(pre[lid])
        per_page[page]["offers"] += len(taken[lid])
        fw, rw = norm(cur).split(), norm(r).split()
        for op, a1, a2, b1, b2 in SequenceMatcher(None, fw, rw, autojunk=False).get_opcodes():
            if op == "equal":
                continue
            n = max(a2 - a1, b2 - b1)
            got, want = " ".join(fw[a1:a2]), " ".join(rw[b1:b2])
            window = " ".join(fw[max(0, a1 - 1):a2 + 1])
            k = kind(got, want)
            # a doubt shown on this spot (its words are there, around the error)
            here = [d for d in shown[lid] if d.get("from") and find(window, norm(d["from"])) >= 0
                    and (not got or any(w in norm(d["from"]).split() for w in fw[a1:a2]) or a2 == a1)]
            fixed_by = None
            for d in here:
                new = replace_once(cur, d["from"], plain(d["to"]))
                if new is not None and wdist(new, r) < wdist(cur, r):
                    fixed_by = d
                    break
            touched = [src for src, words in changed if any(w in words for w in fw[a1:a2])]
            if fixed_by is not None:
                c = "blocked"
                blocked_by_gate[fixed_by.get("gate") or "?"] += n
            elif here:
                c = "flagged"
                for d in here[:1]:
                    flagged_by_gate[d.get("gate") or "?"] += n
            elif "preticked" in touched:
                c = "preticked"
            elif touched:
                c = "ai_changed"
            else:
                c = "hidden"
            cats[c] += n
            by_kind[k][c] += n
            per_page[page][c] += n
            per_page[page]["wrong_words"] += n

    harmful_offers = sum(1 for f in taken_all if f.get("verdict") == "harmful")
    harmful_pre = sum(1 for d in doubts_all if d.get("preticked") and d.get("verdict") == "harmful")
    right_held = Counter(d.get("gate") for d in doubts_all if not d.get("preticked") and d.get("verdict") == "right")
    harmful_held = Counter(d.get("gate") for d in doubts_all if not d.get("preticked") and d.get("verdict") == "harmful")
    total = sum(cats.values())
    out = {
        "lines": len(ref), "approved_words": raw_words, "wrong_words_after": total,
        "word_accuracy_after_pct": round(100 * (1 - total / raw_words), 1) if raw_words else None,
        "categories": dict(cats),
        "by_error_kind": {k: dict(v) for k, v in sorted(by_kind.items(), key=lambda kv: -sum(kv[1].values()))},
        "blocked_right_fix_words_by_gate": dict(blocked_by_gate),
        "flagged_words_by_gate": dict(flagged_by_gate),
        "offers_taken": len(taken_all), "offers_that_broke_a_word": harmful_offers,
        "preticked_doubts": sum(1 for d in doubts_all if d.get("preticked")), "preticked_that_broke_a_word": harmful_pre,
        "doubts_not_ticked": sum(1 for d in doubts_all if not d.get("preticked")),
        "doubts_not_ticked_right_by_gate": dict(right_held), "doubts_not_ticked_harmful_by_gate": dict(harmful_held),
        "per_page": {p: dict(c) for p, c in sorted(per_page.items())},
    }
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
