"""Every manuscript on the MAIN site (volume maatik-data), read only: name, script type, writer
fields, pages, approved lines and pages, test pages. Prints numbers and names only, never page
text. Uses the Modal client only (Volume.listdir / Volume.read_file): no container, no compute,
nothing written anywhere. Asked for on 20.12.2026, to plan family/city models in this test site.
"""

from __future__ import annotations

import json
import os
import re
import sys

import modal

PROD_VOLUME = "maatik-data"
PAGE = re.compile(r"^manuscripts/([^/]+)/pages/(\d{4})\.json$")
META = re.compile(r"^manuscripts/([^/]+)/manuscript\.json$")


def read(vol: modal.Volume, path: str):
    return json.loads(b"".join(vol.read_file(path)).decode("utf-8"))


def short(v, n: int = 120):
    if v is None:
        return None
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return s[:n]


def main() -> None:
    os.environ.pop("MODAL_ENVIRONMENT", None)  # production lives in the workspace default environment
    vol = modal.Volume.from_name(PROD_VOLUME)
    entries = [e.path.lstrip("/") for e in vol.listdir("manuscripts", recursive=True)]
    metas = sorted(p for p in entries if META.match(p))
    pages: dict[str, list[str]] = {}
    for p in entries:
        m = PAGE.match(p)
        if m:
            pages.setdefault(m.group(1), []).append(p)
    rows = []
    for mp in metas:
        slug = META.match(mp).group(1)
        m = read(vol, mp)
        r = {"slug": slug, "name": m.get("name"), "created_at": (m.get("created_at") or "")[:10],
             "script_type": m.get("script_type"), "training_permission": m.get("training_permission"),
             "writer": m.get("writer"), "page_writers": len(m.get("page_writers") or {}),
             "same_as": m.get("same_as"), "synthetic": bool(m.get("synthetic")),
             "source": short(m.get("source")), "active_model": m.get("active_model"),
             "test_pages": (m.get("split") or {}).get("test"),
             "pages": 0, "lines": 0, "text_lines": 0, "approved_lines": 0,
             "pages_with_approved": 0, "fully_approved_pages": 0, "approved_by_source": {}}
        for pp in sorted(pages.get(slug, [])):
            page = read(vol, pp)
            ls = page.get("lines") or []
            text = [l for l in ls if (l.get("text") or "").strip()]
            ok = [l for l in text if l.get("status") == "approved"]
            r["pages"] += 1
            r["lines"] += len(ls)
            r["text_lines"] += len(text)
            r["approved_lines"] += len(ok)
            r["pages_with_approved"] += bool(ok)
            r["fully_approved_pages"] += bool(text) and len(ok) == len(text)
            for l in ok:
                k = l.get("source") or "?"
                r["approved_by_source"][k] = r["approved_by_source"].get(k, 0) + 1
        rows.append(r)
        print("MS " + json.dumps(r, ensure_ascii=False), flush=True)
    print("TOTAL " + json.dumps({"manuscripts": len(rows),
                                 "approved_lines": sum(r["approved_lines"] for r in rows),
                                 "fully_approved_pages": sum(r["fully_approved_pages"] for r in rows)}))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        sys.exit(f"failed: {type(e).__name__}: {e}")
