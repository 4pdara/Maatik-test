"""Page layout helpers that need nothing but the standard library.

- column_order(): reading order of a scan: its pages, their columns and windows (block_order).
- furniture_lines(): running heads, page numbers and catchwords.
- reading_order(): the order the engine stores, using column_order().
"""

from __future__ import annotations


def _xspan(l: dict) -> tuple[float, float]:
    pts = l.get("boundary") or l["baseline"]
    xs = [p[0] for p in pts]
    return min(xs), max(xs)


def fold(lines: list[dict]) -> float | None:
    """The fold of a scan of two pages side by side: an x between 30% and 70% of the text's
    width that no line crosses, with a band at least 1.5% of the width empty around it and five
    lines or more on each side. None for a single page. Same rule as web geometry.ts foldX."""
    body = [l for l in lines if l.get("region") != "decoration" and len(l.get("baseline") or []) >= 1]
    if len(body) < 10:
        return None
    spans = [_xspan(l) for l in body]
    lo, hi = min(a for a, _ in spans), max(b for _, b in spans)
    W = max(hi - lo, 1)
    step = max(2, round(W / 400))
    best, start = None, None
    x = lo + 0.3 * W
    while x <= lo + 0.7 * W + step:
        free = x <= lo + 0.7 * W and not any(a < x < b for a, b in spans)
        if free and start is None:
            start = x
        if not free and start is not None:
            width = x - start
            if best is None or width > best[1]:
                best = ((start + x - step) / 2, width)
            start = None
        x += step
    if best is None or best[1] < 0.015 * W:
        return None
    X = best[0]
    right = sum(a >= X for a, _ in spans)
    left = sum(b <= X for _, b in spans)
    return X if right >= 5 and left >= 5 else None


def pages_of_scan(lines: list[dict]) -> list[list[dict]]:
    """The lines of each page of the scan, right page first (one group for a single page)."""
    X = fold(lines)
    if X is None:
        return [lines]
    right = [l for l in lines if sum(_xspan(l)) / 2 >= X]
    ids = {id(l) for l in right}
    return [right, [l for l in lines if id(l) not in ids]]


def column_order(lines: list[dict], full_width: float = 0.75) -> list[dict]:
    """Reading order of the text lines of a scan: each page of the scan (two pages side by side:
    Birdugo, 09.12.2026), the right page first, each by block_order. Page numbers and catchwords
    (region folio / catchword) go above or below their page's text by where they stand; notes
    in the margin (region margin) after their page's text. `full_width` is kept for callers;
    the columns are found by block_order."""
    core = [l for l in lines if l.get("region") not in _ASIDE]
    if not core:
        return sorted(lines, key=_y)
    X = fold(core)
    if X is None:
        pages = [lines]
    else:
        right = [l for l in lines if sum(_xspan(l)) / 2 >= X]
        ids = {id(l) for l in right}
        pages = [right, [l for l in lines if id(l) not in ids]]
    spacing = _spacing(core)
    out: list[dict] = []
    for page in pages:
        text = [l for l in page if l.get("region") not in _ASIDE]
        if not text:
            out.extend(sorted(page, key=_y))
            continue
        top, bottom = min(_y(l) for l in text), max(_y(l) for l in text)
        furn = [l for l in page if l.get("region") in ("folio", "catchword")]
        above = sorted((l for l in furn if _y(l) < (top + bottom) / 2), key=_y)
        below = sorted((l for l in furn if _y(l) >= (top + bottom) / 2), key=_y)
        margin = sorted((l for l in page if l.get("region") == "margin"), key=_y)
        out += above + block_order(text, spacing) + margin + below
    return out


# Lines that are not running text: placed around the text, never used to find the columns.
_ASIDE = ("folio", "catchword", "margin")


def _box(l: dict) -> tuple[float, float]:
    return _xspan(l)


def _y(l: dict) -> float:
    """The height of a line: the middle of its baseline (the boundary if it has none)."""
    pts = l.get("baseline") or l.get("boundary") or [[0, 0]]
    return sum(p[1] for p in pts) / len(pts)


def _y_at(l: dict, x: float) -> float:
    """The height of a line's baseline at x (its nearest end outside it): a slanted scan."""
    pts = sorted(l.get("baseline") or l.get("boundary") or [[0, 0]], key=lambda p: p[0])
    if x <= pts[0][0]:
        return pts[0][1]
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        if ax <= x <= bx:
            return ay + (x - ax) / max(bx - ax, 1) * (by - ay)
    return pts[-1][1]


def _spacing(lines: list[dict]) -> float:
    """The usual distance between one row of writing and the next: for each line, the nearest
    line below it in the same place across (columns side by side do not count), the median."""
    spans = [_xspan(l) for l in lines]
    ys = [_y(l) for l in lines]
    steps = []
    for i in range(len(lines)):
        a, b = spans[i]
        below = [ys[j] - ys[i] for j in range(len(lines))
                 if ys[j] - ys[i] > 8 and min(b, spans[j][1]) - max(a, spans[j][0]) > 0.3 * min(b - a, spans[j][1] - spans[j][0])]
        if below:
            steps.append(min(below))
    if not steps:
        return 60.0
    steps.sort()
    return max(steps[len(steps) // 2], 12.0)


def _ydiff(a: dict, b: dict) -> float:
    """How far a's writing is below b's where they meet: at the middle of the part they share
    across, or, side by side, at their facing ends (a slanted scan lowers one end of a row)."""
    (a0, a1), (b0, b1) = _xspan(a), _xspan(b)
    lo, hi = max(a0, b0), min(a1, b1)
    if hi > lo:
        x = (lo + hi) / 2
        return _y_at(a, x) - _y_at(b, x)
    if a0 >= b1:
        return _y_at(a, a0) - _y_at(b, b1)
    return _y_at(a, a1) - _y_at(b, b0)


def _overlaps(a: dict, b: dict) -> bool:
    (a0, a1), (b0, b1) = _xspan(a), _xspan(b)
    return min(a1, b1) - max(a0, b0) > 0.3 * min(a1 - a0, b1 - b0)


def rows_order(lines: list[dict], spacing: float) -> list[dict]:
    """Top to bottom by rows; pieces of one row (side by side, at the same height) right to left.
    Heights are compared where two lines meet, so a slanted row stays one row."""
    import functools

    def cmp(a, b):
        d = _ydiff(a, b) if _overlaps(a, b) else _y(a) - _y(b)
        return (d > 0) - (d < 0)
    out, row = [], []
    for l in sorted(sorted(lines, key=_y), key=functools.cmp_to_key(cmp)):
        if row:
            near = min(row, key=lambda q: abs(sum(_xspan(q)) - sum(_xspan(l))))
            if any(_overlaps(l, q) for q in row) or abs(_ydiff(l, near)) > 0.45 * spacing:
                out += sorted(row, key=lambda q: -sum(_xspan(q)))
                row = []
        row.append(l)
    return out + sorted(row, key=lambda q: -sum(_xspan(q)))


def find_gutter(lines: list[dict], spacing: float) -> float | None:
    """The x of a gap between columns (or between a column and a window beside it): where
    pieces side by side on one row leave a gap at the same x on three rows or more (as
    columns.gutter_exact and geometry.ts gutterX: two rows can be two lines broken apart), or on
    two rows next to each other when both edges of the gap line up and every piece beside it is
    a real column's width (a window of two lines beside the text, as in Birdugo). Of all such
    gaps, the one fewest lines run across, then the one most rows show. None for one column."""
    if len(lines) < 6:
        return None
    spans = [_xspan(l) for l in lines]
    ys = [_y(l) for l in lines]
    lo, hi = min(a for a, _ in spans), max(b for _, b in spans)
    W = max(hi - lo, 1)
    # Gaps between neighbours on a row: (left end of the gap, right end, row height).
    gaps = []
    order = sorted(range(len(lines)), key=lambda i: ys[i])
    for n, i in enumerate(order):
        for j in order[n + 1:]:
            if ys[j] - ys[i] > 0.45 * spacing:
                break
            (a1, b1), (a2, b2) = spans[i], spans[j]
            if a1 > a2:
                (a1, b1), (a2, b2) = (a2, b2), (a1, b1)
            if a2 - b1 < -0.01 * W:
                continue
            if any(k not in (i, j) and abs(ys[k] - ys[i]) <= 0.45 * spacing and spans[k][0] < a2 and spans[k][1] > b1
                   for k in range(len(lines))):
                continue  # not neighbours: a third piece lies between them
            gaps.append((b1, a2, (ys[i] + ys[j]) / 2, min(b1 - a1, b2 - a2)))
    if len(gaps) < 2:
        return None
    best = None
    reach = _reach(spans)
    for g0, g1, _, _ in gaps:
        x = (g0 + g1) / 2
        rows = {round(g[2] / (0.5 * spacing)) for g in gaps if g[0] - 0.01 * W <= x <= g[1] + 0.01 * W}
        if len(rows) < 3:
            at = [g for g in gaps if g[0] - 0.04 * W <= x <= g[1] + 0.04 * W]
            rows = {round(g[2] / (0.5 * spacing)) for g in at}
            if len(rows) != 2 or len(at) != 2:
                continue
            r0, r1 = sorted(rows)
            if not (r1 - r0 <= 3 and all(g[3] >= 0.15 * W for g in at)
                    and abs(at[0][0] - at[1][0]) <= 0.04 * W and abs(at[0][1] - at[1][1]) <= 0.04 * W):
                continue
        cross = sum(a < x - reach and b > x + reach for a, b in spans)
        key = (cross, -len(rows))
        if best is None or key < best[0]:
            best = (key, x)
    return None if best is None else best[1]


def _reach(spans: list[tuple[float, float]]) -> float:
    """How far past a gap a line must reach, on both sides, to run across it: a line of one
    column that sticks out a little into the gap does not (Toledano 8, 13.12.2026)."""
    lo, hi = min(a for a, _ in spans), max(b for _, b in spans)
    widths = sorted(b - a for a, b in spans)
    return max(0.01 * (hi - lo), 0.08 * widths[len(widths) // 2])


def block_order(lines: list[dict], spacing: float | None = None, _depth: int = 0) -> list[dict]:
    """Reading order of the text lines of one page, right to left and top to bottom (RTL).

    Kraken orders lines top to bottom, which interleaves side-by-side columns. Where the page
    has a gap between columns (find_gutter), the lines that run across it (a heading over both
    columns, a full line above or below them, a line across a window) cut the page into bands
    one above the other; in each band the part right of the gap is read before the part left of
    it, and each part is ordered the same way again (a window inside a column, two columns in
    part of a page). A narrow strip of notes beside the text is read after the text, on either
    side. With no gap: rows top to bottom, pieces of a row right to left.
    """
    if spacing is None:
        spacing = _spacing(lines)
    X = find_gutter(lines, spacing) if _depth < 8 else None
    if X is None:
        return rows_order(lines, spacing)
    tol = _reach([_xspan(l) for l in lines])
    across = sorted((l for l in lines if _xspan(l)[0] < X - tol and _xspan(l)[1] > X + tol), key=_y)
    rest = [l for l in lines if not any(l is a for a in across)]
    bands: list[list[dict]] = [[] for _ in range(len(across) + 1)]
    for l in rest:
        cx = sum(_xspan(l)) / 2
        bands[sum(_y_at(a, cx) < _y(l) for a in across)].append(l)
    out: list[dict] = []
    for k, band in enumerate(bands):
        right = [l for l in band if sum(_xspan(l)) / 2 >= X]
        left = [l for l in band if sum(_xspan(l)) / 2 < X]
        parts = [right, left]
        if right and left:
            wr = max(_xspan(l)[1] for l in right) - min(_xspan(l)[0] for l in right)
            wl = max(_xspan(l)[1] for l in left) - min(_xspan(l)[0] for l in left)
            if wr < 0.35 * wl:      # notes in the right margin: after the text beside them
                parts = [left, right]
        for part in parts:
            if part:
                out += block_order(part, spacing, _depth + 1) if len(part) < len(lines) else rows_order(part, spacing)
        if k < len(across):
            out.append(across[k])
    return out


def furniture_lines(lines: list[dict], narrow: float = 0.3) -> set[str]:
    """Ids of page furniture: running head, page number, catchword.

    Narrow lines above the first wide line or below the last wide line. A
    transcription usually leaves them out (the catchword repeats the first word
    of the next page), so they are kept out of the alignment.
    """
    if not lines:
        return set()

    def xr(l):
        pts = l["boundary"] or l["baseline"]
        xs = [p[0] for p in pts]
        return min(xs), max(xs)

    def y(l):
        return min(p[1] for p in l["baseline"])

    lefts = sorted(xr(l)[0] for l in lines)
    rights = sorted(xr(l)[1] for l in lines)
    width = max(rights[(len(rights) * 9) // 10] - lefts[len(lefts) // 10], 1)
    wide = [l for l in lines if (xr(l)[1] - xr(l)[0]) >= 0.6 * width]
    if not wide:
        return set()
    top, bottom = min(y(l) for l in wide), max(y(l) for l in wide)
    return {l["id"] for l in lines
            if (xr(l)[1] - xr(l)[0]) < narrow * width and (y(l) < top or y(l) > bottom)}


_FOLIO_MAX_CHARS = 5


def furniture_kinds(lines: list[dict]) -> dict[str, str]:
    """Page furniture by kind: {line id: "heading" | "folio" | "catchword"}.

    Uses furniture_lines() (narrow lines above or below the text block). Above the text: a
    short one with no space (a page or folio number such as "רמא" or "12") is "folio", any
    other is the running "heading". Below the text: "catchword" (the first word of the next
    page), unless it is short and a number. A guess for the person to correct in the editor.
    """
    ids = furniture_lines(lines)
    if not ids:
        return {}
    body = [l for l in lines if l["id"] not in ids]
    top = min((min(p[1] for p in l["baseline"]) for l in body), default=0)
    out = {}
    for l in lines:
        if l["id"] not in ids:
            continue
        text = (l.get("engine_text") or l.get("text") or "").strip()
        short_number = (len(text) <= _FOLIO_MAX_CHARS and " " not in text
                        and (text.isdigit() or not any(ch in text for ch in "םןץףך")))
        above = min(p[1] for p in l["baseline"]) < top
        if above:
            out[l["id"]] = "folio" if short_number and len(text) <= 4 else "heading"
        else:
            out[l["id"]] = "folio" if text.isdigit() else "catchword"
    return out


def is_sideways(line: dict) -> bool:
    """A line written up or down the page: its baseline runs more down than across."""
    b = line.get("baseline") or []
    return len(b) >= 2 and abs(b[-1][1] - b[0][1]) > abs(b[-1][0] - b[0][0])


def attached_to(line: dict, ids: set) -> str | None:
    """The line a word between the lines belongs to ("of"), if it is still on the page."""
    of = line.get("of")
    return of if line.get("region") == "interlinear" and of in ids and of != line.get("id") else None


def after_their_line(lines: list[dict]) -> list[dict]:
    """The lines in the same order, except that a word between the lines that belongs to a line
    ("of", maatik_engine.wrap.left_out) comes right after that line; "order" renumbered."""
    ids = {l["id"] for l in lines}
    attached: dict[str, list[dict]] = {}
    for l in lines:
        of = attached_to(l, ids)
        if of:
            attached.setdefault(of, []).append(l)
    out: list[dict] = []
    placed: set[str] = set()

    def put(l):
        if l["id"] in placed:
            return
        placed.add(l["id"])
        out.append(l)
        for a in attached.get(l["id"], []):
            put(a)

    for l in lines:
        if not attached_to(l, ids):
            put(l)
    for l in lines:  # attached in a loop (a word of a word ...): kept where it was
        if l["id"] not in placed:
            placed.add(l["id"])
            out.append(l)
    for i, l in enumerate(out):
        l["order"] = i
    return out


def reading_order(lines: list[dict]) -> list[dict]:
    """Return the lines in reading order with their "order" field renumbered.

    Kraken orders lines top to bottom, which interleaves two columns; this puts
    the right column before the left one. Lines without geometry keep their
    relative place at the end.
    """
    placed = [l for l in lines if (l.get("boundary") or l.get("baseline")) and l.get("baseline")]
    rest = [l for l in lines if l not in placed]
    # Specks and stray marks (region "decoration") neither decide the columns nor come first:
    # they go after the text, top to bottom.
    # Lines written up or down the page (sideways writing in a margin) come after the text,
    # in the order they already have; they neither decide the columns nor break them.
    sideways = [l for l in placed if l.get("region") != "decoration" and is_sideways(l)]
    text = [l for l in placed if l.get("region") != "decoration" and not is_sideways(l)]
    decor = sorted((l for l in placed if l.get("region") == "decoration"), key=lambda l: min(p[1] for p in l["baseline"]))
    ordered = column_order(text) + sideways + decor + rest
    # A word between the lines that belongs to a line comes right after it.
    return after_their_line(ordered)
