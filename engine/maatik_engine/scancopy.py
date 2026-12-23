"""A lighter copy of a scan, for reading on a screen: about a sixth of the size, sharp enough to
proofread a line. It lies next to the scan ("0001.read.webp"), so whatever moves a page's files
moves it too. The scan itself never changes, and recognition and training never use the copy.

22.12.2026: on a phone the lines' pictures waited for the whole scan (about 2.7 MB, from the US)."""

from __future__ import annotations

import os
from pathlib import Path

LONG_SIDE = 2000
QUALITY = 68


def read_copy_path(scan: Path) -> Path:
    return scan.with_name(f"{scan.stem}.read.webp")


def make_read_copy(scan: Path) -> Path:
    """The copy's path; made if it is not there yet."""
    from PIL import Image, ImageOps

    out = read_copy_path(scan)
    if out.exists():
        return out
    with Image.open(scan) as im:
        im.draft("RGB", (LONG_SIDE, LONG_SIDE))  # a JPEG is read at half size when that is enough
        im = ImageOps.exif_transpose(im)         # turned as the browser turns the scan
        im.thumbnail((LONG_SIDE, LONG_SIDE), Image.LANCZOS)
        # Whole or not at all: another machine may make or read it at the same moment.
        tmp = out.with_name(f".{out.name}.{os.getpid()}.tmp")
        try:
            im.convert("RGB").save(tmp, "WEBP", quality=QUALITY, method=2)
            tmp.replace(out)
        finally:
            tmp.unlink(missing_ok=True)
    return out
