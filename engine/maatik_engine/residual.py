"""Where the words still wrong after the AI check come from (the owner, 22-23.12.2026: "לעשות את
הניתוח", and to see it on the "ניסוי הגהה" page). No AI: it reads what a run already gave.

The text the person gets by default: the engine's reading with the offered corrections taken and
the doubts that come ticked. Each word still wrong against the approved text (׳ and ״ as one sign)
gets a class:
  flagged      a doubt shown on that spot, its suggestion not the right one (the editor sees it)
  preticked    the spot was changed by a doubt that came ticked (shown as a doubt too)
  blocked      a doubt shown on that spot whose suggestion would have made it right (gate named)
  ai_changed   no doubt there, and an offered correction changed that spot (highlighted in the editor)
  engine_marked  nothing from the AI there, but the engine's own doubt marks the word
  hidden       nothing marks it: it reaches the client unless the editor finds it
and a kind (word boundary, abbreviation mark, one letter swapped ...).
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher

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




def classify(hyp: dict[str, str], ref: dict[str, str], taken: list[dict], doubts: list[dict],
             engine_marks: dict[str, list] | None = None) -> tuple[dict[str, list[dict]], dict]:
    """(per line id: its wrong spans, summary). taken: corrections that went in; doubts: with
    "preticked" those that went in too, the rest shown only. engine_marks: per line id, for each
    word of the engine's reading, whether the engine's own doubt marks it (shown in the editor)."""
    tk, pre, shown = defaultdict(list), defaultdict(list), defaultdict(list)
    for f in taken:
        if f.get("verdict") != "not_applied":
            tk[f["line_id"]].append(f)
    for d in doubts:
        (pre if d.get("preticked") else shown)[d["line_id"]].append(d)
    cats, by_kind, by_gate = Counter(), defaultdict(Counter), Counter()
    per_line: dict[str, list[dict]] = {}
    words = 0
    for lid, r in ref.items():
        h = hyp.get(lid, "")
        words += len(norm(r).split())
        cur, changed = h, []
        for src, fs in (("offer", tk[lid]), ("preticked", pre[lid])):
            for f in fs:
                new = replace_once(cur, f["from"], plain(f["to"]))
                if new is not None:
                    cur = new
                    changed.append((src, norm(plain(f["to"])).split()))
        hw = norm(h).split()
        marks = (engine_marks or {}).get(lid) or []
        fw, rw = norm(cur).split(), norm(r).split()
        spans = []
        for op, a1, a2, b1, b2 in SequenceMatcher(None, fw, rw, autojunk=False).get_opcodes():
            if op == "equal":
                continue
            n = max(a2 - a1, b2 - b1)
            got, want = " ".join(fw[a1:a2]), " ".join(rw[b1:b2])
            window = " ".join(fw[max(0, a1 - 1):a2 + 1])
            here = [d for d in shown[lid] if d.get("from") and find(window, norm(d["from"])) >= 0
                    and (a2 == a1 or any(w in norm(d["from"]).split() for w in fw[a1:a2]))]
            fixed_by = None
            for d in here:
                new = replace_once(cur, d["from"], plain(d["to"]))
                if new is not None and wdist(new, r) < wdist(cur, r):
                    fixed_by = d
                    break
            touched = [src for src, ws in changed if any(w in ws for w in fw[a1:a2])]
            gate = None
            if fixed_by is not None:
                c, gate = "blocked", fixed_by.get("gate") or "?"
                by_gate[gate] += n
            elif here:
                c, gate = "flagged", here[0].get("gate") or "?"
            elif "preticked" in touched:
                c = "preticked"
            elif touched:
                c = "ai_changed"
            else:
                c = "hidden"
                if marks:
                    # the same words in the engine's reading (nothing changed them), or the words
                    # around a missing one
                    idx = [i for i in range(len(hw)) if hw[i] in fw[max(0, a1 - (a1 == a2)):a2 + (a1 == a2)]]
                    if any(i < len(marks) and marks[i] for i in idx):
                        c = "engine_marked"
            k = kind(got, want)
            cats[c] += n
            by_kind[k][c] += n
            spans.append({"got": got, "want": want, "words": n, "class": c, "kind": k, "gate": gate})
        if spans:
            per_line[lid] = spans
    total = sum(cats.values())
    summary = {"words": words, "wrong_words": total,
               "word_accuracy_pct": round(100 * (1 - total / words), 1) if words else None,
               "classes": dict(cats), "blocked_by_gate": dict(by_gate),
               "by_kind": {k: dict(v) for k, v in sorted(by_kind.items(), key=lambda kv: -sum(kv[1].values()))}}
    return per_line, summary
