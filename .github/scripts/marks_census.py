"""Which pages of the test site show marks in the editor, and of which kind (the owner, 23.12.2026:
"איזה עוד עמודים יש סימונים עליהם"). Read only. Prints slugs and numbers only (the log is public).

Per page: engine doubt marks that still match the line and show (not approved lines), AI/code
changes kept on the lines (ai_fixes), and open review items: AI offers, AI doubts, code-check doubts.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from copy_models import must, names, test  # noqa: E402


def main() -> None:
    assert os.environ.get("MODAL_ENVIRONMENT") == "maatik-test"
    slugs = [n for n in names(must(test("ls", "manuscripts", "--json"), "ls manuscripts")) if n.startswith("ms-")]
    total = {}
    for slug in slugs:
        d = Path(tempfile.mkdtemp())
        if test("get", f"manuscripts/{slug}/pages", str(d)).returncode != 0:
            continue
        r = Path(tempfile.mkdtemp())
        test("get", f"manuscripts/{slug}/reviews", str(r))
        pages = {int(f.name[:4]): f for f in d.rglob("*.json") if re.fullmatch(r"\d{4}\.json", f.name)}
        doubts = {int(f.name[:4]): f for f in d.rglob("*.doubt.json")}
        reviews = {int(f.name[:4]): f for f in r.rglob("*.json") if re.fullmatch(r"\d{4}\.json", f.name)}
        rows = []
        for n, f in sorted(pages.items()):
            pg = json.loads(f.read_text(encoding="utf-8"))
            lines = {l["id"]: l for l in pg.get("lines") or []}
            row = {"page": n, "engine_marks": 0, "doubt_file": n in doubts, "changes_in": 0, "ai_offer": 0, "ai_doubt": 0, "code_doubt": 0}
            if n in doubts:
                dd = json.loads(doubts[n].read_text(encoding="utf-8"))
                for lid, v in (dd.get("lines") or {}).items():
                    l = lines.get(lid)
                    if l and l.get("status") != "approved" and l.get("engine_text", "") == v.get("engine_text"):
                        row["engine_marks"] += sum(1 for m in v.get("marks") or [] if (m or {}).get("level"))
            for l in lines.values():
                row["changes_in"] += sum(1 for x in l.get("ai_fixes") or [] if x.get("to") and not str(x.get("kind", "")).startswith("signature"))
            if n in reviews:
                for it in json.loads(reviews[n].read_text(encoding="utf-8")).get("items") or []:
                    if it.get("status") != "suggested":
                        continue
                    k = "ai_offer" if not it.get("doubt") else "ai_doubt" if it.get("gate") in (None, "ai_doubt") else "code_doubt"
                    row[k] += 1
            if any(row[k] for k in ("engine_marks", "changes_in", "ai_offer", "ai_doubt", "code_doubt")) or row["doubt_file"]:
                rows.append(row)
        print(json.dumps({"slug": slug, "pages": len(pages), "doubt_files": len(doubts), "reviews": len(reviews),
                          "pages_with_marks": rows}, ensure_ascii=False))
        total[slug] = sum(1 for x in rows if x["engine_marks"] or x["changes_in"] or x["ai_offer"] or x["ai_doubt"] or x["code_doubt"])
    print(json.dumps({"pages_showing_marks": total}))


if __name__ == "__main__":
    main()
