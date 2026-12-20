"""Copy one manuscript from production into the test site, read-only on production.

Approved by the owner: Birdugo on 19.12.2026 ("תעתיק מהאתר הראשי"), ליקוטי הלכות
(ms-20261215-73cc) on 20.12.2026 ("תבנה", to the offer that named this copy). With a slug given,
that manuscript is copied; without one, the Birdugo match. Production (volume maatik-data,
workspace default environment) is only read with `modal volume get` and `ls`. Written to
maatik-test-data in the maatik-test environment.

Copied: manuscript.json (without its active calibrated model) and pages/ (scans, page JSON
with the approved text, engine output). Not copied: the manuscript's own models, assistant
history, reviews, reports, backups, run log, deleted pages and uploaded transcriptions, so the
manuscript arrives in the test site without a calibrated model of its own.

The Actions log of this repository can be public, so only the matched slug is printed, never
the names of other manuscripts.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from copy_models import must, prod, read_json, test  # noqa: E402

PATTERNS_SLUG = re.compile(os.environ.get("MATCH_SLUG", "b[ie]?[ae]?rdugo|berdugo|bardugo"), re.I)
PATTERNS_NAME = re.compile(os.environ.get("MATCH_NAME", "בי?רדוגו"))
DROP_KEYS = ("active_model",)


def entries(listing: str) -> list[tuple[str, str]]:
    out = []
    for item in read_json(listing or "[]"):
        if not isinstance(item, dict):
            continue
        name = next((str(item[k]) for k in item if k.lower() in ("filename", "path", "name")), "")
        kind = next((str(item[k]).lower() for k in item if k.lower() == "type"), "")
        if name:
            out.append((Path(name).name, kind))
    return out


def main() -> None:
    force = os.environ.get("FORCE_COPY") == "true"
    slugs = [n for n, kind in entries(must(prod("ls", "manuscripts", "--json"), "Listing manuscripts"))
             if "dir" in kind or "." not in n]
    print(f"{len(slugs)} manuscripts in production (names not printed)")

    matches = []
    for slug in slugs:
        if PATTERNS_SLUG.search(slug):
            matches.append(slug)
            continue
        got = prod("get", f"manuscripts/{slug}/manuscript.json", "-")
        if got.returncode == 0 and PATTERNS_NAME.search(str(read_json(got.stdout).get("name", ""))):
            matches.append(slug)
    wanted = os.environ.get("SLUG", "").strip()
    if wanted:
        if wanted not in slugs:
            sys.exit(f"{wanted} is not a manuscript in production")
        matches = [wanted]
    if len(matches) != 1:
        for slug in matches:
            got = prod("get", f"manuscripts/{slug}/manuscript.json", "-")
            info = read_json(got.stdout) if got.returncode == 0 else {}
            split = info.get("split") or {}
            n_pages = len([n for n, _ in entries(prod("ls", f"manuscripts/{slug}/pages", "--json").stdout)
                           if n[:4].isdigit() and n.count(".") == 1 and n.endswith(".json")])
            print(f"  {slug}: pages={n_pages} active_model={info.get('active_model')} "
                  f"test_pages={len(split.get('test', split.get('test_pages', [])) or [])} "
                  f"permission={info.get('training_permission')}")
        sys.exit(f"Found {len(matches)} Birdugo manuscripts; run again with the slug to copy")
    slug = matches[0]
    print("Matched:", slug)

    already = test("get", f"manuscripts/{slug}/manuscript.json", "-")
    if not force and already.returncode == 0 and already.stdout.strip():
        print("Already in the test site. Nothing to do; production is not read further.")
        return

    work = Path(tempfile.mkdtemp())
    m = read_json(must(prod("get", f"manuscripts/{slug}/manuscript.json", "-"), "Reading manuscript.json"))
    for k in DROP_KEYS:
        m.pop(k, None)
    m["copied_from"] = "maatik-data (read-only copy)"

    # The destination must exist as a folder, or modal writes every file to the same path
    pages = work / "download"
    pages.mkdir()
    must(prod("get", f"manuscripts/{slug}/pages", str(pages)), "Copying pages")
    # `modal volume get` may put the folder itself, or its path, under the destination
    dirs = [d for d in [pages, *pages.rglob("*")] if d.is_dir()]
    pages = max(dirs, key=lambda d: sum(1 for f in d.iterdir() if f.suffix == ".json"))
    files = [p for p in pages.rglob("*") if p.is_file()]
    if not files:
        sys.exit("No page files came down")
    n_scans = sum(1 for p in files if p.suffix.lower() in (".jpg", ".jpeg", ".png") and p.name[:4].isdigit() and p.name.count(".") == 1)
    print(f"Downloaded {len(files)} files, {n_scans} page scans, from pages/")

    must(test("put", str(pages), f"manuscripts/{slug}/pages", "--force"), "Writing pages")
    mfile = work / "manuscript.json"
    mfile.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    # manuscript.json last, so a half copy is never seen as a complete manuscript
    must(test("put", str(mfile), f"manuscripts/{slug}/manuscript.json", "--force"), "Writing manuscript.json")
    print(f"Done: {slug} is in the test site without a calibrated model of its own.")


if __name__ == "__main__":
    main()
