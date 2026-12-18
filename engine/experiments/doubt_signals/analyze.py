import json, math, pickle, re, collections
import numpy as np
from sklearn.linear_model import LogisticRegression
rows = json.load(open("/tmp/claude-0/exp/rows_lm.json"))
lex = pickle.load(open("/tmp/claude-0/exp/lexicon.pkl", "rb"))
P = re.compile(r"^[.,:;!?()\[\]]+|[.,:;!?()\[\]]+$")
for r in rows:
    w = P.sub("", r["hyp"]).replace("״", '"').replace("׳", "'")
    r["lexc"] = lex.get(w, 0)
    r["len"] = len(w)
BUDGETS = (0.05, 0.10, 0.15, 0.20, 0.25, 0.30)
def recall(rs, score, budgets=BUDGETS, letters=False):
    order = sorted(range(len(rs)), key=lambda k: -score[k])
    target = [r["wrong"] and (not letters or not r["quote_only"]) for r in rs]
    tot = sum(target); out = []
    for b in budgets:
        n = int(round(b * len(rs)))
        out.append(sum(target[k] for k in order[:n]) / tot if tot else 0)
    return out
def feats(r):
    return [1 - r["conf"], -r["lm"], -r["lm_min"], -math.log1p(r["lexc"]), float(r["lexc"] == 0), r["pieces"], r["len"]]
ds = collections.defaultdict(list)
for r in rows: ds[r["ds"]].append(r)
signals = {
    "ביטחון המודל": lambda r: 1 - r["conf"],
    "מילון (מילה נדירה/לא קיימת בספרות)": lambda r: -math.log1p(r["lexc"]),
    "מודל שפה (BEREL)": lambda r: -r["lm"],
}
def fit(train):
    X = np.array([feats(r) for r in train]); y = np.array([r["wrong"] for r in train])
    mu, sd = X.mean(0), X.std(0) + 1e-9
    clf = LogisticRegression(max_iter=2000).fit((X - mu) / sd, y)
    return lambda r: clf.decision_function(((np.array([feats(r)]) - mu) / sd))[0]
combos = {
    "משולב, אומן על טולידאנו (בסיס)": fit(ds["toledano-base"]),
    "משולב, אומן על מהרחט": fit(ds["maharhat-base"]),
}
res = {}
for name in ("toledano-v2", "maharhat-base", "toledano-base"):
    rs = ds[name]
    res[name] = {"words": len(rs), "wrong": sum(r["wrong"] for r in rs), "letters": sum(r["wrong"] and not r["quote_only"] for r in rs), "rows": {}}
    now = [1.0 if r["conf"] < 0.8 else 0.0 for r in rs]
    flagged_now = sum(now) / len(rs)
    caught_now = sum(1 for r, f in zip(rs, now) if f and r["wrong"]) / max(1, sum(r["wrong"] for r in rs))
    res[name]["today"] = (flagged_now, caught_now)
    for sname, f in signals.items():
        sc = [f(r) for r in rs]
        res[name]["rows"][sname] = (recall(rs, sc), recall(rs, sc, letters=True))
    if name == "toledano-v2":
        sc = [(1.0 if r["disagree"] else 0.0) + 0.001 * (1 - r["conf"]) for r in rs]
        res[name]["rows"]["מחלוקת בין שני מודלים"] = (recall(rs, sc), recall(rs, sc, letters=True))
    for cname, f in combos.items():
        if ("טולידאנו" in cname and name == "toledano-base") or ("מהרחט" in cname and name == "maharhat-base"):
            continue  # never score on the data it was fitted on
        sc = [f(r) for r in rs]
        if name == "toledano-v2":
            sc = [s + (2.0 if r["disagree"] else 0.0) for s, r in zip(sc, rs)]
        res[name]["rows"][cname + (" + מחלוקת" if name == "toledano-v2" else "")] = (recall(rs, sc), recall(rs, sc, letters=True))
json.dump(res, open("/tmp/claude-0/exp/results.json", "w"), ensure_ascii=False, indent=1)
for name, v in res.items():
    print(f"\n== {name}: {v['words']} words, {v['wrong']} wrong, {v['letters']} letter errors. today: flags {v['today'][0]:.1%}, catches {v['today'][1]:.0%}")
    print("signal".ljust(46), " ".join(f"{int(b*100)}%".rjust(5) for b in BUDGETS), "  | letters@15/20/25")
    for s, (a, l) in v["rows"].items():
        print(s.ljust(46), " ".join(f"{x:5.0%}" for x in a), "  |", " ".join(f"{x:4.0%}" for x in l[2:5]))
# OOV examples
oov = [r for r in ds["maharhat-base"] if r["lexc"] == 0][:15]
print("\nmaharhat OOV sample:", [(r["hyp"], r["ref"], r["wrong"]) for r in oov])
print("lexicon forms", len(lex), "tokens", sum(lex.values()))
