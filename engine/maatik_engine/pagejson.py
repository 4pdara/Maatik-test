"""Page JSON (the source of truth, schema_version 1) and ALTO conversion.

See docs/SPEC.md, "מבנה הנתונים". Three conversions:

- from_kraken_alto(): engine output (Kraken ALTO) -> new page JSON.
- to_alto(): page JSON -> ALTO 4. Kraken/ketos can train from it, and it
  carries every page-JSON field, so from_alto(to_alto(p)) == p (tested).
- from_alto(): ALTO written by to_alto() -> page JSON.

Fields that ALTO has no place for (line id, status, source, engine text, word
alternatives, LLM suggestion, ...) travel in one ALTO <OtherTag TYPE="maatik">
per line, as compact JSON in its DESCRIPTION, referenced from the line's TAGREFS.
"""

from __future__ import annotations

import json
import re
import unicodedata
import uuid
import xml.etree.ElementTree as ET
from copy import deepcopy

from .layout import reading_order
from . import textmarks

SCHEMA_VERSION = 1
ALTO_NS = "http://www.loc.gov/standards/alto/ns-v4#"
REGIONS = ("main", "margin", "interlinear", "heading", "folio", "catchword", "decoration", "signature")
# Page furniture: on the page, but not part of the running text that is delivered.
FURNITURE = ("folio", "catchword")
# Found as a line but is not writing (an ornament, a frame, a stain): never text, never trained on.
NOT_TEXT = ("decoration",)
# A signature (a name, often with a drawing, upright or slanted): part of the delivered text,
# marked as a signature, but not a line of running writing, so it never teaches the model.
SIGNATURE = ("signature",)
# A found "line" narrower than this share of the page with at most this many letters read is noise.
NOISE_MAX_WIDTH = 0.10
NOISE_MAX_LETTERS = 2
# Pieces of signatures, flourishes and blots under or beside the writing (measured on a letter
# whose 12 real lines are followed by 31 such "lines" of 3-14 letters, 3-15% of the page wide):
# a line is a stray mark when, measured against the page's real lines (those with at least
# STRAY_REF_LETTERS letters), it is narrower than STRAY_MAX_REL_WIDTH of their median width,
# has at most STRAY_MAX_LETTERS letters and does not start at their right edge (within
# STRAY_ALIGN of the page width). Kept as text all the same: anything above the first real line
# (a heading, a page number, a ב"ה), and a piece inside the block that ends where the lines end
# or sits at the height of a real line (a line split by a window). Measured on every page in the Volume against the lines people
# had approved (see STATUS.md).
STRAY_REF_LETTERS = 20
STRAY_MIN_REFS = 2
STRAY_MAX_REL_WIDTH = 0.20
STRAY_MAX_LETTERS = 14
STRAY_ALIGN = 0.015
UNSURE_BELOW = 0.8

ET.register_namespace("", ALTO_NS)
_N = "{%s}" % ALTO_NS


def new_line_id() -> str:
    return "l_" + uuid.uuid4().hex[:12]


def _pairs(points: str) -> list[list[int]]:
    v = [int(round(float(t))) for t in points.replace(",", " ").split()]
    return [[v[i], v[i + 1]] for i in range(0, len(v) - 1, 2)]


def _flat(pairs: list[list[int]]) -> str:
    return " ".join(f"{x} {y}" for x, y in pairs)


def _bbox(pairs: list[list[int]]) -> tuple[int, int, int, int]:
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


# ---------------------------------------------------------------- from Kraken


def _kraken_words(tl) -> list[dict]:
    """The words Kraken read on one ALTO TextLine, with confidences and boxes."""
    words = []
    for s in tl.findall(f"{_N}String"):
        wc = s.get("WC")
        box = None
        if s.get("HPOS") is not None:
            box = [int(float(s.get(k))) for k in ("HPOS", "VPOS", "WIDTH", "HEIGHT")]
        words.append({
            "text": _nfc(s.get("CONTENT", "")),
            "confidence": round(float(wc), 4) if wc is not None else None,
            "box": box,
            "alternatives": [],
            "doubtful": wc is not None and float(wc) < UNSURE_BELOW,
        })
    return words


def kraken_words_by_line_id(alto_xml: str | bytes) -> dict[str, list[dict]]:
    """Kraken's words per line id, from an ALTO it wrote for lines we gave it (ids kept)."""
    root = ET.fromstring(alto_xml)
    return {tl.get("ID"): _kraken_words(tl) for tl in root.iter(f"{_N}TextLine")}


def reading_baseline(baseline: list) -> list:
    """A baseline in the order Kraken reads along it: from its left end to its right end.
    Kraken's line finder writes every baseline that way (5,990 of 5,997 engine lines,
    measured 09.12.2026, check_reread), also for Hebrew; recognition cuts the line image
    along the baseline from its first point, so a baseline written right to left gives a
    mirrored line, read as nothing or as nonsense (all 16 such lines, 09.12.2026)."""
    pts = [list(p) for p in baseline]
    if len(pts) < 2:
        return pts
    dx, dy = pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]
    # A line written up or down the page (sideways writing, read from a turned cut-out) keeps
    # its direction: it runs the way the writing goes.
    if abs(dy) > abs(dx):
        return pts
    return pts[::-1] if dx < 0 else pts


def rect_geometry(line: dict, x0: float, y0: float, x1: float, y1: float, width: int, height: int) -> dict:
    """New geometry for a line whose box the person dragged in the editor: the boundary is the
    box, and the baseline keeps its shape inside the box, stretched or cut to the box's sides,
    in the same writing direction as before. The box is clamped to the image."""
    c = lambda v, hi: int(round(max(0, min(hi, v))))
    x0, x1 = sorted((c(x0, width), c(x1, width)))
    y0, y1 = sorted((c(y0, height), c(y1, height)))
    if x1 - x0 < 8 or y1 - y0 < 8:
        raise ValueError("the box is too small")
    old = [list(p) for p in line.get("baseline") or []]
    pts = sorted(old, key=lambda p: p[0])
    default_y = y0 + 0.8 * (y1 - y0)

    def y_at(x: float) -> float:
        if not pts:
            return default_y
        if x <= pts[0][0]:
            return pts[0][1]
        if x >= pts[-1][0]:
            return pts[-1][1]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            if ax <= x <= bx:
                return ay if bx == ax else ay + (by - ay) * (x - ax) / (bx - ax)
        return default_y

    inside = [p for p in pts if x0 < p[0] < x1]
    base = [[x0, y_at(x0)], *inside, [x1, y_at(x1)]]
    base = [[int(x), c(y, height)] for x, y in base]
    # A baseline outside the box (the box was moved up or down) is put back inside it.
    base = [[x, min(max(y, y0 + (y1 - y0) // 2), y1)] for x, y in base]
    boundary = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    return {"baseline": reading_baseline(base), "boundary": boundary}


def quad_geometry(line: dict, quad: list, width: int, height: int) -> dict:
    """New geometry for a line whose frame the person shaped freely in the editor: four corners
    (top right, top left, bottom left, bottom right), each moved on its own, so the frame can
    be slanted or uneven. The boundary is the four corners; the baseline runs from the right
    edge to the left edge (the writing direction), four fifths of the way down each edge."""
    c = lambda v, hi: int(round(max(0, min(hi, v))))
    pts = [[c(x, width), c(y, height)] for x, y in quad]
    # Shoelace area: a frame folded onto itself or squeezed to a sliver is not a line.
    area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2
    if area < 64:
        raise ValueError("the frame is too small")
    tr, tl, bl, br = pts
    at = lambda top, bottom: [c(top[0] + 0.8 * (bottom[0] - top[0]), width), c(top[1] + 0.8 * (bottom[1] - top[1]), height)]
    return {"baseline": reading_baseline([at(tr, br), at(tl, bl)]), "boundary": pts}


def polygon_geometry(line: dict, polygon: list, width: int, height: int) -> dict:
    """New geometry for a line whose outline the person drew in the editor (the line's own
    outline with an area added around a word it missed, e.g. a word written large at the end of
    the line). The boundary is the drawn outline. The baseline stays where it was, stretched
    sideways (at the height of its end) to reach the outline's ends, so the recognition reads
    the added part as part of the line."""
    c = lambda v, hi: int(round(max(0, min(hi, v))))
    pts: list[list[int]] = []
    for x, y in polygon:
        p = [c(x, width), c(y, height)]
        if not pts or p != pts[-1]:
            pts.append(p)
    if len(pts) > 2 and pts[0] == pts[-1]:
        pts.pop()
    if len(pts) < 3:
        raise ValueError("the outline needs at least three points")
    area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2
    if area < 64:
        raise ValueError("the outline is too small")
    lo, hi = min(p[0] for p in pts), max(p[0] for p in pts)
    base = [[c(x, width), c(y, height)] for x, y in (line.get("baseline") or [])]
    if len(base) < 2:
        ys = [p[1] for p in pts]
        y = c(min(ys) + 0.8 * (max(ys) - min(ys)), height)
        return {"baseline": [[lo, y], [hi, y]], "boundary": pts}
    left_first = base[0][0] <= base[-1][0]
    left, right = (base[0], base[-1]) if left_first else (base[-1], base[0])
    if lo < left[0]:
        new = [lo, left[1]]
        base = [new] + base if left_first else base + [new]
    if hi > right[0]:
        new = [hi, right[1]]
        base = base + [new] if left_first else [new] + base
    return {"baseline": reading_baseline(base), "boundary": pts}


def baseline_geometry(line: dict, baseline: list, outline: list | None, width: int, height: int) -> dict:
    """New geometry for a line whose baseline the person moved (e.g. stretched to a word the
    line finder left out): the baseline as given, and the outline Kraken cut around it
    (recognize.outline_from_baseline), both kept inside the image."""
    base = clamp_points([[round(x), round(y)] for x, y in baseline], width, height)
    if len(base) < 2 or base[0] == base[-1]:
        raise ValueError("the baseline needs two different ends")
    if not outline:
        raise ValueError("לא הצלחתי לחתוך את השורה סביב הקו הזה. נסה להזיז את הקצה מעט, או צייר תוספת למסגרת.")
    pts = clamp_points(outline, width, height)
    area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2
    if area < 64:
        raise ValueError("the outline is too small")
    return {"baseline": reading_baseline(base), "boundary": pts}


def poor_lines(page: dict | None) -> bool:
    """Lines found badly: none at all, or most "lines" are slivers a few percent of the page wide
    (e.g. a strip of a page read before strips were padded). Worth reading the page again."""
    if not page:
        return False
    W = (page.get("image") or {}).get("width") or 0
    widths = []
    for l in page.get("lines", []):
        pts = l.get("boundary") or l.get("baseline") or []
        if pts:
            xs = [p[0] for p in pts]
            widths.append((max(xs) - min(xs)) / W if W else 0)
    if not widths:
        return True
    widths.sort()
    return len(widths) >= 3 and widths[len(widths) // 2] < 0.08


def apply_reread(line: dict, words: list[dict], model_version: str | None) -> dict:
    """A line read again by the engine (after its box was changed). What the engine read is
    replaced; the line's own text too, but only while it is still the engine's earlier reading
    and not approved: text a person typed or approved, or a transcription, is kept."""
    new_text = " ".join(w["text"] for w in words)
    untouched = line.get("status") != "approved" and (line.get("text") or "") == (line.get("engine_text") or "")
    out = dict(line, words=words, engine_text=new_text, model_version=model_version)
    if untouched:
        out["text"] = new_text
    return out


def clamp_points(pts: list, width: int, height: int) -> list[list[int]]:
    """Points moved inside the image. The line finder sometimes puts the outline of the lowest
    line a few pixels below the scan's edge; a point outside the image fails the save check."""
    return [[min(max(int(p[0]), 0), width), min(max(int(p[1]), 0), height)] for p in pts]


def from_kraken_alto(alto_xml: str | bytes, image_file: str, model_version: str) -> dict:
    """Build a fresh page from Kraken's recognition ALTO. Every line is pending."""
    root = ET.fromstring(alto_xml)
    page = root.find(f".//{_N}Page")
    W, H = int(float(page.get("WIDTH") or 0)), int(float(page.get("HEIGHT") or 0))
    inside = (lambda pts: clamp_points(pts, W, H)) if W and H else (lambda pts: pts)
    lines = []
    for order, tl in enumerate(root.iter(f"{_N}TextLine")):
        poly = tl.find(f"./{_N}Shape/{_N}Polygon")
        words = _kraken_words(tl)
        text = " ".join(w["text"] for w in words)
        lines.append({
            "id": new_line_id(),
            "order": order,
            "region": "main",
            "baseline": inside(_pairs(tl.get("BASELINE", ""))),
            "boundary": inside(_pairs(poly.get("POINTS", ""))) if poly is not None else [],
            "text": text,
            "words": words,
            "engine_text": text,
            "llm": None,
            "source": "engine",
            "status": "pending",
            "model_version": model_version,
        })
    # A signature the line finder found as a whole (a "signature" region, learned from marked
    # signatures, segtrain.py): the lines found inside it become one signature line.
    lines = join_signatures(lines, signature_areas(root), W, H, model_version)
    # A speck, a stain or the edge of the scan that the line finder took for a line: narrow and
    # with (almost) nothing read in it. It is kept, marked "decoration / not text", so it does
    # not get in the way of proofreading, the transcription or the reading order; the person
    # can turn it back into text.
    mark_not_text([l for l in lines if l["region"] != "signature"], float(page.get("WIDTH") or 0) or 1.0)
    # Kraken orders lines top to bottom, interleaving side-by-side columns.
    lines = reading_order(lines)
    return {
        "schema_version": SCHEMA_VERSION,
        "revision": 1,
        "image": {
            "file": image_file,
            "width": int(float(page.get("WIDTH"))),
            "height": int(float(page.get("HEIGHT"))),
        },
        "lines": lines,
    }


def signature_areas(root) -> list[list[list[int]]]:
    """The outlines of the regions Kraken's line finder marked "signature" in its ALTO (a
    TextBlock whose TAGREFS name a tag with LABEL "signature")."""
    labels = {t.get("ID"): (t.get("LABEL") or "") for t in root.iter(f"{_N}OtherTag")}
    out = []
    for tb in root.iter(f"{_N}TextBlock"):
        if not any(labels.get(r) == "signature" for r in (tb.get("TAGREFS") or "").split()):
            continue
        poly = tb.find(f"./{_N}Shape/{_N}Polygon")
        pts = _pairs(poly.get("POINTS", "")) if poly is not None else []
        if len(pts) < 3 and tb.get("WIDTH") is not None:
            x, y, w, h = (int(float(tb.get(k))) for k in ("HPOS", "VPOS", "WIDTH", "HEIGHT"))
            pts = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
        if len(pts) >= 3:
            out.append(pts)
    return out


# A found line belongs to a signature when this share of its box is inside the signature's box;
# a line mostly outside it (running text that only touches the signature) stays as it is.
SIGNATURE_LINE_INSIDE = 0.6
# Smaller than this share of the page (either way) is not a signature but a speck.
SIGNATURE_MIN_SIZE = 0.012
# Narrower than this share of the page width is not a signature. A signature is a name written
# out: on the 80 marked signatures (ms-20261213-6ac2) the narrowest is 0.055 of the page wide,
# and the real ones found on other letters are 0.062 and wider; what v5 found narrower than 0.05
# on other manuscripts (13.12.2026, inspect-signatures) was specks, ink marks and the page edge.
SIGNATURE_MIN_WIDTH = 0.05


def _box(pts: list) -> tuple[float, float, float, float]:
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def share_inside(inner: tuple, outer: tuple) -> float:
    """How much of box `inner` (x0, y0, x1, y1) lies inside box `outer`."""
    w = min(inner[2], outer[2]) - max(inner[0], outer[0])
    h = min(inner[3], outer[3]) - max(inner[1], outer[1])
    area = max(inner[2] - inner[0], 1) * max(inner[3] - inner[1], 1)
    return max(w, 0) * max(h, 0) / area


def join_signatures(lines: list[dict], areas: list[list], width: int, height: int,
                    model_version: str | None = None) -> list[dict]:
    """One signature line for each signature area: its outline is the area, its baseline runs
    across it at 80% of its height (left to right, as Kraken reads), and its text is what was
    read in the lines found inside it (top to bottom, right to left), which it replaces. An
    area with no line inside still gets a signature line, with no text: the signature is
    shown, and the person types it."""
    if not areas:
        return lines
    inside = (lambda pts: clamp_points(pts, width, height)) if width and height else (lambda pts: pts)
    rest = list(lines)
    out = []
    for area in areas:
        box = _box(area)
        if width and height and ((box[2] - box[0]) < max(SIGNATURE_MIN_SIZE, SIGNATURE_MIN_WIDTH) * width
                                 or (box[3] - box[1]) < SIGNATURE_MIN_SIZE * height):
            continue
        members = [l for l in rest if (l.get("boundary") or l.get("baseline"))
                   and share_inside(_box(l.get("boundary") or l["baseline"]), box) >= SIGNATURE_LINE_INSIDE]
        rest = [l for l in rest if l not in members]
        members.sort(key=lambda l: (round(_box(l.get("boundary") or l["baseline"])[1] / 40),
                                    -_box(l.get("boundary") or l["baseline"])[2]))
        text = " ".join(t for t in (l.get("engine_text") or l.get("text") or "" for l in members) if t)
        y = int(box[1] + 0.8 * (box[3] - box[1]))
        out.append({
            "id": new_line_id(),
            "order": 0,
            "region": "signature",
            "baseline": inside([[int(box[0]) + 2, y], [int(box[2]) - 2, y]]),
            "boundary": inside([list(p) for p in area]),
            "text": text,
            "words": [w for l in members for w in (l.get("words") or [])],
            "engine_text": text,
            "llm": None,
            "source": "engine",
            "status": "pending",
            "model_version": model_version,
        })
    return rest + out if out else lines


def mark_not_text(lines: list[dict], page_width: float) -> int:
    """Everything the engine marks "decoration / not text" by itself after finding the lines:
    specks (NOISE_*) and pieces of signatures, flourishes and blots (STRAY_*). Uses only what
    the engine read (engine_text), never the person's text. Returns how many were marked.
    engine/scripts/check_approved.py runs this on every approved line before each deploy."""
    n = 0
    for l in lines:
        xs = [p[0] for p in (l.get("boundary") or l.get("baseline") or [])] or [0]
        if ((max(xs) - min(xs)) < NOISE_MAX_WIDTH * page_width
                and len((l.get("engine_text") or "").replace(" ", "")) <= NOISE_MAX_LETTERS):
            l["region"] = "decoration"
            n += 1
    return n + mark_stray_lines(lines, page_width)


def mark_stray_lines(lines: list[dict], page_width: float) -> int:
    """Mark as "decoration" the lines that are pieces of signatures, flourishes or blots (see
    stray_marks), among those not marked already. Returns how many were marked."""
    rows = [l for l in lines if l.get("region") != "decoration"]
    boxes = []
    for l in rows:
        pts = l.get("boundary") or l.get("baseline") or []
        boxes.append([min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]
                     if pts else None)
    letters = [len((l.get("engine_text") or "").replace(" ", "")) for l in rows]
    hit = stray_marks(boxes, letters, page_width)
    for i in hit:
        rows[i]["region"] = "decoration"
    return len(hit)


def stray_marks(boxes: list, letters: list[int], page_width: float) -> list[int]:
    """Indexes of found "lines" that are pieces of signatures, flourishes or blots (see
    STRAY_*). boxes are [x0, y0, x1, y1] (or None), letters the count read in each line."""
    refs = [i for i, b in enumerate(boxes) if b and letters[i] >= STRAY_REF_LETTERS]
    if len(refs) < STRAY_MIN_REFS:
        return []

    def median(v):
        v = sorted(v)
        n = len(v)
        return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2

    ref_w = median([boxes[i][2] - boxes[i][0] for i in refs])
    ref_start = median([boxes[i][2] for i in refs])  # Hebrew: a line starts at its right edge
    ref_end = median([boxes[i][0] for i in refs])
    ref_bottom = max(boxes[i][3] for i in refs)
    ref_top = min(boxes[i][1] for i in refs)
    out = []
    for i, b in enumerate(boxes):
        if not b or i in refs or letters[i] > STRAY_MAX_LETTERS:
            continue
        if b[2] - b[0] >= STRAY_MAX_REL_WIDTH * ref_w:
            continue
        cy = (b[1] + b[3]) / 2
        if cy < ref_top:  # above the writing: a heading, a page number, a ב"ה
            continue
        if abs(b[2] - ref_start) <= STRAY_ALIGN * page_width:  # starts where the lines start
            continue
        if cy <= ref_bottom:
            # Inside the block, ending where the lines end, or at the height of a real line: a
            # piece of a line (split by a window or a gap in the writing), so text.
            if abs(b[0] - ref_end) <= STRAY_ALIGN * page_width:
                continue
            h = b[3] - b[1]
            if any(min(b[3], boxes[k][3]) - max(b[1], boxes[k][1]) >= 0.5 * h for k in refs):
                continue
        out.append(i)
    return out


# ---------------------------------------------------------------- to ALTO


_LINE_META = ("id", "order", "region", "engine_text", "llm", "source", "status", "model_version")


def to_alto(page: dict) -> str:
    """Page JSON -> ALTO 4 string. Lines are written in reading order."""
    alto = ET.Element(f"{_N}alto")
    desc = ET.SubElement(alto, f"{_N}Description")
    ET.SubElement(desc, f"{_N}MeasurementUnit").text = "pixel"
    src = ET.SubElement(desc, f"{_N}sourceImageInformation")
    ET.SubElement(src, f"{_N}fileName").text = page["image"]["file"]
    ET.SubElement(desc, f"{_N}Processing", ID="maatik").append(
        _el("processingStepDescription", f"maatik page schema {page['schema_version']} revision {page['revision']}")
    )

    tags = ET.SubElement(alto, f"{_N}Tags")
    ET.SubElement(tags, f"{_N}OtherTag", ID="TYPE_line", TYPE="type", LABEL="default")
    for r in REGIONS:
        ET.SubElement(tags, f"{_N}OtherTag", ID=f"REGION_{r}", TYPE="region", LABEL=r)

    layout = ET.SubElement(alto, f"{_N}Layout")
    W, H = page["image"]["width"], page["image"]["height"]
    pg = ET.SubElement(layout, f"{_N}Page", ID="page_0", WIDTH=str(W), HEIGHT=str(H), PHYSICAL_IMG_NR="1")
    ps = ET.SubElement(pg, f"{_N}PrintSpace", HPOS="0", VPOS="0", WIDTH=str(W), HEIGHT=str(H))

    lines = sorted(page["lines"], key=lambda l: l["order"])
    for region in REGIONS:
        members = [l for l in lines if l["region"] == region]
        if not members:
            continue
        allpts = [p for l in members for p in (l["boundary"] or l["baseline"])]
        x, y, w, h = _bbox(allpts)
        block = ET.SubElement(ps, f"{_N}TextBlock", ID=f"block_{region}", HPOS=str(x), VPOS=str(y),
                              WIDTH=str(w), HEIGHT=str(h), TAGREFS=f"REGION_{region}")
        for l in members:
            meta = {k: l[k] for k in _LINE_META}
            meta["words"] = [{k: wd[k] for k in ("alternatives", "doubtful")} for wd in l["words"]]
            meta["word_boxes"] = [wd["box"] for wd in l["words"]]
            meta["word_conf"] = [wd["confidence"] for wd in l["words"]]
            meta["word_text"] = [wd["text"] for wd in l["words"]]
            meta["text"] = l["text"]
            tag_id = f"META_{l['id']}"
            ET.SubElement(tags, f"{_N}OtherTag", ID=tag_id, TYPE="maatik", LABEL="line",
                          DESCRIPTION=json.dumps(meta, ensure_ascii=False, separators=(",", ":")))
            bx, by, bw, bh = _bbox(l["boundary"] or l["baseline"])
            tl = ET.SubElement(block, f"{_N}TextLine", ID=l["id"], HPOS=str(bx), VPOS=str(by),
                               WIDTH=str(bw), HEIGHT=str(bh), BASELINE=_flat(reading_baseline(l["baseline"])),
                               TAGREFS=f"TYPE_line {tag_id}", BASEDIRECTION="rtl")
            shape = ET.SubElement(tl, f"{_N}Shape")
            ET.SubElement(shape, f"{_N}Polygon", POINTS=_flat(l["boundary"]))
            # One String with the whole line text: this is what ketos trains on.
            ET.SubElement(tl, f"{_N}String", ID=f"{l['id']}_s", CONTENT=l["text"],
                          HPOS=str(bx), VPOS=str(by), WIDTH=str(bw), HEIGHT=str(bh))
    ET.indent(alto)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(alto, encoding="unicode")


def _el(name: str, text: str) -> ET.Element:
    e = ET.Element(f"{_N}{name}")
    e.text = text
    return e


# ---------------------------------------------------------------- from ALTO


def from_alto(alto_xml: str | bytes) -> dict:
    """ALTO written by to_alto() -> page JSON (lossless)."""
    root = ET.fromstring(alto_xml)
    metas = {t.get("ID"): json.loads(t.get("DESCRIPTION"))
             for t in root.iter(f"{_N}OtherTag") if t.get("TYPE") == "maatik"}
    proc = root.find(f".//{_N}Processing[@ID='maatik']/{_N}processingStepDescription").text.split()
    page = root.find(f".//{_N}Page")
    lines = []
    for tl in root.iter(f"{_N}TextLine"):
        tag = next(t for t in tl.get("TAGREFS", "").split() if t.startswith("META_"))
        m = metas[tag]
        poly = tl.find(f"./{_N}Shape/{_N}Polygon")
        words = [
            {"text": t, "confidence": c, "box": b, "alternatives": w["alternatives"], "doubtful": w["doubtful"]}
            for t, c, b, w in zip(m["word_text"], m["word_conf"], m["word_boxes"], m["words"])
        ]
        line = {k: m[k] for k in _LINE_META}
        line.update(
            baseline=_pairs(tl.get("BASELINE", "")),
            boundary=_pairs(poly.get("POINTS", "")) if poly is not None else [],
            text=tl.find(f"{_N}String").get("CONTENT", ""),
            words=words,
        )
        lines.append(line)
    lines.sort(key=lambda l: l["order"])
    key_order = ("id", "order", "region", "baseline", "boundary", "text", "words",
                 "engine_text", "llm", "source", "status", "model_version")
    return {
        "schema_version": int(proc[3]),
        "revision": int(proc[5]),
        "image": {
            "file": root.find(f".//{_N}sourceImageInformation/{_N}fileName").text,
            "width": int(page.get("WIDTH")),
            "height": int(page.get("HEIGHT")),
        },
        "lines": [{k: l[k] for k in key_order} for l in lines],
    }


# ---------------------------------------------------------------- helpers


def approved_lines(page: dict) -> list[dict]:
    return [l for l in page["lines"] if l["status"] == "approved" and l["text"].strip()
            and l.get("region") not in NOT_TEXT + SIGNATURE]


# Marks a transcriber adds that are not written in the manuscripts (the owner's list,
# 03.12.2026). They stay in the delivered text; the model never learns them. Geresh and
# gershayim (ר', ר"ה) are written in the manuscripts and are kept.
EDITORIAL_MARKS = ",.;?!()·"
_EDITORIAL = re.compile("[" + re.escape(EDITORIAL_MARKS) + "]")


def without_editorial_marks(text: str) -> str:
    """The text with the transcriber's punctuation taken out (a mark becomes a space, so
    "גנח,החכם" stays two words), and the spaces made single."""
    return " ".join(_EDITORIAL.sub(" ", text).split())


def training_page(page: dict) -> dict:
    """Copy of the page holding only approved lines, as ketos may learn from them: without the
    punctuation a transcriber added (lines left with nothing are dropped), and without lines
    where the scan and the text disagree (a hole, an erased word not read: textmarks)."""
    p = deepcopy(page)
    lines = []
    for l in approved_lines(p):
        if not textmarks.trainable(l):
            continue
        l["text"] = without_editorial_marks(l["text"])
        if l["text"]:
            lines.append(l)
    p["lines"] = lines
    return p


LINE_SOURCES = ("engine", "manual")
_ID_CHARS = set("0123456789abcdef")


def check_line(line: dict, width: int, height: int) -> str | None:
    """Why a line from the editor is not acceptable, or None if it is."""
    lid = line.get("id")
    if not (isinstance(lid, str) and lid.startswith("l_") and len(lid) == 14 and set(lid[2:]) <= _ID_CHARS):
        return "bad id"
    if line.get("region") not in REGIONS:
        return "bad region"
    if line.get("status") not in ("pending", "approved"):
        return "bad status"
    if line.get("source") not in LINE_SOURCES:
        return "bad source"
    if not isinstance(line.get("text"), str) or len(line["text"]) > 2000:
        return "bad text"
    for key, least in (("baseline", 2), ("boundary", 3)):
        pts = line.get(key)
        if not isinstance(pts, list) or len(pts) < least or len(pts) > 2000:
            return f"bad {key}"
        for pt in pts:
            if (not isinstance(pt, list) or len(pt) != 2 or not all(isinstance(v, int) for v in pt)
                    or not (0 <= pt[0] <= width and 0 <= pt[1] <= height)):
                return f"bad {key} point"
    if not isinstance(line.get("words", []), list):
        return "bad words"
    d = line.get("derived_from")
    if d is not None and not (isinstance(d, list) and 1 <= len(d) <= 20 and all(isinstance(i, str) for i in d)):
        return "bad derived_from"
    return None


def derived_line(line: dict, originals: list[dict]) -> dict:
    """A line made in the editor by merging lines or splitting one: geometry and text from the
    editor, and what the engine read taken from the original lines, word by word, keeping the
    words whose box falls inside the new line. `derived_from` names the originals."""
    xs = [p[0] for p in line["boundary"]]
    ys = [p[1] for p in line["boundary"]]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    words, any_boxes = [], False
    for o in originals:
        for w in o.get("words", []):
            if w.get("box"):
                any_boxes = True
                cx, cy = w["box"][0] + w["box"][2] / 2, w["box"][1] + w["box"][3] / 2
                if x0 <= cx <= x1 and y0 <= cy <= y1:
                    words.append(w)
    if any_boxes:
        engine_text = " ".join(w["text"] for w in words)
    else:
        engine_text = " ".join(o.get("engine_text", "") for o in originals).strip()
    engine = all(o["source"] == "engine" for o in originals)
    return {
        "id": line["id"], "order": int(line.get("order", 0)), "region": line["region"],
        "baseline": line["baseline"], "boundary": line["boundary"], "text": _nfc(line["text"]),
        "words": words if engine else [], "engine_text": engine_text if engine else "", "llm": None,
        "source": "engine" if engine else "manual", "status": line["status"],
        "model_version": originals[0].get("model_version") if engine else None,
        "derived_from": [o["id"] for o in originals],
    }


def manual_line(line: dict) -> dict:
    """Fill the fields a line drawn in the editor does not have."""
    out = {
        "id": line["id"], "order": int(line.get("order", 0)), "region": line["region"],
        "baseline": line["baseline"], "boundary": line["boundary"], "text": _nfc(line["text"]),
        "words": [], "engine_text": "", "llm": None, "source": "manual",
        "status": line["status"], "model_version": None,
    }
    return out


def page_text(page: dict, *, approved_only: bool = False, source: str = "current") -> str:
    """Plain text of a page in reading order, one line per line. Page numbers and
    catchwords are left out: they are not part of the text.
    source='current': the current text (including edits, approvals, and text marks).
    source='model': the OCR model's own reading (engine_text), unchanged by edits or approvals."""
    lines = [l for l in sorted(page["lines"], key=lambda l: l["order"])
             if l.get("region") not in FURNITURE + NOT_TEXT]
    if approved_only:
        lines = [l for l in lines if l["status"] == "approved"]
    def text(l: dict) -> str:
        if source == "model":
            return (l.get("engine_text") or "").strip()
        # An erased word or a hole marked by the proofreader becomes its sign (textmarks).
        return textmarks.render(l["text"], l.get("marks"))

    out = []
    for l in lines:
        t = text(l)
        if source == "model" and not t:
            continue
        out.append(f"[חתימה: {t}]" if l.get("region") == "signature" else t)
    return "\n".join(out)
