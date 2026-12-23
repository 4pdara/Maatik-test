"""Whether the AI check's marks can show in the editor, on the test site's real pages (the owner,
23.12.2026: "צריך שגם יהיה מודגש התיקונים שלו והספקות שלו גם", "התכוונתי גם ל ai").

For every page with an AI review on the test volume: its items by status, doubt and gate, how many
sit on approved lines, and how many of them the editor can find in the line as it reads now (the
same whole-word rule as the editor's findWords); and the corrections kept on the lines (ai_fixes),
found or not. Read only. Prints numbers and slugs only (the log is public), and writes the slug and
page with the most items to $GITHUB_OUTPUT (pick_slug, pick_page) for the browser check, and the
two JSON files to $RUNNER_TEMP/live (never printed or uploaded).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from copy_models import must, names, test  # noqa: E402

STRIKE = re.compile(r"~~([^~]+?)~~")


def find(text: str, frm: str) -> bool:
    if not frm:
        return False
    for m in re.finditer(re.escape(frm), text):
        a, b = m.start(), m.end()
        if (a == 0 or text[a - 1].isspace()) and (b == len(text) or text[b].isspace() or not text[b].isalpha()):
            return True
    return False


def main() -> None:
    assert os.environ.get("MODAL_ENVIRONMENT") == "maatik-test"
    slugs = [n for n in names(must(test("ls", "manuscripts", "--json"), "ls manuscripts")) if n.startswith("ms-")]
    best = (0, None, None)
    out_dir = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir())) / "live"
    out_dir.mkdir(parents=True, exist_ok=True)
    for slug in slugs:
        ls = test("ls", f"manuscripts/{slug}/reviews", "--json")
        if ls.returncode != 0:
            continue
        files = [n for n in names(ls.stdout) if re.fullmatch(r"\d{4}\.json", n)]
        if not files:
            continue
        d = Path(tempfile.mkdtemp())
        for f in files:
            must(test("get", f"manuscripts/{slug}/reviews/{f}", str(d / f"r{f}")), "get review")
            must(test("get", f"manuscripts/{slug}/pages/{f}", str(d / f"p{f}")), "get page")
            # the engine's doubt marks of the page, if it has them (as the engine's get_page adds them)
            test("get", f"manuscripts/{slug}/pages/{f[:4]}.doubt.json", str(d / f"d{f}"))
        for f in files:
            rv = json.loads((d / f"r{f}").read_text(encoding="utf-8"))
            pg = json.loads((d / f"p{f}").read_text(encoding="utf-8"))
            lines = {l["id"]: l for l in pg.get("lines") or []}
            dd = json.loads((d / f"d{f}").read_text(encoding="utf-8")) if (d / f"d{f}").exists() else None
            if dd:
                pg["doubt"] = {lid: v["marks"] for lid, v in (dd.get("lines") or {}).items()
                               if lid in lines and lines[lid].get("engine_text", "") == v.get("engine_text")}
                (d / f"p{f}").write_text(json.dumps(pg, ensure_ascii=False), encoding="utf-8")
            row: dict = {"slug": slug, "page": int(f[:4]), "at": (rv.get("at") or "")[:16], "items": 0,
                         "by_status": {}, "doubts": 0, "doubt_gates": {}, "on_approved": 0,
                         "suggested_found": 0, "suggested_not_found": 0, "suggested_on_approved": 0,
                         "lines": len(lines), "approved_lines": sum(1 for l in lines.values() if l.get("status") == "approved"),
                         "ai_fixes": 0, "ai_fixes_found": 0, "doubt_file": bool(dd),
                         "doubt_file_lines": len((dd or {}).get("lines") or {}),
                         "doubt_file_marked_words": sum(1 for v in ((dd or {}).get("lines") or {}).values() for m in v.get("marks") or [] if (m or {}).get("level")),
                         "doubt_file_lines_still_same": sum(1 for lid, v in ((dd or {}).get("lines") or {}).items()
                                                            if lid in lines and lines[lid].get("engine_text", "") == v.get("engine_text")),
                         "doubt_file_at": str((dd or {}).get("at") or (dd or {}).get("created_at") or "")[:16],
                         "engine_marked_words": sum(1 for ms in (pg.get("doubt") or {}).values() for m in ms if (m or {}).get("level")),
                         "engine_marked_on_pending_lines": sum(1 for lid, ms in (pg.get("doubt") or {}).items()
                                                               if lines[lid].get("status") != "approved" for m in ms if (m or {}).get("level"))}
            for it in rv.get("items") or []:
                row["items"] += 1
                st = it.get("status") or "?"
                row["by_status"][st] = row["by_status"].get(st, 0) + 1
                if it.get("doubt"):
                    row["doubts"] += 1
                    g = str(it.get("gate"))
                    row["doubt_gates"][g] = row["doubt_gates"].get(g, 0) + 1
                ln = lines.get(it.get("line_id")) or {}
                approved = ln.get("status") == "approved"
                row["on_approved"] += approved
                if st == "suggested":
                    if find(ln.get("text") or "", it.get("from") or ""):
                        row["suggested_found"] += 1
                        row["suggested_on_approved"] += approved
                    else:
                        row["suggested_not_found"] += 1
            for l in lines.values():
                for fx in l.get("ai_fixes") or []:
                    if not fx.get("to") or str(fx.get("kind", "")).startswith("signature"):
                        continue
                    row["ai_fixes"] += 1
                    row["ai_fixes_found"] += find(l.get("text") or "", STRIKE.sub(r"\1", fx["to"]))
            print(json.dumps(row, ensure_ascii=False))
            if row["items"] > best[0]:
                best = (row["items"], slug, int(f[:4]))
                shutil.copy(d / f"r{f}", out_dir / "review.json")
                shutil.copy(d / f"p{f}", out_dir / "page.json")
    print(json.dumps({"pick": {"slug": best[1], "page": best[2], "items": best[0]}}))
    if os.environ.get("GITHUB_OUTPUT") and best[1]:
        with open(os.environ["GITHUB_OUTPUT"], "a") as fh:
            fh.write(f"pick_slug={best[1]}\npick_page={best[2]}\n")


if __name__ == "__main__":
    main()
