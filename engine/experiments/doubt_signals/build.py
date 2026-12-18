"""Per-word dataset: what the model read, whether it is right (against the approved text),
and the signals that might tell. Datasets: Toledano base (all approved lines), Toledano v2
(test pages 2, 6, 10), Maharhat base (approved lines)."""
import json, re, sys
sys.path.insert(0, "/home/user/maatik/engine")
from maatik_engine.metrics import normalize

Q = re.compile(r"[\"'״׳.,:;!?()\[\]]")

def wordalign(h, r):
    n, m = len(r), len(h)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1): d[i][0] = i
    for j in range(m + 1): d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i-1][j] + 1, d[i][j-1] + 1, d[i-1][j-1] + (r[i-1] != h[j-1]))
    out = [None] * m; i, j = n, m
    while i and j:
        if d[i][j] == d[i-1][j-1] + (r[i-1] != h[j-1]): out[j-1] = r[i-1]; i, j = i - 1, j - 1
        elif d[i][j] == d[i-1][j] + 1: i -= 1
        else: j -= 1
    return out

def rows_from(pages, ds, hyp_pages=None, second=None):
    out = []
    for n, p in pages.items():
        lines = sorted(p["lines"], key=lambda l: l["order"])
        hp = None
        if hyp_pages is not None:
            hp = {json.dumps(l["baseline"]): l for l in hyp_pages[n]["lines"]}
        for k, l in enumerate(lines):
            if l["status"] != "approved" or l["source"] != "engine" or l.get("region", "main") != "main":
                continue
            src = l
            if hp is not None:
                src = hp.get(json.dumps(l["baseline"]))
                if not src: continue
            words = [w for w in src["words"] if normalize(w["text"])]
            hw = [normalize(w["text"]) for w in words]
            if not hw: continue
            ref = wordalign(hw, normalize(l["text"]).split(" "))
            other = wordalign(hw, normalize(l["engine_text"]).split(" ")) if second else None
            ctx_prev = normalize(lines[k-1]["engine_text"]) if k > 0 else ""
            ctx_next = normalize(lines[k+1]["engine_text"]) if k + 1 < len(lines) else ""
            for i, (w, h, r) in enumerate(zip(words, hw, ref)):
                out.append(dict(ds=ds, page=int(n), line=l["id"], i=i, hyp=h, ref=r, conf=w["confidence"] if w["confidence"] is not None else 1.0,
                                wrong=r != h, quote_only=(r is not None and r != h and Q.sub("", r) == Q.sub("", h)),
                                disagree=(other[i] != h) if other else None, words=hw, prev=ctx_prev, next=ctx_next))
    return out

tol = json.load(open("/tmp/claude-0/toledano_pages.json"))
v2 = json.load(open("/tmp/claude-0/v2copy_pages.json"))
mh = json.load(open("/tmp/claude-0/mhrht_pages.json"))
rows = rows_from(tol, "toledano-base")
rows += rows_from({k: tol[k] for k in ("2", "6", "10")}, "toledano-v2", hyp_pages=v2, second=True)
rows += rows_from(mh, "maharhat-base")
json.dump(rows, open("/tmp/claude-0/exp/rows.json", "w"), ensure_ascii=False)
import collections
c = collections.defaultdict(lambda: [0, 0, 0])
for r in rows: c[r["ds"]][0] += 1; c[r["ds"]][1] += r["wrong"]; c[r["ds"]][2] += r["wrong"] and not r["quote_only"]
for k, (n, w, real) in c.items(): print(k, "words", n, "wrong", w, f"({w/n:.1%})", "letter errors", real)
