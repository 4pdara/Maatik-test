"""Fixes made right after a page is read, before anyone works on it (recognition, modal_app):
lines taken across the gap between two columns are split, and writing the line finder left
without a line gets one. Each new line is cut around its baseline as the line finder cuts and
read again; the lines are marked (auto_split, auto_added) so the editor shows them until a
person approves them. Moved here from modal_app.py on 15.12.2026 (the Modal wrapper stays thin)."""

from __future__ import annotations

import tempfile
from pathlib import Path

# A cut outline more than this many times the line's own is not used (13.12.2026: on 15 real
# hand-added lines the cut was 0.17-1.23 of the drawn area, and one was 14x).
CUT_MAX_GROWTH = 2.5


def poly_area(pts: list) -> float:
    if len(pts) < 3:
        return 0.0
    return abs(sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1] for i in range(len(pts)))) / 2


def split_columns_into(page: dict, image: Path, weights: Path, model_version: str, threads: int = 2) -> dict:
    """Split the lines across the columns of a freshly read page, in place (columns.split_across),
    then outline and read the pieces (as reread_cut_lines does for the editor's split). The same
    lines the editor offers to split, by the same rules (14.12.2026: measured on 395 pages, about
    18 of 26 cuts were right, so the pieces are marked)."""
    from . import columns
    from . import pagejson as pj
    from .recognize import outlines_from_baselines, reread_lines

    before = {l["id"] for l in page["lines"]}
    n = columns.split_across(page)
    if not n:
        return {"split": 0}
    ids = [l["id"] for l in page["lines"] if l["id"] not in before]
    at = {l["id"]: i for i, l in enumerate(page["lines"])}
    W, H = page["image"]["width"], page["image"]["height"]
    want = set(ids)
    baselines = [pj.reading_baseline(page["lines"][at[i]]["baseline"]) for i in ids]
    others = [l["baseline"] for l in page["lines"] if l["id"] not in want and len(l.get("baseline") or []) >= 2]
    uncut = 0
    for line_id, bl, outline in zip(ids, baselines, outlines_from_baselines(image, baselines, others)):
        line = page["lines"][at[line_id]]
        try:
            geo = pj.baseline_geometry(line, bl, outline, W, H)
        except ValueError:
            uncut += 1
            continue
        cut = poly_area(line.get("boundary") or [])
        if cut > 0 and poly_area(geo.get("boundary") or []) > CUT_MAX_GROWTH * cut:
            uncut += 1
            continue
        page["lines"][at[line_id]] = dict(line, **geo)
    with tempfile.TemporaryDirectory() as tmp:
        words = reread_lines(page, ids, image, weights, Path(tmp), threads=threads)
    for line_id in ids:
        page["lines"][at[line_id]] = pj.apply_reread(page["lines"][at[line_id]], words[line_id], model_version)
    return {"split": n, "pieces": len(ids), "uncut": uncut}


def add_missing_into(page: dict, image: Path, weights: Path, model_version: str, threads: int = 2) -> dict:
    """Writing the line finder left without a line (missing.missing_lines: ink as dark as the
    page's writing, inside the text block, in a band the height of a line): added as a line, cut
    around its baseline and read; kept only if something was read in it. Measured 14.12.2026 (by
    hand-added lines taken out, 13 pages): 13 of 18 found, 3 lines where the proofreader added
    none; on 50 fully proofread pages, 4 lines where none was missing."""
    import numpy as np
    from PIL import Image

    from . import missing
    from . import pagejson as pj
    from .layout import reading_order
    from .recognize import outlines_from_baselines, reread_lines

    W, H = page["image"]["width"], page["image"]["height"]
    with Image.open(image) as im:
        im = im.convert("L")
        if im.size != (W, H):
            im = im.resize((W, H))
        gray = np.asarray(im, dtype=np.uint8)
    found = missing.missing_lines(page, gray)
    if not found:
        return {"added": 0}
    baselines = [pj.reading_baseline(f["baseline"]) for f in found]
    others = [l["baseline"] for l in page["lines"] if len(l.get("baseline") or []) >= 2]
    top = max((l["order"] for l in page["lines"]), default=0)
    new = []
    for k, (f, bl, outline) in enumerate(zip(found, baselines, outlines_from_baselines(image, baselines, others))):
        x0, y0, x1, y1 = f["box"]
        line = {"id": pj.new_line_id(), "order": top + 1 + k, "region": "main", "baseline": bl,
                "boundary": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "text": "", "words": [], "engine_text": "",
                "llm": None, "source": "engine", "status": "pending", "model_version": model_version, "auto_added": True}
        try:
            line.update(pj.baseline_geometry(line, bl, outline, W, H))
        except ValueError:
            pass
        new.append(line)
    page["lines"] += new
    ids = [l["id"] for l in new]
    with tempfile.TemporaryDirectory() as tmp:
        words = reread_lines(page, ids, image, weights, Path(tmp), threads=threads)
    at = {l["id"]: i for i, l in enumerate(page["lines"])}
    for i in ids:
        page["lines"][at[i]] = pj.apply_reread(page["lines"][at[i]], words[i], model_version)
    # Nothing read in it: a speck or a stamp after all, left out.
    empty = {i for i in ids if not (page["lines"][at[i]]["text"] or "").strip()}
    page["lines"] = reading_order([l for l in page["lines"] if l["id"] not in empty])
    return {"proposed": len(found), "added": len(ids) - len(empty)}
