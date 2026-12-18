"""BEREL (dicta-il/BEREL_3.0, rabbinic Hebrew BERT): how likely each word the model read is,
given the words around it (previous line, its line, next line, all as the model read them).
Pseudo log-likelihood: each sub-token masked in turn; the word's score is the mean log-prob."""
import json, math, time, torch
from transformers import AutoTokenizer, AutoModelForMaskedLM
torch.set_num_threads(8)
tok = AutoTokenizer.from_pretrained("dicta-il/BEREL_3.0")
m = AutoModelForMaskedLM.from_pretrained("dicta-il/BEREL_3.0").eval()
rows = json.load(open("/tmp/claude-0/exp/rows.json"))
by_line = {}
for k, r in enumerate(rows):
    by_line.setdefault((r["ds"], r["line"]), []).append(k)
t0 = time.time()
for n, ((ds, lid), ks) in enumerate(by_line.items()):
    r0 = rows[ks[0]]
    prev = tok.tokenize(r0["prev"])[-60:]
    nxt = tok.tokenize(r0["next"])[:60]
    pieces = [tok.tokenize(w) or [tok.unk_token] for w in r0["words"]]
    seq = [tok.cls_token] + prev + [t for p in pieces for t in p] + nxt + [tok.sep_token]
    ids = torch.tensor(tok.convert_tokens_to_ids(seq))
    start = 1 + len(prev)
    spans, pos = [], start
    for p in pieces:
        spans.append((pos, pos + len(p))); pos += len(p)
    masked, where = [], []
    for wi, (a, b) in enumerate(spans):
        for t in range(a, b):
            x = ids.clone(); x[t] = tok.mask_token_id; masked.append(x); where.append((wi, t))
    with torch.no_grad():
        logits = m(input_ids=torch.stack(masked)).logits
    lp = torch.log_softmax(logits, -1)
    score = [[] for _ in pieces]
    for row, (wi, t) in enumerate(where):
        score[wi].append(lp[row, t, ids[t]].item())
    for k, s in zip(ks, score):
        rows[k]["lm"] = sum(s) / len(s)
        rows[k]["lm_min"] = min(s)
        rows[k]["pieces"] = len(s)
    if n % 100 == 0:
        print(n, len(by_line), round(time.time() - t0), "s", flush=True)
for r in rows:
    r.pop("words", None); r.pop("prev", None); r.pop("next", None)
json.dump(rows, open("/tmp/claude-0/exp/rows_lm.json", "w"), ensure_ascii=False)
print("done", round(time.time() - t0), "s")
