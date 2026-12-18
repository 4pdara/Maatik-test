"""Which words the engine probably read wrong: one score per word, from four signals.

Measured in docs/research/doubt-signals-2026-11.md. The signals:
- the engine's own confidence for the word;
- a lexicon of word forms counted in the Hebrew texts of Sefaria (a form no book has is suspect);
- BEREL (dicta-il/BEREL_3.0, a BERT for rabbinic Hebrew): how likely the word is where it
  stands, given the line before, its line and the line after, as the engine read them;
- disagreement: a second model read the same line, and read this word differently.

They are combined by a logistic regression fitted on Toledano and Maharhat (doubt_weights.py).
Two levels: "high" (probably wrong) and "check" (worth a look). The engine's text is never
changed: this only marks words (CLAUDE.md rule 3 is about changing text, which this never does).
"""
from __future__ import annotations

import gzip
import json
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

from .metrics import normalize

from .doubt_weights import WEIGHTS
BEREL = {"repo": "dicta-il/BEREL_3.0", "revision": "25dc07f2e622ba14eeea6c026eaa54f3586ceabf",
         "files": ["config.json", "model.safetensors", "tokenizer.json", "tokenizer_config.json", "vocab.txt"]}

# ---------------------------------------------------------------- the lexicon
_TAG = re.compile(r"<[^>]+>")
_MARKS = re.compile(r"[֑-ׇ]")  # niqqud and cantillation
_WORD = re.compile(r"[א-ת][א-ת\"'״׳]*[א-ת'׳]|[א-ת]")
_EDGE = re.compile(r"^[.,:;!?()\[\]]+|[.,:;!?()\[\]]+$")


def form(word: str) -> str:
    """The lexicon key of a word: no edge punctuation, plain quote signs."""
    return _EDGE.sub("", unicodedata.normalize("NFC", word)).replace("״", '"').replace("׳", "'")


def count_forms(text: str) -> Counter:
    """Word forms in a text (HTML tags, niqqud and cantillation removed)."""
    t = _MARKS.sub("", _TAG.sub(" ", unicodedata.normalize("NFC", text)))
    return Counter(w.replace("״", '"').replace("׳", "'") for w in _WORD.findall(t))


def save_lexicon(counts: Counter, path: Path) -> None:
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for w, c in counts.most_common():
            f.write(f"{w}\t{c}\n")


def load_lexicon(path: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            w, _, c = line.rstrip("\n").partition("\t")
            out[w] = int(c)
    return out


class Lexicon:
    """The counts behind the lexicon features: Sefaria, plus the extra open sources
    (lexicon_sources.py), the manuscript's own approved words and the words the person added
    to the dictionary (each of those counts as USER_COUNT). Looks like a dict to page_doubt."""

    USER_COUNT = 1000

    def __init__(self, base: dict[str, int], extras: list[dict[str, int]] | None = None,
                 own: dict[str, int] | None = None, user: set[str] | None = None):
        self.base, self.extras, self.own, self.user = base, extras or [], own or {}, user or set()

    def get(self, f: str, default: int = 0) -> int:
        n = self.base.get(f, 0) + sum(e.get(f, 0) for e in self.extras) + self.own.get(f, 0)
        n += self.USER_COUNT if f in self.user else 0
        return n or default


def known_forms(page: dict, user: set[str]) -> list[str]:
    """The forms of a page's words that the person added to the dictionary (the editor does not
    mark them)."""
    if not user:
        return []
    out = set()
    for l in page.get("lines", []):
        for w in normalize(l.get("text") or "").split(" ") + [normalize(x.get("text", "")) for x in l.get("words", [])]:
            f = form(_MARKS.sub("", w)) if w else ""
            if f in user:
                out.add(f)
    return sorted(out)


def valid_user_word(w: str) -> str | None:
    """A word the person may add to the dictionary, as its lexicon form; None if it is not one
    Hebrew word (letters and quote signs, at most 40 characters)."""
    f = form(_MARKS.sub("", normalize(w or "")))
    if not f or len(f) > 40 or " " in f or not _WORD.fullmatch(f.replace('"', "״").replace("'", "׳")):
        return None
    return f


# ---------------------------------------------------------------- words of a line
def word_align(hyp: list[str], ref: list[str]) -> list[str | None]:
    """For each word of hyp, the word of ref aligned with it (None if none)."""
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]))
    out: list[str | None] = [None] * m
    i, j = n, m
    while i and j:
        if d[i][j] == d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            out[j - 1] = ref[i - 1]
            i, j = i - 1, j - 1
        elif d[i][j] == d[i - 1][j] + 1:
            i -= 1
        else:
            j -= 1
    return out


def _engine_words(line: dict) -> list[dict]:
    return [w for w in line.get("words", []) if normalize(w.get("text", ""))]


# ---------------------------------------------------------------- the score
def score(conf: float, lm: float, lm_min: float, lexicon_count: int, pieces: int, length: int,
          disagree: bool) -> float:
    W = WEIGHTS
    x = [1 - conf, -lm, -lm_min, -math.log1p(lexicon_count), float(lexicon_count == 0), pieces, length]
    z = sum(c * (v - m) / s for c, v, m, s in zip(W["coef"], x, W["mean"], W["std"])) + W["intercept"]
    return z + (W["disagree"] if disagree else 0.0)


def lexicon_shift(s: float, old: int, new: int) -> float:
    """The score of a word when the lexicon count behind it changes from `old` to `new`, all
    else the same: the score is linear in the two lexicon features, so this is exact. Used to
    weigh a richer lexicon on marks already made, without the language model again."""
    W = WEIGHTS
    if old == new:
        return s
    d = math.log1p(old) - math.log1p(new)
    return (s + W["coef"][3] * d / W["std"][3]
            + W["coef"][4] * (float(new == 0) - float(old == 0)) / W["std"][4])


def level(s: float) -> str | None:
    if s >= WEIGHTS["high"]:
        return "high"
    if s >= WEIGHTS["check"]:
        return "check"
    return None


class LanguageModel:
    """BEREL, scoring each word of a line in context (pseudo log-likelihood)."""

    def __init__(self, path: str | Path, threads: int = 4):
        import torch
        from transformers import AutoModelForMaskedLM, AutoTokenizer

        torch.set_num_threads(threads)
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(str(path))
        self.model = AutoModelForMaskedLM.from_pretrained(str(path)).eval()

    def line(self, words: list[str], prev: str, nxt: str) -> list[tuple[float, float, int]]:
        """(mean log-prob, min log-prob, sub-tokens) for every word of the line."""
        tok, torch = self.tok, self.torch
        before = tok.tokenize(prev)[-60:]
        after = tok.tokenize(nxt)[:60]
        pieces = [tok.tokenize(w) or [tok.unk_token] for w in words]
        seq = [tok.cls_token] + before + [t for p in pieces for t in p] + after + [tok.sep_token]
        ids = torch.tensor(tok.convert_tokens_to_ids(seq))
        spans, pos = [], 1 + len(before)
        for p in pieces:
            spans.append((pos, pos + len(p)))
            pos += len(p)
        masked, where = [], []
        for wi, (a, b) in enumerate(spans):
            for t in range(a, b):
                x = ids.clone()
                x[t] = tok.mask_token_id
                masked.append(x)
                where.append((wi, t))
        out: list[list[float]] = [[] for _ in pieces]
        for k in range(0, len(masked), 64):
            with torch.no_grad():
                lp = torch.log_softmax(self.model(input_ids=torch.stack(masked[k:k + 64])).logits, -1)
            for row, (wi, t) in enumerate(where[k:k + 64]):
                out[wi].append(lp[row, t, ids[t]].item())
        return [(sum(s) / len(s), min(s), len(s)) for s in out]


def candidate_scores_fast(lm: LanguageModel, words: list[str], i: int, cands: list[str], prev: str, nxt: str) -> list[float]:
    """candidate_scores with one pass of the model per number of word pieces, not one per
    piece of every candidate: the word's place is masked once for each length, and each
    candidate of that length is scored by the log-probabilities of its pieces at the masked
    places (the mean). About ten times fewer passes (profile-doubt, 13.12.2026: the
    suggestions were 84 of 116 seconds on a page)."""
    tok, torch = lm.tok, lm.torch
    before = tok.tokenize(prev)[-60:]
    after = tok.tokenize(nxt)[:60]
    left = [t for w in words[:i] for t in (tok.tokenize(w) or [tok.unk_token])]
    right = [t for w in words[i + 1:] for t in (tok.tokenize(w) or [tok.unk_token])]
    pieces = [tok.tokenize(c) or [tok.unk_token] for c in cands]
    lengths = sorted({len(p) for p in pieces})
    seqs = []
    for n in lengths:
        seq = [tok.cls_token] + before + left + [tok.mask_token] * n + right + after + [tok.sep_token]
        seqs.append(torch.tensor(tok.convert_tokens_to_ids(seq)))
    width = max(len(x) for x in seqs)
    pad = torch.full((len(seqs), width), tok.pad_token_id)
    att = torch.zeros((len(seqs), width), dtype=torch.long)
    for r, x in enumerate(seqs):
        pad[r, :len(x)] = x
        att[r, :len(x)] = 1
    with torch.no_grad():
        lp = torch.log_softmax(lm.model(input_ids=pad, attention_mask=att).logits, -1)
    start = 1 + len(before) + len(left)
    row = {n: r for r, n in enumerate(lengths)}
    out = []
    for p in pieces:
        r = row[len(p)]
        ids = tok.convert_tokens_to_ids(p)
        out.append(sum(lp[r, start + j, t].item() for j, t in enumerate(ids)) / len(ids))
    return out


def candidate_scores(lm: LanguageModel, words: list[str], i: int, cands: list[str], prev: str, nxt: str) -> list[float]:
    """For each candidate reading of word `i` of a line, how well it fits there: the mean
    log-probability of its sub-tokens, each masked in turn, the rest of the line as the engine
    read it, with the line before and after (suggest.py)."""
    tok, torch = lm.tok, lm.torch
    before = tok.tokenize(prev)[-60:]
    after = tok.tokenize(nxt)[:60]
    left = [t for w in words[:i] for t in (tok.tokenize(w) or [tok.unk_token])]
    right = [t for w in words[i + 1:] for t in (tok.tokenize(w) or [tok.unk_token])]
    seqs, where = [], []
    for ci, c in enumerate(cands):
        piece = tok.tokenize(c) or [tok.unk_token]
        seq = [tok.cls_token] + before + left + piece + right + after + [tok.sep_token]
        ids = torch.tensor(tok.convert_tokens_to_ids(seq))
        start = 1 + len(before) + len(left)
        for t in range(start, start + len(piece)):
            x = ids.clone()
            x[t] = tok.mask_token_id
            seqs.append(x)
            where.append((ci, t, int(ids[t])))
    out: list[list[float]] = [[] for _ in cands]
    for k in range(0, len(seqs), 64):
        batch = seqs[k:k + 64]
        width = max(len(x) for x in batch)
        pad = torch.full((len(batch), width), tok.pad_token_id)
        att = torch.zeros((len(batch), width), dtype=torch.long)
        for r, x in enumerate(batch):
            pad[r, :len(x)] = x
            att[r, :len(x)] = 1
        with torch.no_grad():
            lp = torch.log_softmax(lm.model(input_ids=pad, attention_mask=att).logits, -1)
        for r, (ci, t, tid) in enumerate(where[k:k + 64]):
            out[ci].append(lp[r, t, tid].item())
    return [sum(s) / len(s) if s else -99.0 for s in out]


GUESSES = 4  # BEREL's own guesses added to a marked word's candidates (alternatives_for)
ALT_CANDIDATES = 10  # forms of the lexicon weighed for a marked word
ALT_CONTEXT_WORDS = 10  # words of the line before and after that the suggestions see


def fill_guesses(lm: LanguageModel, words: list[str], i: int, prev: str, nxt: str, k: int = 300) -> list[str]:
    """BEREL's own guesses for word `i`: the whole word masked as one token, with the line and
    the lines around, its `k` likeliest tokens that are whole words of letters."""
    tok, torch = lm.tok, lm.torch
    before = tok.tokenize(prev)[-60:] if prev else []
    after = tok.tokenize(nxt)[:60] if nxt else []
    left = before + [t for w in words[:i] for t in (tok.tokenize(w) or [tok.unk_token])]
    right = [t for w in words[i + 1:] for t in (tok.tokenize(w) or [tok.unk_token])] + after
    seq = [tok.cls_token] + left + [tok.mask_token] + right + [tok.sep_token]
    ids = torch.tensor([tok.convert_tokens_to_ids(seq)])
    with torch.no_grad():
        lp = torch.log_softmax(lm.model(input_ids=ids).logits[0, 1 + len(left)], -1)
    top = torch.topk(lp, k).indices.tolist()
    return [t for t in tok.convert_ids_to_tokens(top) if t and not t.startswith("##") and t.isalpha()]


def alternatives_for(lm: LanguageModel, words: list[str], i: int, word: str, prev: str, nxt: str,
                     index, own: dict[str, int] | None, n: int = 3, guesses: bool = True, fast: bool = True) -> list[str]:
    """Up to n readings to offer for a marked word, best first (suggest.py): forms of the
    lexicon and of the manuscript's approved lines within two letters, and BEREL's own guesses
    for the word within two letters (fill_guesses), ranked by the language model with a penalty
    per letter changed. Measured on the approved lines of 12 manuscripts (10.12.2026,
    experiments/ai_options localfix-context, 897 misread marked words): the right word among the
    first three for 45.8% without the guesses, 50.3% with them; first for 36.0% and 36.3%. The
    engine's own reading is not among them: the editor shows it anyway."""
    from . import suggest as sg

    # The suggestions were most of the marking's time (profile-doubt, 13.12.2026: 84 of 116
    # seconds on a page of 54 lines): fewer candidates, and the lines around cut to their
    # nearest words (every candidate is a pass of the model over the whole context).
    prev = " ".join(prev.split()[-ALT_CONTEXT_WORDS:])
    nxt = " ".join(nxt.split()[:ALT_CONTEXT_WORDS])
    rows = sg.candidates(word, index, own, limit=ALT_CANDIDATES)
    if guesses and lm is not None:
        # BEREL's likeliest guesses near the reading, at most GUESSES of them: every candidate
        # costs a pass of the model per piece, and all the guesses near the reading made the
        # marking of a manuscript take an hour instead of a minute (13.12.2026).
        have, added = {r[0] for r in rows}, 0
        for g in fill_guesses(lm, words, i, prev, nxt):
            if added >= GUESSES:
                break
            d = sg.letter_distance(word, g)
            if g not in have and d <= 2.0:
                rows.append((g, index.counts.get(g, 0), d))
                have.add(g)
                added += 1
    if len(rows) < 2:
        return []
    scorer = candidate_scores_fast if fast and lm is not None and hasattr(lm, "tok") else candidate_scores
    lms = scorer(lm, words, i, [w for w, _, _ in rows], prev, nxt)
    return [w for w, _ in sg.rank(rows, lms, freq=0.0, dist=1.0) if w != word][:n]


def joined_check(lm: LanguageModel, words: list[str], i: int, word: str, prev: str, nxt: str, splitter,
                 lexicon: dict[str, int], own: dict[str, int] | None, marked: bool) -> dict | None:
    """Was `word` two words read without the space between them (joined.py)? For a word not
    marked otherwise: only whole words of the lexicon, the joined form rare in the lexicon and not
    in the manuscript's approved lines, and the language model clearly for the two words; then
    {"split": "first second", "mark": True}. For a word already marked: abbreviations and one
    letter off allowed too, and the two words are offered first when the model clearly prefers them. The thresholds are
    measured (engine/scripts/joined_experiment.py, JOINED)."""
    from . import joined as J

    T = J.JOINED
    if own and own.get(word, 0) > 0:
        return None
    if marked:
        rows = J.splits(word, splitter, near=True, limit=3)
    else:
        if lexicon.get(word, 0) > T["joined_max_count"]:
            return None
        rows = [r for r in J.splits(word, splitter, abbrev=False, limit=3) if r[1] >= T["part_min_count"]]
    if not rows:
        return None
    sc = candidate_scores(lm, words, i, [word] + [r[0] for r in rows], prev, nxt)
    best = max(range(1, len(sc)), key=lambda j: sc[j])
    margin = sc[best] - sc[0]
    if marked:
        if margin < T["offer_margin"]:
            return None
        return {"split": rows[best - 1][0], "mark": True, "dist": rows[best - 1][2]}
    if margin < T["mark_margin"]:
        return None
    return {"split": rows[best - 1][0], "mark": True, "dist": rows[best - 1][2]}


def place_split(lm: LanguageModel, words: list[str], i: int, word: str, prev: str, nxt: str,
                alt: list[str], j: dict, n: int = 3) -> list[str]:
    """The readings to offer for a word already marked, with the two words of joined_check among
    them: first when they fit at least as well as the best single word (the same ranking as
    alternatives_for: the language model less one per letter changed), second otherwise."""
    from .suggest import letter_distance

    alt = [a for a in alt if a != j["split"]]
    if not alt:
        return [j["split"]]
    sc = candidate_scores(lm, words, i, [alt[0], j["split"]], prev, nxt)
    if sc[1] - j.get("dist", 0) >= sc[0] - letter_distance(alt[0], word):
        return [j["split"]] + alt[:n - 1]
    return [alt[0], j["split"]] + alt[1:n - 1]


def page_doubt(page: dict, lm: LanguageModel, lexicon: dict[str, int],
               second: dict[str, str] | None = None, *, index=None, own: dict[str, int] | None = None,
               alternatives: int = 3, splitter=None) -> dict[str, list[dict]]:
    """{line id: [{"s": score, "level": "high"|"check"|None}, ...]} for the engine's words of
    every engine line. `second`: {line id: what a second model read on that line}. With
    `splitter` (joined.SplitIndex): words read without the space between two words get
    "joined": True, at least the level "check", and the two words first among "alt"."""
    lines = sorted(page["lines"], key=lambda l: l["order"])
    out: dict[str, list[dict]] = {}
    for k, l in enumerate(lines):
        if l["source"] != "engine" or l.get("region") == "decoration":
            continue
        words = _engine_words(l)
        if not words:
            continue
        hw = [normalize(w["text"]) for w in words]
        prev = normalize(lines[k - 1].get("engine_text") or "") if k > 0 else ""
        nxt = normalize(lines[k + 1].get("engine_text") or "") if k + 1 < len(lines) else ""
        lms = lm.line(hw, prev, nxt)
        other = word_align(hw, normalize(second[l["id"]]).split(" ")) if second and l["id"] in second else None
        marks = []
        for i, (w, h, (m, mn, pieces)) in enumerate(zip(words, hw, lms)):
            f = form(h)
            s = score(w["confidence"] if w.get("confidence") is not None else 1.0, m, mn,
                      lexicon.get(f, 0), pieces, len(f), bool(other) and other[i] != h)
            mark = {"s": round(s, 3), "level": level(s), "n": lexicon.get(f, 0)}
            if index is not None and mark["level"]:
                mark["alt"] = alternatives_for(lm, hw, i, f, prev, nxt, index, own, alternatives)
            if splitter is not None and len(f) >= 4:
                j = joined_check(lm, hw, i, f, prev, nxt, splitter, lexicon, own, bool(mark["level"]))
                if j:
                    if not mark["level"]:
                        # Marked only for this: "maybe a space is missing".
                        mark.update(level="check", joined=True, alt=[j["split"]])
                    else:
                        mark["alt"] = place_split(lm, hw, i, f, prev, nxt, mark.get("alt", []), j, alternatives)
            marks.append(mark)
        out[l["id"]] = marks
    return out
