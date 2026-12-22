"""Numbers only (the log is public): is the blind reading of each line closer to its own approved
line, or to the line above or below (lines shifted), or to nothing? Reads blind.json of a blind run."""
import json
import sys


def dist(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


rows = json.load(open(sys.argv[1], encoding="utf-8"))
by_page = {}
for r in rows:
    by_page.setdefault(r["line_id"].split("/")[0], []).append(r)
own = above = below = none = empty = 0
ratios = []
for page, rs in by_page.items():
    for i, r in enumerate(rs):
        b = (r.get("blind") or "").replace("~~", "")
        if not b.strip():
            empty += 1
            continue
        cands = {"own": rs[i]["approved"]}
        if i > 0:
            cands["above"] = rs[i - 1]["approved"]
        if i + 1 < len(rs):
            cands["below"] = rs[i + 1]["approved"]
        scores = {k: dist(b, v) / max(1, len(v)) for k, v in cands.items()}
        best = min(scores, key=scores.get)
        ratios.append(round(scores["own"], 2))
        if scores[best] > 0.6:
            none += 1
        elif best == "own":
            own += 1
        elif best == "above":
            above += 1
        else:
            below += 1
    lens = [len((r.get("blind") or "")) / max(1, len(r["approved"])) for r in rs]
    print(f"page {page}: lines {len(rs)}, blind/approved length ratio avg {sum(lens) / len(lens):.2f}")
ratios.sort()
print(json.dumps({"lines": len(rows), "closest_own": own, "closest_above": above, "closest_below": below,
                  "far_from_all": none, "empty": empty,
                  "own_cer_median": ratios[len(ratios) // 2] if ratios else None,
                  "own_cer_quartiles": [ratios[len(ratios) // 4], ratios[3 * len(ratios) // 4]] if ratios else None}))
