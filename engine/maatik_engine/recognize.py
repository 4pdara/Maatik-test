"""Segment and recognise one page with the Kraken CLI, and summarise the result."""

from __future__ import annotations

import importlib.metadata
import statistics
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

UNSURE_BELOW = 0.8  # word confidence under this counts as "not sure"


# A strip of a page: at most 0.7 times as tall as it is wide. Measured 02.12.2026 (STATUS): strips
# of "Avraham Chaloua" (0.21-0.68) went from slivers to lines when padded, while squarer pages of
# "Iggerot 2" (0.75-1.15) found fewer, narrower lines when padded.
STRIP_RATIO = 0.7
PAD_TO_RATIO = 1.4  # padded to a page's proportions before finding lines
SEG_HEIGHT = 1800   # the height the default segmentation model (blla) scales every page to


def _padded_for_lines(image: Path, work: Path) -> tuple[Path, tuple[int, int] | None]:
    """A cut-out strip of a page (wide and low) gets white space added below it, so the line
    finder, which scales every image to a fixed height, does not blow its letters up to the
    size of whole lines. Nothing moves: the strip stays at the top left, so every coordinate
    is the same as in the strip itself. Returns the image to use and the strip's size, or
    (image, None) when no padding is needed."""
    from PIL import Image

    with Image.open(image) as im:
        w, h = im.size
        if h > STRIP_RATIO * w:
            return image, None
        page = Image.new("RGB", (w, int(PAD_TO_RATIO * w)), "white")
        page.paste(im.convert("RGB"), (0, 0))
        out = work / f"{image.stem}.padded.jpg"
        page.save(out, "JPEG", quality=95)
    return out, (w, h)


def _unpad_alto(path: Path, size: tuple[int, int]) -> None:
    """Give the ALTO the strip's own size back (the lines are all inside it)."""
    text = path.read_text(encoding="utf-8")
    root = ET.fromstring(text)
    ns = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
    for page in root.iter(f"{ns}Page"):
        page.set("WIDTH", str(size[0]))
        page.set("HEIGHT", str(size[1]))
    ET.register_namespace("", ns.strip("{}"))
    path.write_text(ET.tostring(root, encoding="unicode"), encoding="utf-8")


def recognize_page(
    image: Path,
    out_alto: Path,
    model: Path,
    *,
    threads: int = 2,
    device: str = "cpu",
    seg_model: Path | None = None,
    pad_strips: bool = True,
) -> dict:
    """Run baseline segmentation + recognition on one page image, write ALTO."""
    import tempfile

    out_alto.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.TemporaryDirectory()
    strip = None
    if pad_strips:
        image, strip = _padded_for_lines(image, Path(tmp.name))
    seg = ["segment", "-bl", "-d", "horizontal-rl"]
    if seg_model is not None:
        seg += ["-i", str(seg_model)]
    cmd = [
        "kraken", "-r", "-d", device, "--threads", str(threads), "-a",
        "-i", str(image), str(out_alto),
        *seg,
        "ocr", "-m", str(model), "--base-dir", "R",
    ]
    t0 = time.monotonic()
    proc = subprocess.run(cmd, capture_output=True, text=True)
    seconds = round(time.monotonic() - t0, 2)
    if proc.returncode != 0 or not out_alto.exists():
        tmp.cleanup()
        raise RuntimeError(
            f"kraken failed (exit {proc.returncode}): {proc.stderr[-2000:] or proc.stdout[-2000:]}"
        )
    if strip:
        _unpad_alto(out_alto, strip)
    tmp.cleanup()
    summary = summarize_alto(out_alto)
    if strip:
        summary["padded_strip"] = list(strip)
    summary.update(
        seconds=seconds,
        kraken_version=importlib.metadata.version("kraken"),
        torch_version=importlib.metadata.version("torch"),
        model=model.name,
    )
    return summary


def summarize_alto(path: Path, sample_lines: int = 5) -> dict:
    root = ET.parse(path).getroot()
    ns = {"a": root.tag.split("}")[0][1:]} if root.tag.startswith("{") else {"a": ""}
    lines = root.findall(".//a:TextLine", ns)
    confs: list[float] = []
    sample: list[str] = []
    for line in lines:
        words = line.findall("a:String", ns)
        confs += [float(w.get("WC")) for w in words if w.get("WC") is not None]
        if len(sample) < sample_lines:
            sample.append(" ".join(w.get("CONTENT", "") for w in words))
    return {
        "lines": len(lines),
        "words": len(confs),
        "mean_word_confidence": round(statistics.mean(confs), 3) if confs else None,
        "words_unsure": sum(c < UNSURE_BELOW for c in confs),
        "sample_lines": sample,
    }


def outline_from_baseline(image: Path, baseline: list, others: list[list]) -> list[list[int]] | None:
    """The outline of a line around a baseline the person moved in the editor, cut the way the
    line finder cuts every line: Kraken's polygonizer (kraken.lib.segmentation.
    calculate_polygonal_environment, kraken 7.2) on the scan, with the other lines' baselines as
    hard limits, so the outline does not run into the lines above and below. None when Kraken
    cannot make one."""
    return outlines_from_baselines(image, [baseline], others)[0]


def outlines_from_baselines(image: Path, baselines: list[list], others: list[list]) -> list[list[list[int]] | None]:
    """Outlines of several lines at once (a line added by hand, or the pieces of a split line),
    cut around their baselines as the line finder cuts (see outline_from_baseline). The given
    baselines limit one another as the others' baselines limit them all. One entry per
    baseline, None where Kraken could not make an outline."""
    from kraken.lib.segmentation import calculate_polygonal_environment
    from PIL import Image

    if not baselines:
        return []
    with Image.open(image) as im:
        im = im.convert("L")
        # As the line finder saw the page: a strip padded below to a page's proportions
        # (_padded_for_lines), and everything scaled to the segmentation model's height, 1800
        # pixels (the default blla model's input, "[1,1800,0,3 …"). Cut at full size, the
        # outlines came out lower than the line finder's (checked 06.12.2026, check_polygonize).
        w, h = im.size
        if h <= STRIP_RATIO * w:
            page = Image.new("L", (w, int(PAD_TO_RATIO * w)), 255)
            page.paste(im, (0, 0))
            im = page
        polys = calculate_polygonal_environment(im, [[tuple(p) for p in b] for b in baselines],
                                                suppl_obj=[[tuple(p) for p in o] for o in others if len(o) >= 2],
                                                scale=(SEG_HEIGHT, 0))
    out: list[list[list[int]] | None] = []
    for i in range(len(baselines)):
        poly = polys[i] if polys is not None and i < len(polys) else None
        out.append([[int(x), int(y)] for x, y in poly] if poly is not None and len(poly) >= 3 else None)
    return out


def reread_lines(page: dict, line_ids: list[str], image: Path, model: Path, work: Path, *,
                 threads: int = 2, device: str = "cpu") -> dict[str, list[dict]]:
    """Read only the given lines of a page again, inside their current outlines (no new line
    finding). Returns Kraken's words per line id."""
    from . import pagejson as pj

    want = set(line_ids)
    sub = dict(page, lines=[l for l in page["lines"] if l["id"] in want])
    if not sub["lines"]:
        raise ValueError("no such line on the page")
    sub["image"] = dict(page["image"], file=str(image))
    work.mkdir(parents=True, exist_ok=True)
    src, out = work / "in.xml", work / "out.xml"
    src.write_text(pj.to_alto(sub), encoding="utf-8")
    cmd = ["kraken", "-r", "-d", device, "--threads", str(threads), "-f", "alto", "-a",
           "-i", str(src), str(out), "ocr", "-m", str(model), "--base-dir", "R"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"kraken failed (exit {proc.returncode}): {proc.stderr[-1500:] or proc.stdout[-1500:]}")
    got = pj.kraken_words_by_line_id(out.read_text(encoding="utf-8"))
    return {i: got.get(i, []) for i in line_ids}
