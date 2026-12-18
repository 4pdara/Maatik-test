"""Bring an existing transcription (a Word or text file) into a manuscript.

The transcription is running text for the whole manuscript: no page or line breaks are
needed. It is aligned, character by character, with what the engine read on every line
of every page, in reading order (align.align_lines). The pages go in the order their text
comes in the transcription (text_order), not by page number, since scans are often uploaded
out of order. Then:

- a line whose alignment is solid gets the transcription's text and is approved: it can
  teach the model and measure it;
- a line whose alignment is unsure gets the text as a suggestion and stays pending, for
  the person to check in the editor (a wrong split would teach the model wrong text);
- page furniture (running head, page number, catchword: layout.furniture_kinds) is marked
  as such and kept out of the alignment, since transcriptions leave it out.

What the engine read (engine_text, words, confidences) is never changed, so its own
reading stays visible next to the transcription.

Pages someone already worked on in the editor are not written. They still take part in
the alignment (their text is part of the transcription), so the pages after them line up.
"""
from __future__ import annotations

import io
import re
import unicodedata
from datetime import datetime, timezone

from . import placement
from .align import align_lines, prepare_transcription
from .layout import furniture_kinds
from .metrics import normalize, score
from .pagejson import EDITORIAL_MARKS, without_editorial_marks

MAX_BYTES = 20 * 1024 * 1024
# A chunk much longer than what the engine read is not this line's text (e.g. the rest of a
# transcription that runs past the scanned pages ends up on the last line).
MAX_STRETCH = 3.0


def read_file(data: bytes, filename: str) -> str:
    """The text of a .docx or a plain text file."""
    name = filename.lower()
    if name.endswith(".docx") or data[:2] == b"PK":
        from docx import Document

        doc = Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.extend(c.text for c in row.cells)
        return "\n".join(parts)
    if name.endswith(".doc"):
        raise ValueError("קובץ ‎.doc‎ ישן: שמור אותו ב-Word כ-‎.docx‎ ונסה שוב.")
    for enc in ("utf-8-sig", "cp1255"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("לא הצלחתי לקרוא את הקובץ כטקסט. העלה ‎.docx‎ או קובץ טקסט.")


def _hebrew_letters(s: str) -> int:
    return len(re.findall(r"[א-ת]", s))


# A paragraph that is only a number: the transcriber's page number, not text.
_PAGE_NUMBER = re.compile(r"^\d{1,4}$")
# Numbering the transcriber put at the start of a paragraph: "א. ", "טז. ", "3) ".
_NUMBERING = re.compile(r"^(?:[א-ת]{1,3}|\d{1,3})[.)]\s+")
# Short paragraphs before the text proper (a title, years) are likely not on the page.
_OPENING_SHORT = 12
_OPENING_ENDS = 60


def clean(text: str, skip: frozenset[int] | set[int] = frozenset()) -> tuple[str, list[str], dict]:
    """The transcription as it is aligned with the lines: without the paragraphs the person
    left out (`skip`: paragraph numbers), page numbers, numbering at the start of paragraphs,
    notes in square brackets and the transcriber's punctuation. Returns (text, notes, report);
    the report lists the paragraphs, with the ones that look like they are not on the pages
    (a catalogue line, a title, years) suggested for leaving out."""
    paras, kept = [], []
    page_numbers = numbering = 0
    opening = True
    for i, raw in enumerate(text.split("\n")):
        p = unicodedata.normalize("NFC", raw).strip()
        if not p:
            continue
        if _PAGE_NUMBER.match(p):
            page_numbers += 1
            continue
        letters = _hebrew_letters(p)
        latin = bool(re.search(r"[A-Za-z]", p))
        if letters >= _OPENING_ENDS:
            opening = False
        # Shown without the numbering, as it goes into the alignment.
        bare, n = _NUMBERING.subn("", p, count=1)
        paras.append({"i": i, "start": bare[:90], "letters": letters, "numbered": bool(n),
                      "suggest_skip": latin or (opening and letters < _OPENING_SHORT), "skipped": i in skip})
        if i in skip:
            continue
        numbering += n
        kept.append(bare)
    main, notes = prepare_transcription("\n".join(kept))
    marks = sum(main.count(m) for m in EDITORIAL_MARKS)
    main = without_editorial_marks(main)
    return main, notes, {"paragraphs": paras, "page_numbers": page_numbers, "numbering": numbering,
                         "marks_removed": marks, "skipped": sorted(skip)}


# Where each page is in the transcription (pages scanned or uploaded out of order).
_GRAM = 3
_FOUND_SHARE = 0.15     # at least this share of the page's letter triples in its window
_FOUND_MARGIN = 1.35    # and this many times more than in the best window elsewhere


class _Index:
    """Letter triples of the transcription (spaces left out, so the engine's spacing does not
    matter), with where each one is."""

    def __init__(self, main: str):
        self.pos, flat = [], []
        for i, ch in enumerate(main):
            if ch != " ":
                self.pos.append(i)
                flat.append(ch)
        self.flat = "".join(flat)
        self.at: dict[str, list[int]] = {}
        for k in range(len(self.flat) - _GRAM + 1):
            self.at.setdefault(self.flat[k:k + _GRAM], []).append(k)
        self.common = max(30, len(self.flat) // 400)

    def hits(self, text: str) -> tuple[list[int], int, int]:
        """(sorted places in the transcription, as positions in `main`, of the page's triples;
        how many distinct triples the page has; its length without spaces)."""
        t = normalize(text).replace(" ", "")
        grams = {t[k:k + _GRAM] for k in range(len(t) - _GRAM + 1)}
        places = sorted(self.pos[p] for g in grams for p in self.at.get(g, ()) if len(self.at[g]) <= self.common)
        return places, len(grams), len(t)


def _best_window(hits: list[int], width: int) -> tuple[int, int, int]:
    """(hits in the best window of `width`, its start, hits in the best window not overlapping it)."""
    best, best_at, j, counts = 0, 0, 0, []
    for i, h in enumerate(hits):
        while hits[j] < h - width:
            j += 1
        counts.append((hits[j], i - j + 1))
        if i - j + 1 > best:
            best, best_at = i - j + 1, hits[j]
    elsewhere = max((c for at, c in counts if at > best_at + width or at + width < best_at), default=0)
    return best, best_at, elsewhere


def locate_pages(page_texts: list[str], main: str) -> list[dict]:
    """Where each page's text (what the engine read) sits in the transcription.

    The page's letter triples are looked up in the transcription; the window of the page's
    length with the most of them is where the page is. A page counts as found when that window
    has a fair share of its triples and clearly more than any window that does not overlap it.
    Returns, per page, {"start" (position in `main`), "end", "share", "margin", "found"}."""
    idx = _Index(main)
    out = []
    for text in page_texts:
        hits, grams, length = idx.hits(text)
        if length < 20 or not hits:
            out.append({"start": None, "end": None, "share": 0.0, "margin": 0.0, "found": False})
            continue
        width = max(int(length * 1.15), 30)
        best, best_at, elsewhere = _best_window(hits, width)
        share, margin = best / max(grams, 1), best / max(elsewhere, 1)
        out.append({"start": best_at, "end": best_at + int(length * 1.15), "share": round(share, 3),
                    "margin": round(margin, 2), "found": share >= _FOUND_SHARE and margin >= _FOUND_MARGIN})
    return out


def text_order(pages: list[tuple[int, dict]], main: str) -> tuple[list[int], list[dict]]:
    """The pages in the order their text comes in the transcription.

    First the pages whose place is clear (locate_pages). Then each other page goes into the part
    of the transcription that no placed page took (a gap) where most of its triples are: a short
    page is hard to find in the whole text, but easy among the few parts left. A page that fits
    no gap keeps its place after the page numbered before it. Returns (page numbers in text
    order, where each page was found, in page-number order; "placed": "text", "gap" or "number").

    A page is placed in a gap only when it has there a fair share of what the pages found by
    their text have (half their median share; a short page, under 150 letters, needs less). A page
    left with no place whose share is that low is marked "absent": its text is not in the file
    (e.g. a file with three pages of a ten-page manuscript), and it takes no part in the split."""
    texts = [" ".join(l.get("engine_text") or l["text"] for l in sorted(p["lines"], key=lambda l: l["order"])
                      if l["region"] == "main") for _, p in pages]
    found = locate_pages(texts, main)
    shares = sorted(f["share"] for f in found if f["found"])
    typical = shares[len(shares) // 2] if len(shares) >= 2 else None
    spans = sorted((f["start"], f["end"]) for f in found if f["found"])
    gaps, at = [], 0
    for a, b in spans:
        if a - at >= 20:
            gaps.append((at, a))
        at = max(at, b)
    if len(main) - at >= 20:
        gaps.append((at, len(main)))
    idx = _Index(main) if gaps else None
    keys, last = [], -1.0
    for (n, _), text, f in zip(pages, texts, found):
        if f["found"]:
            f["placed"], last = "text", float(f["start"])
        else:
            best, length = None, len(normalize(text).replace(" ", ""))
            need = _FOUND_SHARE if typical is None or length < 150 else max(_FOUND_SHARE, typical / 2)
            if idx:
                hits, grams, length_ = idx.hits(text)
                width = max(int(length_ * 1.15), 30)
                for a, b in gaps:
                    inside = [h for h in hits if a <= h < b]
                    if not inside:
                        continue
                    # The best window of the page's own width inside the gap: a long gap (text
                    # of pages not scanned) has many chance hits, but not in one place.
                    count, at, _ = _best_window(inside, width)
                    share = count / max(grams, 1)
                    if share >= need and (best is None or share > best[0]):
                        best = (share, at)
            if best:
                f["placed"], f["gap_share"], last = "gap", round(best[0], 3), float(best[1])
            else:
                f["placed"], last = "number", last + 1e-3
                f["absent"] = typical is not None and length >= 150 and f["share"] < typical / 2
        keys.append((last, n))
    return [n for _, n in sorted(keys)], [{"page": n, **f} for (n, _), f in zip(pages, found)]


# Where the transcription starts and ends among the lines (it can start in the middle of a page,
# or stop before the last scanned page): its first and last letters are looked up in what the
# engine read on the lines.
_EDGE = 80
_EDGE_SCORE = 62  # text that is not there scores about 51–53 (synthetic Hebrew letters, 03.12.2026)


def text_span(anchors: list[str], main: str, marked: tuple[int | None, int | None] = (None, None)) -> tuple[int, int, dict]:
    """Which lines the transcription covers, as (first, last) indexes into `anchors` (the text
    of every line, in reading order), and how each end was set: "marked" (the person marked
    the line), "found" (the transcription's first or last 80 letters were found on the lines,
    closely enough), or "all" (from the first line, or to the last). Lines outside get nothing."""
    n = len(anchors)
    first, last = 0, n - 1
    how = {"start": "all", "end": "all"}
    if marked[0] is not None:
        first, how["start"] = marked[0], "marked"
    if marked[1] is not None:
        last, how["end"] = marked[1], "marked"
    if (marked[0] is None or marked[1] is None) and len(main) >= 2 * _EDGE and n >= 2:
        from bisect import bisect_right

        from rapidfuzz import fuzz

        lines = [normalize(a) for a in anchors]
        h = " ".join(lines)
        starts, pos = [], 0
        for l in lines:
            starts.append(pos)
            pos += len(l) + 1
        line_at = lambda p: max(0, bisect_right(starts, p) - 1)
        if marked[0] is None:
            a = fuzz.partial_ratio_alignment(main[:_EDGE], h)
            i = line_at(a.dest_start)
            # A match that begins in the last part of a line begins, in fact, on the next one.
            if i + 1 < n and starts[i] + len(lines[i]) - a.dest_start < len(lines[i]) / 2:
                i += 1
            if a.score >= _EDGE_SCORE and i > 0:
                first, how["start"] = i, "found"
        if marked[1] is None:
            b = fuzz.partial_ratio_alignment(main[-_EDGE:], h)
            j = line_at(max(b.dest_end - 1, 0))
            # A match that ends in the first part of a line ends, in fact, on the line before.
            if j > 0 and b.dest_end - starts[j] < len(lines[j]) / 2:
                j -= 1
            if b.score >= _EDGE_SCORE and j < n - 1:
                last, how["end"] = j, "found"
    if first > last:
        return 0, n - 1, {"start": "all", "end": "all", "conflict": True}
    return first, last, how


_LINE_SCORE = 60   # a line whose text is in the file scores above this, as a rule
_LINE_LETTERS = 15  # shorter lines say too little to tell


def _edge_lines_not_in_file(lines: list[tuple[int, dict]], texts: list[str], main: str) -> set[int]:
    """Lines at the start or end of a page whose text is not in the transcription, e.g. the
    first lines of a page whose text in the file begins further down, when that page is in the
    middle of the file. Looked up line by line (rapidfuzz partial_ratio, what the engine read
    against the whole transcription), from each end of each page inward, until a line that is
    in it. Only runs of two lines or more count, so one badly read line keeps its text; a page
    none of whose lines is in the file is not touched here (text_order handles whole pages).
    Returns indexes into `lines`."""
    from rapidfuzz import fuzz

    def present(k: int) -> bool:
        t = normalize(texts[k])
        return len(t.replace(" ", "")) < _LINE_LETTERS or fuzz.partial_ratio(t, main) >= _LINE_SCORE

    out: set[int] = set()
    i = 0
    while i < len(lines):
        j = i
        while j < len(lines) and lines[j][0] == lines[i][0]:
            j += 1
        lead = next((k for k in range(i, j) if present(k)), None)
        if lead is not None:
            trail = next(k for k in range(j - 1, i - 1, -1) if present(k))
            if lead - i >= 2:
                out.update(range(i, lead))
            if j - 1 - trail >= 2:
                out.update(range(trail + 1, j))
        i = j
    return out


_BLOCK_SCORE = 70   # a line placed by its own text needs this much


def _block_order(lines: list[tuple[int, dict]], texts: list[str], main: str) -> list[int]:
    """The lines in the order their text comes in the transcription, block by block: a run of
    lines that follow each other in the file stays together, and the runs are put in the file's
    order. So a page whose lower half the file has before its upper half (or before another
    page) is split in the right order. Each line is looked up on its own (rapidfuzz
    partial_ratio_alignment); a new run starts only where two placed lines in a row jump
    elsewhere in the file, so one badly read line does not break a run. Returns indexes into
    `lines`, in the new order; when the file follows the lines, the order is unchanged."""
    from rapidfuzz import fuzz

    if len(lines) < 4:
        return list(range(len(lines)))
    pos = _line_positions(texts, main)
    placed = [k for k, p in enumerate(pos) if p is not None]
    if len(placed) < 4:
        return list(range(len(lines)))

    def follows(a: int, b: int) -> bool:
        """Does line b's text come right after line a's in the file (allowing for lines between)?"""
        lo = pos[a]
        hi = pos[a] + 2 * sum(len(normalize(texts[k])) + 1 for k in range(a, b + 1)) + 60
        return lo <= pos[b] <= hi

    starts = [0]
    prev = None  # the last placed line of the current run
    for i, k in enumerate(placed):
        if prev is not None and not follows(prev, k):
            nxt = placed[i + 1] if i + 1 < len(placed) else None
            if nxt is not None and follows(k, nxt) and not follows(prev, nxt):
                # Lines between the two runs that were not placed go with the run before.
                starts.append(k)
                prev = k
                continue
            continue  # a single line elsewhere: noise, the run goes on
        prev = k
    if len(starts) == 1:
        return list(range(len(lines)))
    bounds = starts + [len(lines)]
    blocks = []
    for a, b in zip(bounds, bounds[1:]):
        first = next((pos[k] for k in range(a, b) if pos[k] is not None), None)
        blocks.append((first, a, b))
    key, last = [], -1.0
    for first, a, b in blocks:
        last = float(first) if first is not None else last + 1e-3
        key.append((last, a, b))
    return [k for _, a, b in sorted(key) for k in range(a, b)]


_NEAR = 3000  # letters on each side of the line before where a line's text is looked for first


def _line_positions(texts: list[str], main: str) -> list[int | None]:
    """Where each line's text starts in the transcription (None: too short, or not found well).

    A line is looked for first near the line placed before it (_NEAR letters on each side,
    about a page), and in the whole file only when it is not found there: a passage quoted
    twice in the book (the high priest's confession, Birdugo p. 17 and p. 25, 13.12.2026) is
    found at the place this page is at, not at the first quote, which would move the lines
    pages away."""
    from rapidfuzz import fuzz

    pos: list[int | None] = []
    last: int | None = None
    for t in texts:
        t = normalize(t)
        if len(t.replace(" ", "")) < _LINE_LETTERS:
            pos.append(None)
            continue
        found = None
        if last is not None:
            a, b = max(0, last - _NEAR), min(len(main), last + _NEAR)
            al = fuzz.partial_ratio_alignment(t, main[a:b])
            if al.score >= _BLOCK_SCORE:
                found = a + al.dest_start
        if found is None:
            al = fuzz.partial_ratio_alignment(t, main)
            found = al.dest_start if al.score >= _BLOCK_SCORE else None
        pos.append(found)
        if found is not None:
            last = found
    return pos


def _breaks(seq: list[int], pos: list[int | None], texts: list[str]) -> int:
    """How many times, going down `seq`, a placed line's text is not right after the one before."""
    out, prev = 0, None
    for k in seq:
        if pos[k] is None:
            continue
        if prev is not None:
            gap = pos[k] - pos[prev]
            if not 0 <= gap <= 2 * (len(normalize(texts[prev])) + 1) + 60:
                out += 1
        prev = k
    return out


def _xspan(l: dict) -> tuple[float, float]:
    xs = [p[0] for p in (l.get("boundary") or l["baseline"])]
    return min(xs), max(xs)


def _by_columns(seq: list[int], page_lines: list[dict], share: float = 0.6) -> list[int]:
    """`seq` (one page's lines, in the page's order) column by column: each line joins the
    nearest line above it that shares most of its width both ways (`share` of each), so a
    column of a poem, the commentary beside it, and each half of a two-page scan make separate
    chains, and a full-width line does not join a narrow one. Chains keep their inner order
    and come in the order they start."""
    top = [min(p[1] for p in l["baseline"]) for l in page_lines]
    span = [_xspan(l) for l in page_lines]
    chain = list(range(len(page_lines)))
    for a in range(len(page_lines)):
        best = None
        for b in range(len(page_lines)):
            if b == a or top[b] >= top[a]:
                continue
            over = min(span[a][1], span[b][1]) - max(span[a][0], span[b][0])
            wa, wb = span[a][1] - span[a][0], span[b][1] - span[b][0]
            if over >= share * max(wa, 1) and over >= share * max(wb, 1) and (best is None or top[b] > top[best]):
                best = b
        if best is not None:
            chain[a] = chain[best] if best < a else chain[a]
            if best > a:  # the line above comes later in the page's order: join it to this chain
                chain[best] = chain[a]
    # Resolve chains to their root (a line's chain is the chain of the line it joined).
    def root(k):
        while chain[k] != k:
            k = chain[k]
        return k
    groups: dict[int, list[int]] = {}
    for k in range(len(page_lines)):
        groups.setdefault(root(k), []).append(k)
    ordered = sorted(groups.values(), key=lambda g: g[0])
    return [seq[k] for g in ordered for k in g]


def _by_file(chained: list[int], pos: list[int | None], texts: list[str]) -> list[int]:
    """One page's lines (given column by column) in the order of their text in the file: each
    line the transcription has in full (its reading found there, `pos`) goes where its text
    is; a line it could not find stays right after the line before it in its column. A found
    line whose place disagrees with both neighbours of its column, while they agree with each
    other, was found in the wrong place (a phrase that comes twice) and is treated as not found."""
    near = lambda a, b: pos[a] is not None and pos[b] is not None and 0 <= pos[b] - pos[a] <= 2 * (len(normalize(texts[a])) + 1) + 400
    placed = [k for k in chained if pos[k] is not None]
    trust = {k: True for k in placed}
    for x, k in enumerate(placed[1:-1], 1):
        a, b = placed[x - 1], placed[x + 1]
        if near(a, b) and not (near(a, k) and near(k, b)):
            trust[k] = False
    key: dict[int, float] = {}
    last = None
    for k in chained:
        if pos[k] is not None and trust[k]:
            last = float(pos[k])
        else:
            last = (last if last is not None else -1.0) + 1e-3
        key[k] = last
    return sorted(chained, key=lambda k: key[k])


def _column_first(lines: list[tuple[int, dict]], texts: list[str], main: str) -> list[int]:
    """Pages with two columns side by side (a poem and its commentary, say) are read by the
    engine line by line across both, so their lines alternate between two places in the
    transcription and the split puts one column's text on the other's lines (Birdugo, 09.12.2026).
    Per page, the lines are put column by column (layout.column_order) when that makes the text
    follow the lines better: fewer places where the next line's text is elsewhere in the file.
    Returns indexes into `lines`; each page keeps its place."""
    if len(lines) < 4:
        return list(range(len(lines)))
    pos = _line_positions(texts, main)
    out: list[int] = []
    i = 0
    while i < len(lines):
        j = i
        while j < len(lines) and lines[j][0] == lines[i][0]:
            j += 1
        seq = list(range(i, j))
        if j - i >= 6:
            alt = _by_file(_by_columns(seq, [lines[k][1] for k in seq]), pos, texts)
            if _breaks(alt, pos, texts) + 2 <= _breaks(seq, pos, texts):
                seq = alt
        out.extend(seq)
        i = j
    return out


def _ends_on_edge_pages(order: list[tuple[int, dict]], first: int, last: int, how: dict,
                        where: list[dict]) -> tuple[int, int, dict]:
    """A start or end found by the text (not marked) counts only on the first or last page that
    takes part (not left out as absent). Found on a page in the middle, it would cut off every
    page after it, or before it, when that page was put in the wrong place."""
    if not order:
        return first, last, how
    absent = {w["page"] for w in where if w.get("absent")}
    pages = [n for n, _ in order if n not in absent] or [n for n, _ in order]
    how = dict(how)
    if how.get("start") == "found" and order[first][0] != pages[0]:
        first, how["start"] = 0, "all"
    if how.get("end") == "found" and order[last][0] != pages[-1]:
        last, how["end"] = len(order) - 1, "all"
    return first, last, how


def _marked_indexes(order: list[tuple[int, dict]], marks: dict | None) -> tuple[int | None, int | None]:
    """The person's marks ({"start": {"page", "line"}, "end": ...}) as indexes into `order`."""
    marks = marks or {}
    at = {(n, l["id"]): i for i, (n, l) in enumerate(order)}
    pick = lambda m: at.get((m.get("page"), m.get("line"))) if isinstance(m, dict) else None
    return pick(marks.get("start")), pick(marks.get("end"))


def _span_report(order: list[tuple[int, dict]], first: int, last: int, how: dict) -> dict:
    where = lambda i: {"page": order[i][0], "line": order[i][1]["order"] + 1} if order else None
    return {"start": where(first), "end": where(last), "start_how": how.get("start"), "end_how": how.get("end"),
            "conflict": bool(how.get("conflict")), "outside_lines": len(order) - (last - first + 1)}


_PARA_SCORE = 53   # a paragraph written on the scans scores above this (real files, 06.12.2026)


def mark_paragraphs_not_on_pages(text: str, paragraphs: list[dict], pages: list[tuple[int, dict]]) -> None:
    """Paragraphs of the file that are on none of the scans (the transcriber's introduction to
    a letter, a list of sources, notes) are suggested for leaving out, in place: each paragraph
    of 40 letters or more is looked up in what the engine read on every page (rapidfuzz
    partial_ratio of its first 300 letters). On "Iggerot 2" (06.12.2026) the paragraphs of the
    letters scored 57 to 96 and the introductions and source lists 43 to 52. Adds "on_pages"
    (the score) to each paragraph looked at."""
    from rapidfuzz import fuzz

    h = normalize(" ".join(l.get("engine_text") or l["text"] for _, p in pages
                           for l in sorted(p["lines"], key=lambda l: l["order"]) if l["region"] == "main"))
    if len(h) < 500:
        return
    raw = text.split("\n")
    for p in paragraphs:
        if p["letters"] < 40 or p["i"] >= len(raw):
            continue
        t, _, _ = clean(raw[p["i"]])
        score = fuzz.partial_ratio(t[:300], h)
        p["on_pages"] = round(score)
        if score < _PARA_SCORE:
            p["suggest_skip"] = True


def writable(page: dict) -> bool:
    """A page nobody has worked on, or whose only work is a previous import."""
    imported = page.get("imported") or {}
    if imported.get("revision") == page["revision"]:
        return True
    return not page.get("removed_lines") and all(
        l["status"] == "pending" and l["source"] == "engine" for l in page["lines"])


def apply(pages: list[tuple[int, dict]], text: str, *, file_name: str = "", by: str | None = None,
          skip: frozenset[int] | set[int] = frozenset(), marks: dict | None = None) -> dict:
    """Align `text` over the pages and write it into the page dicts, in place.

    pages: (page number, page JSON) in page order. Returns the report; every changed page
    gets a new revision and an "imported" stamp."""
    main, notes, cleaning = clean(text, skip)
    if _hebrew_letters(main) < 20:
        raise ValueError("לא נמצא בקובץ טקסט עברי לשיבוץ.")
    mark_paragraphs_not_on_pages(text, cleaning["paragraphs"], pages)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # The pages in the order their text comes in the transcription (scans can be out of order).
    in_text, where = text_order(pages, main)
    by_number = dict(pages)
    order: list[tuple[int, dict]] = []   # (page number, line) for every aligned line
    per_page = {}
    for n in in_text:
        page = by_number[n]
        can_write = writable(page)
        lines = sorted(page["lines"], key=lambda l: l["order"])
        kinds = furniture_kinds(lines) if can_write else {}
        info = {"page": n, "written": False, "protected": not can_write, "lines": len(lines),
                "approved": 0, "suggested": 0, "likely": 0, "unmatched": 0,
                "heading": 0, "folio": 0, "catchword": 0, "outside": 0}
        for l in lines:
            if can_write and l["status"] != "approved" and l["region"] == "main" and l["id"] in kinds:
                l["region"] = kinds[l["id"]]
            if l["region"] in ("heading", "folio", "catchword"):
                info[l["region"]] += 1
            if l["region"] != "main":
                continue
            order.append((n, l))
        per_page[n] = info

    def anchor(l: dict) -> str:
        # Text the person approved is the best guide; otherwise what the engine read.
        return l["text"] if l["status"] == "approved" else (l.get("engine_text") or l["text"])

    # Pages whose text is not in the file take no part; of the rest, only the lines the
    # transcription covers (it may start in the middle of a page).
    first, last, how = text_span([anchor(l) for _, l in order], main, _marked_indexes(order, marks)) if order else (0, -1, {})
    first, last, how = _ends_on_edge_pages(order, first, last, how, where)
    # A page whose text is not in the file, between the start and the end, takes no part (the
    # pages where the transcription starts and ends are only partly in it, and stay).
    absent = {w["page"] for w in where if w.get("absent")} - ({order[first][0], order[last][0]} if order else set())
    away = [(n, l) for n, l in order[first:last + 1] if n in absent]
    inside = [(n, l) for n, l in order[first:last + 1] if n not in absent]
    # Parts of pages the file has in another order (e.g. the bottom of a page before its top).
    inside = [inside[k] for k in _column_first(inside, [anchor(l) for _, l in inside], main)] if inside else inside
    inside = [inside[k] for k in _block_order(inside, [anchor(l) for _, l in inside], main)] if inside else inside
    # Lines at the edge of a page in the middle of the file whose text is not in it.
    edge = _edge_lines_not_in_file(inside, [anchor(l) for _, l in inside], main) if inside else set()
    away += [x for k, x in enumerate(inside) if k in edge]
    inside = [x for k, x in enumerate(inside) if k not in edge]
    span = _span_report(order, first, last, how) if order else None
    if span:
        span["outside_lines"] += len(edge)
    matches = align_lines([anchor(l) for _, l in inside], main) if inside else []
    writable_pages = {n for n, p in pages if per_page[n]["protected"] is False}
    for n, l in order[:first] + order[last + 1:] + away:
        per_page[n]["outside"] += 1
        # A page only an earlier import touched: what that import put here goes back.
        if n in writable_pages and l["source"] == "engine" and l.get("engine_text") is not None:
            l["text"], l["status"] = l["engine_text"], "pending"
    used_until = 0
    matches = _local_fix(matches, [normalize(anchor(l)) for _, l in inside], main)
    matches = [_trimmed(m, normalize(anchor(l))) for (_, l), m in zip(inside, matches)]
    matches = _refit(matches, [normalize(anchor(l)) for _, l in inside], main)
    for (n, l), m in zip(inside, matches):
        if m.text:
            at = main.find(m.text, used_until)
            if at >= 0:
                used_until = at + len(m.text)
        if n not in writable_pages:
            continue
        seen = normalize(l.get("engine_text") or l["text"])
        too_long = len(m.text) > MAX_STRETCH * max(len(seen), 8)
        if not m.text or too_long:
            per_page[n]["unmatched"] += 1
            continue
        l["text"] = m.text
        l.pop("likely", None)
        if m.confident:
            l["status"] = "approved"
            per_page[n]["approved"] += 1
        else:
            l["status"] = "pending"
            per_page[n]["suggested"] += 1
            if m.likely:
                # Between two lines whose split is sure: "likely right", for a look and approval.
                l["likely"] = True
                per_page[n]["likely"] += 1

    # What the engine read on its own, against the approved transcription: the "before" number.
    alone = {n: [] for n, _ in pages}
    for n, page in pages:
        if n not in writable_pages:
            continue
        page["revision"] += 1
        page["imported"] = {"at": now, "revision": page["revision"], "file": file_name, "by": by}
        per_page[n]["written"] = True
        for l in page["lines"]:
            if l["status"] == "approved" and l["source"] == "engine" and l.get("engine_text") is not None:
                alone[n].append((l["engine_text"], l["text"]))
    for n in per_page:
        per_page[n]["model_alone"] = score(alone[n]) if alone[n] else None
    all_pairs = [p for ps in alone.values() for p in ps]
    models = sorted({l.get("model_version") or "?" for _, page in pages for l in page["lines"]
                     if l["source"] == "engine"})
    leftover = main[used_until:].strip() if matches else main
    return {
        "file": file_name, "at": now, "by": by,
        "transcription": {"chars": len(main), "words": len(main.split()), "notes_in_brackets": len(notes),
                          "unused_tail_chars": len(leftover), "unused_tail_start": leftover[:120], **cleaning},
        "pages": [per_page[n] for n, _ in pages],
        "totals": {k: sum(p[k] for p in per_page.values())
                   for k in ("lines", "approved", "suggested", "likely", "unmatched", "heading", "folio", "catchword")},
        "page_order": in_text, "reordered": in_text != [n for n, _ in pages], "span": span,
        "pages_not_found": [w["page"] for w in where if w["placed"] == "number" and not w.get("absent")],
        "pages_absent": sorted(absent | {w["page"] for w in where if w.get("absent")
                                         and per_page[w["page"]]["outside"] == per_page[w["page"]]["lines"]}),
        "pages_written": sum(1 for p in per_page.values() if p["written"]),
        "pages_protected": [p["page"] for p in per_page.values() if p["protected"]],
        "model_alone": {"models": models, **score(all_pairs)} if all_pairs else None,
    }


def realign_page(pages: list[tuple[int, dict]], text: str, target: int,
                 skip: frozenset[int] | set[int] = frozenset(), marks: dict | None = None) -> dict:
    """Split the transcription over the lines of one page again, in the page's current order
    (after the person put its lines in reading order: the import split it in the old order).

    The whole manuscript takes part in the alignment, so the page's share of the transcription
    is found as in the import. On the target page what the engine read is the guide (its texts
    were put on the wrong lines); on the other pages, approved text, as in the import. Only the
    target page is changed: its main lines get their text again, approved where the alignment
    is solid and pending otherwise. A line nothing fits gets back what the engine read, pending."""
    main, _, _ = clean(text, skip)
    if _hebrew_letters(main) < 20:
        raise ValueError("לא נמצא טקסט עברי בתעתוק שהועלה.")
    in_text, where = text_order(pages, main)
    by_number = dict(pages)
    order: list[tuple[int, dict]] = []
    for n in in_text:
        for l in sorted(by_number[n]["lines"], key=lambda l: l["order"]):
            if l["region"] == "main":
                order.append((n, l))

    def anchor(n: int, l: dict) -> str:
        if n == target or l["status"] != "approved":
            return l.get("engine_text") or l["text"]
        return l["text"]

    first, last, how = text_span([anchor(n, l) for n, l in order], main, _marked_indexes(order, marks)) if order else (0, -1, {})
    first, last, _ = _ends_on_edge_pages(order, first, last, how, where)
    absent = {w["page"] for w in where if w.get("absent")} - ({order[first][0], order[last][0]} if order else set())
    inside = [(n, l) for n, l in order[first:last + 1] if n not in absent]
    inside = [inside[k] for k in _column_first(inside, [anchor(n, l) for n, l in inside], main)] if inside else inside
    inside = [inside[k] for k in _block_order(inside, [anchor(n, l) for n, l in inside], main)] if inside else inside
    edge = _edge_lines_not_in_file(inside, [anchor(n, l) for n, l in inside], main) if inside else set()
    edge_lines = [x for k, x in enumerate(inside) if k in edge]
    inside = [x for k, x in enumerate(inside) if k not in edge]
    matches = align_lines([anchor(n, l) for n, l in inside], main) if inside else []
    info = {"page": target, "lines": 0, "approved": 0, "suggested": 0, "likely": 0, "unmatched": 0, "changed": 0, "outside": 0}
    matches = _local_fix(matches, [normalize(anchor(n, l)) for n, l in inside], main)
    matches = [_trimmed(m, normalize(anchor(n, l))) for (n, l), m in zip(inside, matches)]
    matches = _refit(matches, [normalize(anchor(n, l)) for n, l in inside], main)
    for (n, l), m in zip(inside, matches):
        if n == target:
            _assign(l, m, info)
    away = [(n, l) for n, l in order[first:last + 1] if n in absent] + edge_lines
    info["absent"] = target in absent
    for n, l in order[:first] + order[last + 1:] + away:
        if n == target:
            info["outside"] += 1
            before = (l["text"], l["status"])
            if l["source"] == "engine" and l.get("engine_text") is not None:
                l["text"], l["status"] = l["engine_text"], "pending"
            info["changed"] += (l["text"], l["status"]) != before
    return info


def _local_fix(matches: list, seens: list[str], main: str) -> list:
    """Lines whose chunk is not their text (much longer than what the engine read, or far from
    it) look for their text in the transcription near where the chunk is: next to a stretch of
    text that is on no line, the line before often takes this line's words, and this line is left
    with the stretch. The best match within 300 letters of the chunk (rapidfuzz
    partial_ratio_alignment, whole words) is taken, if it scores 70 or more; the line stays for
    checking."""
    from dataclasses import replace

    from rapidfuzz import fuzz

    out, at = [], 0
    for m, seen in zip(matches, seens):
        pos = main.find(m.text, at) if m.text else -1
        if pos >= 0:
            at = pos + len(m.text)
        bad = m.text and len(seen) >= 12 and (len(m.text) > 1.5 * len(seen) or (m.cer is not None and m.cer > 0.6))
        if not bad:
            out.append(m)
            continue
        base = pos if pos >= 0 else at
        lo, hi = max(0, base - 300), min(len(main), base + len(m.text) + 300)
        al = fuzz.partial_ratio_alignment(seen, main[lo:hi])
        if al.score < 70:
            out.append(m)
            continue
        a, b = lo + al.dest_start, lo + al.dest_end
        a = main.rfind(" ", 0, a) + 1
        end = main.find(" ", b)
        b = len(main) if end < 0 else end
        out.append(replace(m, text=main[a:b].strip(), confident=False, likely=False))
    return out


def _trimmed(m, seen: str):
    """A chunk much longer than what the engine read on its line has text around it that is on
    no line (a page not scanned, a paragraph of the transcriber's): only the part that matches
    the line is kept, to whole words, and the line is left for checking."""
    if not m.text or len(seen) < 8 or len(m.text) <= 1.5 * len(seen):
        return m
    from dataclasses import replace

    from rapidfuzz import fuzz

    al = fuzz.partial_ratio_alignment(seen, m.text)
    if al.score < _LINE_SCORE:
        return m
    a, b = al.dest_start, al.dest_end
    a = m.text.rfind(" ", 0, a) + 1
    end = m.text.find(" ", b)
    b = len(m.text) if end < 0 else end
    return replace(m, text=m.text[a:b].strip(), confident=False, likely=False)


_SKIP_MIN = 3        # a skip over the file passes over three words or more (a paragraph of the other column)
_SKIP_COST = 1.2
_GAP_COST = 0.7


def _local_extract(seen: str, main: str) -> str | None:
    """The text of one line found by its own reading, word by word: a local alignment of what
    the engine read against the words of the file around where the reading is found, that may
    skip once or more over a run of file words (a paragraph of the other column: a commentary
    line whose text goes on after a stanza of the poem, Birdugo p. 2, 10.12.2026). Words of the
    file between matched words are kept (the engine missed them); skipped runs are left out.
    None when the reading is not found well enough."""
    from rapidfuzz import fuzz
    from rapidfuzz.distance import Levenshtein

    r = [w for w in seen.split() if any(c.isalpha() for c in w)]
    if len(r) < 3 or len(seen.replace(" ", "")) < _LINE_LETTERS:
        return None
    al = fuzz.partial_ratio_alignment(seen, main)
    if al.score < 50:
        return None
    reach = max(400, 3 * len(seen))
    a, b = max(0, al.dest_start - reach), min(len(main), al.dest_end + reach)
    a = main.rfind(" ", 0, a) + 1
    f = main[a:b].split()
    n, m = len(r), len(f)
    if not m:
        return None
    sim = [[2 * (1 - Levenshtein.normalized_distance(x, y)) - 1 for y in f] for x in r]
    H = [[0.0] * (m + 1) for _ in range(n + 1)]
    back: list[list[tuple | None]] = [[None] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        best_far, best_j = float("-inf"), -1  # the best H[i][j'] with j' <= j - _SKIP_MIN
        for j in range(1, m + 1):
            if j - _SKIP_MIN >= 0 and H[i][j - _SKIP_MIN] > best_far:
                best_far, best_j = H[i][j - _SKIP_MIN], j - _SKIP_MIN
            opts = [(0.0, None),
                    (H[i - 1][j - 1] + sim[i - 1][j - 1], ("d", i - 1, j - 1)),
                    (H[i - 1][j] - _GAP_COST, ("r", i - 1, j)),      # a word the engine read that is not in the file
                    (H[i][j - 1] - _GAP_COST, ("f", i, j - 1))]      # a word of the file the engine did not read
            if best_j >= 0:
                opts.append((best_far - _SKIP_COST, ("s", i, best_j)))  # skip file words best_j+1 .. j
            H[i][j], back[i][j] = max(opts, key=lambda o: o[0])
    bi, bj = max(((i, j) for i in range(n + 1) for j in range(m + 1)), key=lambda c: H[c[0]][c[1]])
    keep, matched = set(), 0
    i, j = bi, bj
    while back[i][j] is not None:
        kind, pi, pj = back[i][j]
        if kind == "d":
            keep.add(j - 1)
            matched += 1
        elif kind == "f":
            keep.add(j - 1)
        i, j = pi, pj
    if matched < 0.6 * n:
        return None
    return " ".join(f[k] for k in sorted(keep))


def _refit(matches: list, seens: list[str], main: str) -> list:
    """A line whose chunk is far from what the engine read (CER above 0.3, or a third longer or
    shorter) gets the text its own reading finds (_local_extract) instead, when that is much
    closer (by 0.1 at least). It is left for checking (not approved)."""
    from dataclasses import replace

    from .metrics import edit_distance

    out = []
    for m, seen in zip(matches, seens):
        if len(seen.replace(" ", "")) >= _LINE_LETTERS:
            cur = edit_distance(seen, normalize(m.text)) / len(seen) if m.text else 1.0
            ratio = len(normalize(m.text)) / len(seen) if m.text else 0.0
            if cur > 0.3 or not 0.75 <= ratio <= 1.33:
                cand = _local_extract(seen, main)
                if cand and edit_distance(seen, normalize(cand)) / len(seen) < cur - 0.1:
                    m = replace(m, text=cand, confident=False, likely=False)
        out.append(m)
    return out


def _assign(l: dict, m, info: dict) -> None:
    """Put an aligned chunk on a line: approved where the alignment is solid, pending
    otherwise; a line nothing fits gets back what the engine read, pending."""
    info["lines"] += 1
    before = (l["text"], l["status"])
    seen = normalize(l.get("engine_text") or l["text"])
    l.pop("unplaced", None)
    if m.text and l["source"] == "engine" and l.get("engine_text") and placement.far(m.text, l["engine_text"]):
        # The chunk is very far from what the engine read here: text of another line (the
        # split slipped, or the file has this place in another order). What the engine read
        # is a better start than another line's text; the line is flagged for the editor.
        info["unmatched"] += 1
        info["unplaced"] = info.get("unplaced", 0) + 1
        l["text"], l["status"], l["unplaced"] = l["engine_text"], "pending", True
        l.pop("likely", None)
    elif not m.text or len(m.text) > MAX_STRETCH * max(len(seen), 8):
        info["unmatched"] += 1
        if l["source"] == "engine" and l.get("engine_text"):
            l["text"], l["status"] = l["engine_text"], "pending"
        l.pop("likely", None)
    else:
        l["text"] = m.text
        l["status"] = "approved" if m.confident else "pending"
        info["approved" if m.confident else "suggested"] += 1
        l.pop("likely", None)
        if not m.confident and m.likely:
            l["likely"] = True
            info["likely"] = info.get("likely", 0) + 1
    info["changed"] += (l["text"], l["status"]) != before


MAX_PAGE_CHARS = 50_000


def apply_page(page: dict, text: str) -> dict:
    """Split a transcription of this one page (pasted by the person) over its lines, in their
    current order. The text is cleaned as an uploaded file is (page numbers, numbering,
    punctuation, notes in square brackets). What the engine read is the guide, and is never
    changed. Every main line of the page gets its text again, approved where the alignment is
    solid and pending otherwise; a line nothing fits gets back what the engine read."""
    main, notes, cleaning = clean(text)
    if _hebrew_letters(main) < 3:
        raise ValueError("לא נמצא טקסט עברי בטקסט שהודבק.")
    lines = [l for l in sorted(page["lines"], key=lambda l: l["order"]) if l["region"] == "main"]
    if not lines:
        raise ValueError("אין בעמוד הזה שורות טקסט לשבץ בהן.")
    # The pasted text may start in the middle of the page, or stop before its end.
    first, last, _ = text_span([l.get("engine_text") or l["text"] for l in lines], main)
    inside = lines[first:last + 1]
    matches = align_lines([l.get("engine_text") or l["text"] for l in inside], main)
    info = {"page": None, "lines": 0, "approved": 0, "suggested": 0, "likely": 0, "unmatched": 0, "changed": 0,
            "outside": len(lines) - len(inside)}
    used_until = 0
    for l, m in zip(inside, matches):
        if m.text:
            at = main.find(m.text, used_until)
            if at >= 0:
                used_until = at + len(m.text)
        _assign(l, m, info)
    leftover = main[used_until:].strip()
    info.update({"marks_removed": cleaning["marks_removed"], "numbering": cleaning["numbering"],
                 "page_numbers": cleaning["page_numbers"], "notes_in_brackets": len(notes),
                 "unused_tail_chars": len(leftover)})
    return info


# ---------------------------------------------------------------------------------------------
# The whole file: what the assistant (and the owner) need to fix a placement across the book.

_LEFT_OUT_SCORE = 60   # a paragraph left out at upload that scores this much is written on a scan
_CHUNK = 150           # letters of a left-out paragraph looked up at a time, to find its pages
_CHUNK_SCORE = 65      # a chunk that scores this much on a page is on that page
_FIX_BETTER = 0.1      # a waiting line keeps its text if it fits what the engine read this much better


def _page_reading(page: dict) -> str:
    return normalize(" ".join(l.get("engine_text") or l["text"] for l in sorted(page["lines"], key=lambda l: l["order"])
                              if l["region"] == "main"))


def file_check(pages: list[tuple[int, dict]], text: str, skip: frozenset[int] | set[int] = frozenset()) -> dict:
    """What the file and the pages say about the placement, for the whole book.

    - left_out: paragraphs the person left out at upload that are written on the scans after all
      (Birdugo, 13.12.2026: the commentary of p. 25-26 was left out, so those lines got no text,
      and the text after it was put on them). For each: its number in the file, its start, its
      letters, its score (as in mark_paragraphs_not_on_pages) and the pages it is on (each
      _CHUNK letters looked up in what the engine read on every page).
    - where: where each page's text is in the file (text_order), letters from-to.
    - problems: pages with lines whose text is far from what the engine read, or held back.
    """
    from rapidfuzz import fuzz

    main, _, cleaning = clean(text, skip)
    mark_paragraphs_not_on_pages(text, cleaning["paragraphs"], pages)
    raw = text.split("\n")
    readings = {n: _page_reading(p) for n, p in pages}
    left_out = []
    for p in cleaning["paragraphs"]:
        if not p["skipped"] or (p.get("on_pages") or 0) < _LEFT_OUT_SCORE:
            continue
        t, _, _ = clean(raw[p["i"]])
        found: list[int] = []
        for a in range(0, max(len(t) - _CHUNK // 3, 1), _CHUNK):
            piece = t[a:a + _CHUNK]
            best = max(((fuzz.partial_ratio(piece, r), n) for n, r in readings.items() if r), default=(0, None))
            if best[0] >= _CHUNK_SCORE and best[1] not in found:
                found.append(best[1])
        left_out.append({"paragraph": p["i"], "start": p["start"][:70], "letters": p["letters"],
                         "score": p["on_pages"], "pages": sorted(found)})
    in_text, where = text_order(pages, main) if _hebrew_letters(main) >= 20 else ([], [])
    problems = []
    for n, pg in pages:
        r = placement.page_report(pg)
        if r["suspect"]:
            problems.append({"page": n, "suspect": r["suspect"], "main": r["main"], "off": r["off"]})
    return {"left_out": left_out, "where": where, "order": in_text, "problems": problems,
            "skipped": sorted(skip), "letters": len(main)}


def fix_pages(pages: list[tuple[int, dict]], text: str, targets: list[int],
              skip: frozenset[int] | set[int] = frozenset(), marks: dict | None = None) -> list[dict]:
    """Split the file over these pages again (realign_page, page after page), in place, keeping
    what the person may have worked on: an approved line is never changed, and a waiting line
    keeps its text where it fits what the engine read clearly better than the new text (by
    _FIX_BETTER), unless it was held back or far from the reading, or is only what the engine
    read. So a line corrected by hand
    stays as it is, and the lines that got another line's text (or none) are fixed. Returns, per page: lines changed, approved lines that would have changed and were
    kept, waiting lines kept, held-back lines before and after, and a few examples (line number
    in reading order, text before and after)."""
    import copy

    from .metrics import edit_distance

    def cer(seen: str, t: str) -> float:
        return edit_distance(seen, normalize(t)) / len(seen)

    by_number = dict(pages)
    out = []
    for target in targets:
        page = by_number[target]
        work = copy.deepcopy(pages)
        realign_page(work, text, target, skip=skip, marks=marks)
        new = {l["id"]: l for l in dict(work)[target]["lines"]}
        lines = sorted(page["lines"], key=lambda l: l["order"])
        rep = {"page": target, "changed": 0, "kept_approved": 0, "kept": 0,
               "held_back_before": sum(bool(placement.suspect(l)) for l in lines), "examples": []}
        for k, l in enumerate(lines):
            n = new.get(l["id"])
            if l["region"] != "main" or n is None or n["text"] == l["text"]:
                continue
            if l["status"] == "approved":
                rep["kept_approved"] += 1
                continue
            seen = normalize(l.get("engine_text") or "")
            own = l["text"] != (l.get("engine_text") or "")  # not just what the engine read
            if seen and own and not placement.suspect(l) and cer(seen, l["text"]) < cer(seen, n["text"]) - _FIX_BETTER:
                rep["kept"] += 1
                if len(rep.setdefault("kept_examples", [])) < 12:
                    rep["kept_examples"].append({"line": k + 1, "now": l["text"][:90], "new": n["text"][:90]})
                continue
            before = l["text"]
            l["text"], l["status"] = n["text"], n["status"]
            for key in ("unplaced", "likely"):
                if n.get(key):
                    l[key] = n[key]
                else:
                    l.pop(key, None)
            rep["changed"] += 1
            if len(rep["examples"]) < 8:
                rep["examples"].append({"line": k + 1, "before": before[:90], "after": l["text"][:90]})
        rep["held_back_after"] = sum(bool(placement.suspect(l)) for l in lines)
        out.append(rep)
    return out
