"""Text written sideways (along the margin, as is common in letters), which the line finder
does not find: it looks for lines across the page, so a block of sideways writing comes out
as a heap of specks ("decoration") and nothing is read.

- speck_areas(): where the line finder left a heap of specks (lines it found but marked as
  not writing): the areas worth reading turned. (uncovered(), the ink no line covers, is kept
  for reports only: on these leaves show-through from the back and stains count as ink, a
  median of 36% "outside the lines" on fully proofread pages, 09.12.2026.)
- read_area(): one such area cut out, turned a quarter both ways, lines found and read in
  each turn; the turn that reads best is kept when it finds real lines. The lines come back
  in the page's own coordinates (baseline along the writing, so it runs up or down the page),
  marked as margin lines.
- add_sideways(): all of that for one page: new margin lines added, the specks inside the
  area that they replace removed. Nothing else on the page changes.

Measured on "Iggerot 2" page 13 (09.12.2026, check_region): the area at 52-80% across and
22-100% down gave 149 specks as it is, and 31 lines (12 of them longer than 40% of the area)
turned by 90 degrees.
"""

from __future__ import annotations

import statistics
from pathlib import Path

MIN_AREA_INK_LINES = 3.0     # an area is worth reading with at least this many lines' worth of ink
LONG_LINE = 0.4              # a found line this long (share of the area's width) is a real line
MIN_LONG_LINES = 2
MIN_CONFIDENCE = 0.75        # mean confidence of the words read in the turn that is kept
MIN_TURN_GAP = 0.15          # ... and how much better it reads than the other turn: writing
                             # read upright beats upside down; show-through from the back of the
                             # leaf or a stain reads badly both ways (page 13: 0.908 against 0.495)
MIN_SPECKS = 6               # specks found close together that make an area worth reading


def ink_mask(gray, window: int | None = None):
    """Ink: strokes darker than their surroundings (Sauvola's local threshold, k=0.2, R=128).
    A dark scan edge, a shadow or a stained page is not ink: it is about as dark as its
    surroundings (09.12.2026: Otsu on the whole page counted such areas, 80-98% "ink outside
    the lines" on most pages). numpy array of bool."""
    import numpy as np

    g = gray.astype(np.float64)
    H, W = g.shape
    win = window or max(31, (min(H, W) // 40) | 1)
    r = win // 2
    ii = np.pad(g, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    ii2 = np.pad(g * g, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    ys = np.arange(H)
    xs = np.arange(W)
    y0, y1 = np.clip(ys - r, 0, H), np.clip(ys + r + 1, 0, H)
    x0, x1 = np.clip(xs - r, 0, W), np.clip(xs + r + 1, 0, W)
    area = (y1 - y0)[:, None] * (x1 - x0)[None, :]
    box = lambda t: t[y1][:, x1] - t[y0][:, x1] - t[y1][:, x0] + t[y0][:, x0]
    mean = box(ii) / area
    var = np.maximum(box(ii2) / area - mean * mean, 0)
    thr = mean * (1 + 0.2 * (np.sqrt(var) / 128 - 1))
    return g < thr


def _lines_mask(lines: list[dict], W: int, H: int, grow: int):
    import numpy as np
    from PIL import Image, ImageDraw

    mk = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mk)
    for l in lines:
        pts = l.get("boundary") or []
        if len(pts) >= 3 and l.get("region") != "decoration":
            d.polygon([tuple(p) for p in pts], fill=255)
            if grow:
                d.line([tuple(p) for p in pts] + [tuple(pts[0])], fill=255, width=2 * grow)
    return np.asarray(mk) > 0


def typical_height(lines: list[dict]) -> int:
    hs = sorted(max(p[1] for p in l["boundary"]) - min(p[1] for p in l["boundary"])
                for l in lines if len(l.get("boundary") or []) >= 3 and l.get("region") != "decoration")
    return hs[len(hs) // 2] if hs else 60


def speck_areas(page: dict) -> list[dict]:
    """Where the line finder left a heap of specks: lines it found but marked as not writing
    ("decoration", read as nothing). Sideways writing comes out that way (Iggerot 2 page 13:
    34 specks). Specks within three line heights of each other form an area; an area of at
    least MIN_SPECKS, not already covered by sideways lines, is returned as a box (shares of the
    page, with a margin of one line height)."""
    from .layout import is_sideways

    W, H = page["image"]["width"], page["image"]["height"]
    lines = page.get("lines", [])
    th = typical_height(lines)
    specks = [l for l in lines if l.get("region") == "decoration" and l.get("source") == "engine"
              and len(l.get("boundary") or []) >= 3]
    side = [l for l in lines if l.get("region") != "decoration" and is_sideways(l)]
    boxes = [_bbox(l) for l in specks]
    near = 3 * th
    groups, seen = [], set()
    for i in range(len(boxes)):
        if i in seen:
            continue
        stack, members = [i], []
        seen.add(i)
        while stack:
            k = stack.pop()
            members.append(k)
            ax0, ay0, ax1, ay1 = boxes[k]
            for j in range(len(boxes)):
                if j in seen:
                    continue
                bx0, by0, bx1, by1 = boxes[j]
                if bx0 - ax1 < near and ax0 - bx1 < near and by0 - ay1 < near and ay0 - by1 < near:
                    seen.add(j)
                    stack.append(j)
        if len(members) >= MIN_SPECKS:
            groups.append(members)
    out = []
    for g in groups:
        x0 = max(0, min(boxes[k][0] for k in g) - th)
        y0 = max(0, min(boxes[k][1] for k in g) - th)
        x1 = min(W, max(boxes[k][2] for k in g) + th)
        y1 = min(H, max(boxes[k][3] for k in g) + th)
        # Already read: sideways lines over most of it.
        if any(_same_place({"boundary": [[x0, y0], [x1, y1]]}, s_, 0.3) or
               _same_place(s_, {"boundary": [[x0, y0], [x1, y1]]}, 0.8) for s_ in side):
            continue
        out.append({"box": [round(x0 / W, 4), round(x1 / W, 4), round(y0 / H, 4), round(y1 / H, 4)], "specks": len(g)})
    return sorted(out, key=lambda a: -a["specks"])


def uncovered(page: dict, image: Path) -> dict:
    """{"share": ink no line covers / all ink, "areas": [{"box": [x0, x1, y0, y1] as shares,
    "ink_lines": ink in it, counted in typical lines' worth}]} (largest first)."""
    import numpy as np
    from PIL import Image

    with Image.open(image) as im:
        gray = np.asarray(im.convert("L"), dtype=np.uint8)
    H, W = gray.shape
    ink = ink_mask(gray)
    lines = page.get("lines", [])
    th = typical_height(lines)
    free = ink & ~_lines_mask(lines, W, H, grow=3)
    total = int(ink.sum()) or 1
    # Gather the free ink on a coarse grid (cells of half a line), and join neighbouring cells.
    cell = max(8, th // 2)
    gh, gw = (H + cell - 1) // cell, (W + cell - 1) // cell
    pad = np.zeros((gh * cell, gw * cell), dtype=bool)
    pad[:H, :W] = free
    counts = pad.reshape(gh, cell, gw, cell).sum(axis=(1, 3))
    busy = counts > 0.02 * cell * cell
    seen = np.zeros_like(busy)
    # ink of one typical line: a line as tall as `th` across a third of the page, 8% inked
    line_ink = max(1.0, th * W / 3 * 0.08)
    areas = []
    for sy in range(gh):
        for sx in range(gw):
            if not busy[sy, sx] or seen[sy, sx]:
                continue
            stack, cells = [(sy, sx)], []
            seen[sy, sx] = True
            while stack:
                y, x = stack.pop()
                cells.append((y, x))
                for dy in (-2, -1, 0, 1, 2):
                    for dx in (-2, -1, 0, 1, 2):
                        ny, nx = y + dy, x + dx
                        if 0 <= ny < gh and 0 <= nx < gw and busy[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True
                            stack.append((ny, nx))
            amount = float(sum(counts[y, x] for y, x in cells))
            ys, xs = [c[0] for c in cells], [c[1] for c in cells]
            # A strip a few cells thin is the edge of the scan, a shadow or a fold, not writing.
            if amount / line_ink < MIN_AREA_INK_LINES or max(xs) - min(xs) < 4 or max(ys) - min(ys) < 4:
                continue
            areas.append({"box": [round(min(xs) * cell / W, 4), round(min(1.0, (max(xs) + 1) * cell / W), 4),
                                  round(min(ys) * cell / H, 4), round(min(1.0, (max(ys) + 1) * cell / H), 4)],
                          "ink_lines": round(amount / line_ink, 1)})
    areas.sort(key=lambda a: -a["ink_lines"])
    # Share of the ink in blocks no line covers (thin strips and single specks left out).
    in_areas = sum(a["ink_lines"] for a in areas) * line_ink
    return {"share": round(min(1.0, in_areas / total), 4), "free_share": round(float(free.sum()) / total, 4),
            "areas": areas, "typical_height": th}


def to_page(points, turn: int, cw: int, ch: int, ox: int, oy: int) -> list[list[int]]:
    """Points found in the area turned by `turn` degrees counter-clockwise (PIL's rotate with
    expand) back to the page: the area was cw x ch at (ox, oy)."""
    out = []
    for X, Y in points:
        if turn == 90:
            x, y = cw - Y, X
        elif turn == 270:
            x, y = Y, ch - X
        elif turn == 180:
            x, y = cw - X, ch - Y
        else:
            x, y = X, Y
        out.append([int(round(x + ox)), int(round(y + oy))])
    return out


def _box_to_page(box, turn, cw, ch, ox, oy):
    x, y, w, h = box
    pts = to_page([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], turn, cw, ch, ox, oy)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)]


def read_area(image: Path, box: list[float], model: Path, work: Path, *, model_version: str,
              threads: int = 2, device: str = "cpu") -> dict:
    """Cut the area out (with a margin), turn it a quarter each way, find and read lines in
    each turn, and keep the turn that reads best if it finds real lines. Returns
    {"turn", "scores", "lines": [page lines, margin, pending]}."""
    from PIL import Image

    from . import pagejson as pj
    from .recognize import recognize_page

    work.mkdir(parents=True, exist_ok=True)
    with Image.open(image) as im:
        W, H = im.size
        mx, my = int(0.01 * W), int(0.01 * H)
        ox, oy = max(0, int(box[0] * W) - mx), max(0, int(box[2] * H) - my)
        ex, ey = min(W, int(box[1] * W) + mx), min(H, int(box[3] * H) + my)
        crop = im.convert("RGB").crop((ox, oy, ex, ey))
    cw, ch = crop.size
    scores, found = {}, {}
    for turn in (90, 270):
        f = work / f"turn{turn}.jpg"
        crop.rotate(turn, expand=True, fillcolor="white").save(f, quality=95)
        alto = work / f"turn{turn}.xml"
        recognize_page(f, alto, model, threads=threads, device=device, pad_strips=False)
        got = pj.from_kraken_alto(alto.read_text(encoding="utf-8"), f.name, model_version)
        rw = got["image"]["width"] or 1
        lines = [l for l in got["lines"] if l.get("region") != "decoration" and l.get("baseline")]
        long_ = [l for l in lines if (max(p[0] for p in l["baseline"]) - min(p[0] for p in l["baseline"])) / rw >= LONG_LINE]
        confs = [w["confidence"] for l in long_ for w in l.get("words") or [] if w.get("confidence") is not None]
        conf = statistics.mean(confs) if confs else 0.0
        scores[turn] = {"lines": len(lines), "long": len(long_), "confidence": round(conf, 3)}
        found[turn] = long_
    best = max(scores, key=lambda t: (scores[t]["long"] >= MIN_LONG_LINES, scores[t]["confidence"], scores[t]["long"]))
    other = 270 if best == 90 else 90
    if (scores[best]["long"] < MIN_LONG_LINES or scores[best]["confidence"] < MIN_CONFIDENCE
            or scores[best]["confidence"] - scores[other]["confidence"] < MIN_TURN_GAP):
        return {"turn": None, "scores": scores, "lines": []}
    out = []
    for l in found[best]:
        words = [dict(w, box=_box_to_page(w["box"], best, cw, ch, ox, oy)) if w.get("box") else w
                 for w in l.get("words") or []]
        out.append(dict(l, region="margin", baseline=to_page(l["baseline"], best, cw, ch, ox, oy),
                        boundary=to_page(l["boundary"], best, cw, ch, ox, oy), words=words,
                        status="pending", source="engine"))
    return {"turn": best, "scores": scores, "lines": out}


def _bbox(l: dict) -> tuple[float, float, float, float]:
    pts = l.get("boundary") or l.get("baseline") or [[0, 0]]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _same_place(a: dict, b: dict, share: float = 0.5) -> bool:
    """Whether b covers at least `share` of a's box."""
    ax0, ay0, ax1, ay1 = _bbox(a)
    bx0, by0, bx1, by1 = _bbox(b)
    w, h = min(ax1, bx1) - max(ax0, bx0), min(ay1, by1) - max(ay0, by0)
    return w > 0 and h > 0 and w * h >= share * max(1.0, (ax1 - ax0) * (ay1 - ay0))


def drop_repeated_margin_lines(page: dict) -> int:
    """Margin lines laid twice at the same place (read twice): the later copy goes, if nobody
    worked on it. Returns how many went."""
    lines = sorted(page["lines"], key=lambda l: l["order"])
    keep, gone = [], 0
    for l in lines:
        if (l.get("region") == "margin" and l.get("source") == "engine" and l.get("status") == "pending"
                and (l.get("text") or "") == (l.get("engine_text") or "")
                and any(o.get("region") == "margin" and (_same_place(l, o, 0.75) or _same_place(o, l, 0.75))
                        for o in keep)):
            gone += 1
            continue
        keep.append(l)
    if gone:
        page["lines"] = keep
    return gone


def _inside(l: dict, box_px: tuple[int, int, int, int]) -> bool:
    pts = l.get("boundary") or l.get("baseline") or []
    if not pts:
        return False
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    x0, x1, y0, y1 = box_px
    return x0 <= cx <= x1 and y0 <= cy <= y1


def add_sideways(page: dict, image: Path, model: Path, work: Path, *, model_version: str,
                 threads: int = 2, device: str = "cpu", max_areas: int = 3) -> dict:
    """Read the sideways writing on a page and add it as margin lines, in place. The specks
    (engine "decoration" lines nobody touched) inside an area that was read are removed:
    they were bits of that writing. Returns a report (numbers only)."""
    from . import pagejson as pj

    W, H = page["image"]["width"], page["image"]["height"]
    areas = speck_areas(page)
    report = {"areas": [], "added": 0, "specks_removed": 0}
    new_lines, drop = [], set()
    for k, a in enumerate(areas[:max_areas]):
        r = read_area(image, a["box"], model, work / f"area{k}", model_version=model_version,
                      threads=threads, device=device)
        report["areas"].append({"box": a["box"], "specks": a["specks"], "turn": r["turn"], "scores": r["scores"],
                                "lines": len(r["lines"])})
        if not r["lines"]:
            continue
        x0, x1, y0, y1 = a["box"]
        box_px = (int(x0 * W), int(x1 * W), int(y0 * H), int(y1 * H))
        drop |= {l["id"] for l in page["lines"] if l.get("region") == "decoration" and l.get("source") == "engine"
                 and l.get("status") == "pending" and _inside(l, box_px)}
        new_lines += r["lines"]
    # A line already on the page at that place (read earlier, or drawn by hand) is not added again.
    before = len(new_lines)
    new_lines = [l for l in new_lines if not any(_same_place(l, o) for o in page["lines"] if o.get("region") != "decoration")]
    report["already_there"] = before - len(new_lines)
    if not new_lines:
        return report
    report["specks_removed"] = len(drop)
    kept = [l for l in page["lines"] if l["id"] not in drop]
    taken = {l["id"] for l in kept}
    for l in new_lines:
        while l["id"] in taken:
            l["id"] = pj.new_line_id()
        taken.add(l["id"])
    from .layout import reading_order

    page["lines"] = reading_order(kept + new_lines)
    report["added"] = len(new_lines)
    return report
