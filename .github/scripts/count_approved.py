"""Approved lines and pages of one manuscript, in production (read only) and in the test site.
Prints numbers only."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from copy_models import must, prod, read_json, test  # noqa: E402


def count(get, slug: str) -> dict:
    d = Path(tempfile.mkdtemp())
    must(get("get", f"manuscripts/{slug}/pages", str(d)), "download pages")
    pages = lines = approved_pages = approved_lines = full_pages = 0
    for f in sorted(d.rglob("*.json")):
        if not (f.name[:4].isdigit() and f.name.count(".") == 1):
            continue
        page = json.loads(f.read_text(encoding="utf-8"))
        ls = page.get("lines") or []
        ok = [l for l in ls if l.get("status") == "approved" and (l.get("text") or "").strip()]
        pages += 1
        lines += len(ls)
        approved_lines += len(ok)
        approved_pages += bool(ok)
        full_pages += bool(ls) and len(ok) == len([l for l in ls if (l.get("text") or "").strip()])
    m = read_json(must(get("get", f"manuscripts/{slug}/manuscript.json", "-"), "manuscript.json"))
    return {"pages": pages, "lines": lines, "approved_lines": approved_lines,
            "pages_with_approved_lines": approved_pages, "fully_approved_pages": full_pages,
            "test_pages": (m.get("split") or {}).get("test"), "active_model": m.get("active_model")}


slug = os.environ["SLUG"]
print(json.dumps({"production": count(prod, slug), "test_site": count(test, slug)}, indent=1))
