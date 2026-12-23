"""Step B on the test site (the owner, 21.12.2026: "המשך לצעד ב"): the site's own functions,
called on the deployed test engine as its buttons call them. Prints numbers only (public log).

  calibrate <slug>         "שפר את המודל": calibrate_manuscript (GPU). If the new version reads
                           the test pages better it becomes active and the untouched pages are read
                           again (spawned by the engine itself).
  review <slug> <page>     "בדיקת AI" of one page: review_page (Neon low, rules, three lists, code gates).
  status <slug>            which pages are untouched and which model read them (no cost).
"""

from __future__ import annotations

import json
import os
import sys

import modal

APP, ENV = "maatik-test-engine", "maatik-test"


def fn(name: str):
    return modal.Function.from_name(APP, name, environment_name=ENV)


def main() -> None:
    assert os.environ.get("MODAL_ENVIRONMENT") == ENV
    cmd, slug = sys.argv[1], sys.argv[2]
    if cmd == "calibrate":
        rec = fn("calibrate_manuscript").remote(slug, 6, 3, "claude-step-b")
        m = rec.get("metrics") or {}
        keep = lambda s: {k: s.get(k) for k in ("cer", "wer", "lines", "words")} if s else None
        print(json.dumps({"status": rec.get("status"), "error": (rec.get("error") or "")[:300],
                          "version": m.get("version"), "trained_from": m.get("trained_from"),
                          "train_pages": m.get("train_pages"), "test_pages": m.get("test_pages"),
                          "train_lines": m.get("train_lines"), "test_lines": m.get("test_lines"),
                          "before": keep(m.get("before")), "after": keep(m.get("after")),
                          "promoted": m.get("promoted"), "rerecognize_pages": rec.get("rerecognize_pages"),
                          "seconds": rec.get("seconds"), "estimated_usd": rec.get("estimated_usd")}, indent=1))
    elif cmd == "review":
        page = int(sys.argv[3])
        out = fn("review_page").remote(slug, page, "claude-step-b")
        r = out.get("review") or {}
        items = r.get("items") or []
        gates: dict = {}
        for it in items:
            if it.get("doubt"):
                gates[it.get("gate")] = gates.get(it.get("gate"), 0) + 1
        print(json.dumps({"error": out.get("error"), "usd": out.get("usd"), "month_usd": out.get("month_usd"),
                          "cap_usd": out.get("cap_usd"), "seconds": r.get("seconds"), "bands": r.get("bands"),
                          "band_errors": len(r.get("errors") or []), "lines": len(r.get("lines") or []),
                          "suggestions": sum(1 for it in items if not it.get("doubt")),
                          "doubts": sum(1 for it in items if it.get("doubt")),
                          "preticked": sum(1 for it in items if it.get("preticked")), "doubts_by_gate": gates,
                          "on_approved_lines": sum(1 for it in items if it.get("approved_line")),
                          "learning": r.get("learning")}, indent=1))
    elif cmd == "autoapply":
        # the AI's offers of a page's last review into its lines now (no AI call, 23.12.2026)
        print(json.dumps(fn("auto_apply_page").remote(slug, int(sys.argv[3]))))
    else:
        sys.exit("unknown command")


if __name__ == "__main__":
    main()
