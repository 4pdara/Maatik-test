"""Blind transcription by Gemini alone (the owner, 22.12.2026: "בא נעשה את הניסוי הזה גם כן").

The same strips of about 6 lines the AI check sends (review.bands, review.band_jpeg), but WITHOUT
the engine's text: Gemini reads the lines itself, one answer per line. Measured against the
approved text like the other runs, letters and words, with ׳ and ״ as one sign (and, for
comparison, the plain count). Beside it, the engine that read the same lines (the model given,
the calibrated model of a calib-experiment for ליקוטי הלכות), and where the two agree and where
they do not: a word both read the same way is right how often (a possible doubt signal: a word
they disagree on is the one to look at).

Each request's worst cost is reserved before it is sent, and nothing is sent past max_usd.
dry=True asks no AI: it reads, counts the lines and strips, and prices the plan.
Writes report.json (numbers only) and blind.json (per line: what each read, for the experiment
page); with view_root, also the run for the "ניסוי הגהה" page (view_export).
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

from . import proofread_compare as pc
from . import review
from . import rules_experiment as rx
from . import view_export
from .calibrate import _write_alto, read_lines
from .metrics import normalize, score

PROMPT = """This image shows {n} consecutive lines of a handwritten rabbinic Hebrew and Aramaic manuscript
(Sephardic / Moroccan semi-cursive script, 18th to 20th century), top to bottom. Each line is read
right to left. The top and bottom of the image may show strokes from lines outside these {n}: leave
them out.

Transcribe each of the {n} lines exactly as written, letter by letter:
- Copy what the scribe wrote, even a rare, odd or misspelled form. Do not modernize spelling, fix
  grammar, expand abbreviations or replace a word with a familiar one. Copy names, abbreviations and
  numbers glyph by glyph.
- Keep the abbreviation marks that are visible (׳ or ״). A dot or a short line above an
  abbreviation is such a mark: write ״ (׳ for a single letter).
- Keep a maqaf ־ when visible. Add no punctuation, brackets or vowel points that are not in the image.
- A word the scribe crossed out stays, wrapped in ~~ ~~ (for example ~~אמר~~).
- A word written above the line with an insertion mark goes in at the marked place.
- A word split across two lines stays split; do not join it and do not add a hyphen.
- Where a word cannot be read, write your best reading of its letters; never leave a line out.

Answer with JSON only: {{"lines": [{{"line": 1, "text": "..."}}, ...]}}, one item for each line 1 to {n},
in order."""

SCHEMA = {
    "type": "object",
    "properties": {"lines": {"type": "array", "items": {
        "type": "object", "properties": {"line": {"type": "integer"}, "text": {"type": "string"}},
        "required": ["line", "text"], "additionalProperties": False}}},
    "required": ["lines"], "additionalProperties": False,
}

# Neon low, per strip of about 6 lines: about 3,500 tokens in (the scan and this request, no lists)
# and about the same thinking and answer as the check (21.12.2026: 1.40$ for 25 strips over the
# calibrated reading). A guess until it runs.
EXPECTED_PER_BAND = {("gemini-4-neon", "low"): 0.058, ("gemini-helium", "low"): 0.021}
INPUT_GUESS = 5000


def ask(img: Path, band: list[dict], prompt: str = PROMPT) -> tuple[dict[str, str], dict, str | None]:
    """(line id -> what Gemini read, use, error) for one strip."""
    got, use, err = pc.ask_gemini_json(img, band, prompt.format(n=len(band)), SCHEMA)
    if err or not got:
        return {}, use, err or "no answer"
    out = {}
    for item in got.get("lines") or []:
        if isinstance(item, dict) and isinstance(item.get("line"), int) and 1 <= item["line"] <= len(band):
            out[band[item["line"] - 1]["id"]] = str(item.get("text") or "").strip()
    return out, use, None


def _words(s: str) -> list[str]:
    return normalize(review.plain(s), quotes_same=True).split()


def _right_words(hyp: str, ref: str) -> list[bool]:
    """For each word of hyp: is it a word of ref in the same place (an equal run of words)?"""
    h, r = _words(hyp), _words(ref)
    ok = [False] * len(h)
    for a, b, size in SequenceMatcher(None, h, r, autojunk=False).get_matching_blocks():
        for k in range(size):
            ok[a + k] = True
    return ok


def agreement(engine: dict[str, str], blind: dict[str, str], ref: dict[str, str]) -> dict:
    """Word by word, where the engine and the blind reading agree and where they do not, and how
    often the engine's word is right in each case (and the blind word where they differ)."""
    agree = agree_ok = differ = differ_engine_ok = blind_extra = blind_extra_ok = 0
    lines_same = 0
    for lid, r in ref.items():
        e, b = engine.get(lid, ""), blind.get(lid)
        if b is None:
            continue
        ew, bw = _words(e), _words(b)
        if ew == bw:
            lines_same += 1
        e_ok, b_ok = _right_words(e, r), _right_words(b, r)
        same_e, same_b = [False] * len(ew), [False] * len(bw)
        for a, c, size in SequenceMatcher(None, ew, bw, autojunk=False).get_matching_blocks():
            for k in range(size):
                same_e[a + k], same_b[c + k] = True, True
        for k in range(len(ew)):
            if same_e[k]:
                agree += 1
                agree_ok += e_ok[k]
            else:
                differ += 1
                differ_engine_ok += e_ok[k]
        for k in range(len(bw)):
            if not same_b[k]:
                blind_extra += 1
                blind_extra_ok += b_ok[k]
    pct = lambda a, b: round(a / b, 4) if b else None
    return {"lines": len(ref), "lines_read_the_same": lines_same,
            "engine_words": agree + differ, "agree_words": agree, "agree_right": agree_ok,
            "agree_accuracy": pct(agree_ok, agree), "differ_words": differ, "differ_engine_right": differ_engine_ok,
            "differ_engine_accuracy": pct(differ_engine_ok, differ), "blind_words_differing": blind_extra,
            "differ_blind_right": blind_extra_ok, "differ_blind_accuracy": pct(blind_extra_ok, blind_extra)}


def run(ms_dir: Path, model: Path, pages: list[int], out_dir: Path, *, gemini_model: str = "gemini-4-neon",
        level: str = "low", max_usd: float, max_output: int = 12000, workers: int = 4, threads: int = 3,
        dry: bool = True, asker=None, view_root: Path | None = None, view_set: str = "calib") -> dict:
    t0 = time.monotonic()
    if len(set(pages)) != len(pages) or not pages:
        raise ValueError("give the pages once each")
    out_dir.mkdir(parents=True, exist_ok=True)
    asker = asker or ask
    loaded = rx._pages(ms_dir, pages)
    (out_dir / "work" / "in").mkdir(parents=True, exist_ok=True)
    altos = [_write_alto(tp, img, out_dir / "work" / "in" / f"{n:04d}.xml") for n, tp, img in loaded]
    rows = read_lines(model, altos, out_dir / "work" / "read", threads)
    hyp = {f"{stem}/{lid}": h for stem, lid, _, h in rows}
    ref = {f"{stem}/{lid}": r for stem, lid, r, _ in rows}
    # the same strips as the AI check (only lines the engine gave text are in a strip there too)
    bands_of = {n: review.bands([dict(l, id=f"{n:04d}/{l['id']}", text=hyp[f"{n:04d}/{l['id']}"])
                                 for l in tp["lines"] if f"{n:04d}/{l['id']}" in ref])
                for n, tp, _ in loaded}
    img_of = {n: img for n, _, img in loaded}
    jobs = [(n, b) for n in pages for b in bands_of[n]]
    in_bands = {l["id"] for _, b in jobs for l in b}
    ref = {k: v for k, v in ref.items() if k in in_bands}
    hyp = {k: v for k, v in hyp.items() if k in in_bands}

    pc.set_gemini_model(gemini_model)
    pc.GEMINI["thinking_level"] = level
    pc.GEMINI["max_output_tokens"] = max_output
    pc.GEMINI["input_tokens_guess"] = INPUT_GUESS
    worst = pc.worst_cost("gemini")
    per = EXPECTED_PER_BAND.get((gemini_model, level))
    engine = {"plain": score([(hyp[l], ref[l]) for l in ref]),
              "quotes_same": score([(hyp[l], ref[l]) for l in ref], quotes_same=True)}
    report = {"kind": "blind-run", "manuscript": ms_dir.name, "pages": pages, "lines": len(ref),
              "words": engine["plain"]["words"], "bands": len(jobs), "reading_model": model.name,
              "gemini": {"model": gemini_model, "thinking_level": level, "max_output_tokens": max_output},
              "max_usd": max_usd, "dry": dry, "engine": engine,
              "plan": {"worst_usd": round(worst * len(jobs), 2), "expected_usd": round(per * len(jobs), 2) if per else None},
              "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if dry:
        report["seconds"] = round(time.monotonic() - t0, 1)
        (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        return report

    spent, blind, errors, stopped = 0.0, {}, 0, False
    use_sum = {"input_tokens": 0, "output_tokens": 0, "usd": 0.0}
    for i in range(0, len(jobs), workers):
        batch = jobs[i:i + workers]
        if spent + worst * len(batch) > max_usd:
            stopped = True
            break
        with ThreadPoolExecutor(workers) as ex:
            answers = list(ex.map(lambda j: asker(img_of[j[0]], j[1]), batch))
        for got, use, err in answers:
            # a failed request stays counted at its worst: it may have been billed anyway
            spent += worst if err else (use.get("usd") or 0.0)
            errors += bool(err)
            blind.update(got)
            for k in use_sum:
                use_sum[k] += use.get(k) or 0
        print(f"[blind] {min(i + workers, len(jobs))}/{len(jobs)} strips, {round(spent, 3)}$", flush=True)
    answered = {l: ref[l] for l in ref if l in blind}
    pairs = [(review.plain(blind[l]), ref[l]) for l in answered]
    report.update({
        "answered_lines": len(answered), "errors": errors, "stopped_at_cap": stopped,
        "blind": {"plain": score(pairs), "quotes_same": score(pairs, quotes_same=True)},
        # the engine on the same lines only, to compare like with like when some strips failed
        "engine_on_answered": {"plain": score([(hyp[l], ref[l]) for l in answered]),
                               "quotes_same": score([(hyp[l], ref[l]) for l in answered], quotes_same=True)},
        "agreement": agreement(hyp, blind, answered),
        "strikes": sum(len(review.struck(blind[l])) for l in answered),
        "usd": round(use_sum["usd"], 4), "input_tokens": use_sum["input_tokens"], "output_tokens": use_sum["output_tokens"],
        "seconds": round(time.monotonic() - t0, 1)})
    per_line = [{"line_id": l, "engine": hyp[l], "blind": blind.get(l), "approved": ref[l]} for l in ref]
    (out_dir / "blind.json").write_text(json.dumps(per_line, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    if pc.RAW:
        (out_dir / "raw-blind.json").write_text(json.dumps(pc.RAW, ensure_ascii=False, indent=1), encoding="utf-8")
        pc.RAW.clear()
    if view_root is not None:
        # on the page, the blind reading shows as one change of the whole line where it differs
        fixes = []
        for l in answered:
            b = review.plain(blind[l])
            if normalize(b) != normalize(hyp[l]):
                d0, d1 = pc._dist(hyp[l], ref[l]), pc._dist(b, ref[l])
                fixes.append({"line_id": l, "from": hyp[l], "to": blind[l], "kind": "word", "why": "קריאה עיוורת",
                              "verdict": "right" if d1 < d0 else "harmful" if d1 > d0 else "neutral",
                              "before": hyp[l], "after": b})
        verdicts = {v: sum(1 for f in fixes if f["verdict"] == v) for v in ("right", "harmful", "neutral", "not_applied")}
        view_export.write(view_root, out_dir.name, view_set, out_dir / "work" / "in", out_dir / "work" / "read",
                          manuscript=ms_dir.name, raw=engine["plain"], reading_model=model.name,
                          proofreaders={f"{gemini_model.split('-')[-1]}_blind": {"fixes": fixes, "doubts": [], "res": {
                              "after": report["blind"]["plain"], "verdicts": verdicts, "usd": report["usd"],
                              "answered_lines": len(answered), "quotes_same": report["blind"]["quotes_same"],
                              "label": f"{'Neon' if 'neon' in gemini_model else gemini_model} לבד, תעתוק עיוור (בלי טקסט המנוע), חשיבה {level}"}}},
                          gemini={"model": gemini_model, "thinking_level": level},
                          extra={"source": f"blind-run/{out_dir.name}"})
    return report
