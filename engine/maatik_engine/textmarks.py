"""What the proofreader marks inside a line's text: an erased word and a hole in the paper.

Moti Ovadia's request (16.12.2026): mark words the writer struck out or rubbed away, and holes
in the paper. docs/SPEC.md keeps such things as fields, not as signs inside the text, and puts
signs in only on export. So a line may carry

    "marks": [{"kind": "erased" | "hole", "start": int, "end": int, "t": str, "box": [x, y, w, h] | None}]

- start, end: the marked part of `text`, [start, end). start == end is a mark at a place where
  nothing could be read (an erased word that cannot be read, a hole that took the letters).
- t: the marked text itself, so the mark finds its place again after the text changed somewhere
  that did not move it (the AI review, the assistant, a re-read); see clean().
- box: where it is on the scan, in scan pixels, when the editor could tell (the engine's word
  boxes). It is what a model will one day learn to find these from.

What a mark changes besides the export (render()): the line does not teach the model when the
scan and the text disagree there (trainable()).
"""

from __future__ import annotations

KINDS = ("erased", "hole")
MAX_MARKS = 40

# Signs on export only (SPEC: the signs are settled with the publishers in the pilot).
# Same style as the signature line: "[חתימה: ...]".
_LABEL = {"erased": "מחוק", "hole": "חור"}


def _box(b) -> list[int] | None:
    if (isinstance(b, (list, tuple)) and len(b) == 4 and all(isinstance(v, (int, float)) for v in b)
            and b[2] >= 0 and b[3] >= 0):
        return [int(round(v)) for v in b]
    return None


def _place(text: str, t: str, start: int) -> tuple[int, int] | None:
    """Where `t` stands in `text`: at `start` if it is still there, else the nearest place it is."""
    if text[start:start + len(t)] == t:
        return start, start + len(t)
    best = None
    a = text.find(t)
    while a >= 0:
        if best is None or abs(a - start) < abs(best - start):
            best = a
        a = text.find(t, a + 1)
    return (best, best + len(t)) if best is not None else None


def clean(text: str, marks) -> list[dict] | None:
    """The marks that are well formed and still fit `text`, in text order, without overlaps;
    None when none is left (the field is then left off the line)."""
    if not isinstance(marks, list) or not isinstance(text, str):
        return None
    out: list[dict] = []
    for m in marks[:MAX_MARKS]:
        if not isinstance(m, dict) or m.get("kind") not in KINDS:
            continue
        s, e = m.get("start"), m.get("end")
        if not (isinstance(s, int) and isinstance(e, int) and 0 <= s <= e):
            continue
        t = m.get("t")
        if not isinstance(t, str):
            t = text[s:e] if e <= len(text) else None
        if t is None or len(t) > 500:
            continue
        if t:
            where = _place(text, t, s)
            if where is None:
                continue  # the marked words are gone from the line
            s, e = where
        else:
            s = e = min(s, len(text))
        mark = {"kind": m["kind"], "start": s, "end": e, "t": t}
        b = _box(m.get("box"))
        if b:
            mark["box"] = b
        out.append(mark)
    out.sort(key=lambda m: (m["start"], m["end"]))
    kept: list[dict] = []
    for m in out:
        if kept and (m["start"] < kept[-1]["end"] or (m["start"] == m["end"] == kept[-1]["start"] == kept[-1]["end"])):
            continue  # overlaps the one before it
        kept.append(m)
    return kept or None


def trainable(line: dict) -> bool:
    """False when the scan and the text disagree in the line, so it must not teach the model:
    a hole (letters filled in that are not on the scan, or none where the hole is), or an erased
    word that could not be read (ink on the scan, nothing in the text). An erased word that was
    read is ink that is there and typed as it stands, so the line still teaches."""
    for m in clean(line.get("text", ""), line.get("marks")) or []:
        if m["kind"] == "hole" or m["start"] == m["end"]:
            return False
    return True


def render(text: str, marks) -> str:
    """The text as delivered: each mark becomes a sign, "[מחוק: ...]" / "[מחוק]", "[חור: ...]" / "[חור]"."""
    ms = clean(text, marks)
    if not ms:
        return text
    out, at = [], 0
    for m in ms:
        out.append(text[at:m["start"]])
        label = _LABEL[m["kind"]]
        out.append(f"[{label}: {m['t']}]" if m["t"] else f"[{label}]")
        at = m["end"]
    out.append(text[at:])
    return "".join(out)


def count(page: dict) -> dict[str, int]:
    """How many of each kind are marked on a page."""
    n = {k: 0 for k in KINDS}
    for l in page.get("lines", []):
        for m in clean(l.get("text", ""), l.get("marks")) or []:
            n[m["kind"]] += 1
    return n
