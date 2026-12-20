"""Does a rules package help the AI proofreader? (the owner, 20.12.2026: "תעשה את הריצה הזו על
קלוד אופוס").

One manuscript, the general model's reading, two runs on the same test pages:
  A: the site's AI check request as it is (review.PROMPT);
  B: the same request, and after it the rules package:
     1. the owner's general rules (written with Gemini in another chat, 20.12.2026), with doubt
        as a separate field instead of [ספק: ...] inside the text;
     2. the engine's mistakes in this manuscript: its reading of the learning pages against the
        approved text (letter swaps and word pairs);
     3. this manuscript's glossary: abbreviations and frequent words of the approved text of the
        learning pages;
     4. the proofreader's own mistakes: it proofreads the learning pages with request A first,
        and the corrections that broke an approved word become examples.
Everything in the package comes from the learning pages only; the test pages are never used to
build it. Corrections marked as doubtful in B are kept apart and not taken (they would be shown
to the person, not put in the text); they are judged separately.

Writes a run folder in the proofread-compare layout, so the "ניסוי הגהה" page shows it: the
reading "general", the proofreader "claude" (A) and "claude_rules" (B). Also writes package.json
and package.txt (the text that B added to the request). The report holds numbers only.
"""

from __future__ import annotations

import json
import re
import time
from collections import Counter
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

from . import proofread_compare as pc
from . import review
from .calibrate import _write_alto, load_json, read_lines
from .metrics import score
from . import pagejson as pj

# The owner's rules, in the words of the request (English, as the rest of the request). Taken from
# the six groups he sent on 20.12.2026; the [ספק: ...] mark became the "doubt" field.
OWNER_RULES = """Rules for these manuscripts (Sephardic / Moroccan semi-cursive script):
1. Stay with the letters the OCR read. Do not replace a word with a phrase you know from Talmudic or halachic sources when it moves away from those letters. Prefer the usual letter confusions of this script before any other guess: ל/ר/ד/ה, ת/ר/ח/ה, ב/כ, ו/נ, ג/ד/ה.
2. Do not normalize. If a word, a spelling or an abbreviation in the OCR is valid rabbinic Hebrew or Aramaic, leave it as it is. Do not drop letters or numbers that the OCR has.
3. Do not delete words. A word written twice by the scribe stays twice. Section numbers, page numbers and headings stay as they are.
4. Minimal punctuation: do not add colons or other marks that are not in the image.
5. Keep the abbreviations and the names of rabbis and families of these manuscripts as they are written (see the glossary below when there is one).
6. Doubt: when a word is too damaged to decide and a correction could change the meaning, set "doubt" to true on that correction instead of guessing. Never write brackets or notes inside "to"."""

SCHEMA_DOUBT = json.loads(json.dumps(review.SCHEMA))
_item = SCHEMA_DOUBT["properties"]["fixes"]["items"]
_item["properties"]["doubt"] = {"type": "boolean"}
_item["required"] = [*_item["required"], "doubt"]

_ABBR = re.compile(r"[\"'״׳]")


def _pages(ms_dir: Path, numbers: list[int]) -> list[tuple[int, dict, Path]]:
    out = []
    for n in numbers:
        page = load_json(ms_dir / "pages" / f"{n:04d}.json")
        if not page:
            raise ValueError(f"page {n} is missing")
        tp = pj.training_page(page)
        if not tp["lines"]:
            raise ValueError(f"page {n} has no approved lines")
        out.append((n, tp, ms_dir / "pages" / page["image"]["file"]))
    return out


def engine_mistakes(pairs: list[tuple[str, str]], top_letters: int = 25, top_words: int = 30) -> dict:
    """What the engine reads wrong: letter swaps (inside words of the same place) and word pairs,
    each with how many times, from (reading, approved) pairs of lines."""
    letters, words = Counter(), Counter()
    for hyp, ref in pairs:
        hw, rw = hyp.split(), ref.split()
        for op, a1, a2, b1, b2 in SequenceMatcher(None, hw, rw, autojunk=False).get_opcodes():
            if op != "replace":
                continue
            for h, r in zip(hw[a1:a2], rw[b1:b2]):
                if h == r:
                    continue
                words[(h, r)] += 1
                for op2, c1, c2, d1, d2 in SequenceMatcher(None, h, r, autojunk=False).get_opcodes():
                    if op2 == "replace" and c2 - c1 == d2 - d1 == 1:
                        letters[(h[c1], r[d1])] += 1
    return {"letters": [[a, b, n] for (a, b), n in letters.most_common(top_letters) if n >= 2],
            "words": [[a, b, n] for (a, b), n in words.most_common(top_words) if n >= 1]}


def glossary(refs: list[str], top_abbr: int = 60, top_words: int = 60) -> dict:
    """Abbreviations and frequent words of the approved text, with how many times."""
    toks = [t for r in refs for t in r.split()]
    abbr = Counter(t for t in toks if _ABBR.search(t) and len(review.letters(t)) >= 2)
    common = Counter(t for t in toks if not _ABBR.search(t) and len(t) >= 3)
    return {"abbreviations": [[t, n] for t, n in abbr.most_common(top_abbr)],
            "words": [[t, n] for t, n in common.most_common(top_words) if n >= 2]}


def own_mistakes(judged: list[dict], top: int = 20) -> list[dict]:
    """The proofreader's corrections that moved a line away from the approved text."""
    bad = [j for j in judged if j.get("verdict") == "harmful"]
    return [{"from": j["from"], "to": j["to"], "approved": j.get("approved", "")} for j in bad[:top]]


def package_text(mistakes: dict, gloss: dict, own: list[dict]) -> str:
    parts = [OWNER_RULES]
    if mistakes["letters"] or mistakes["words"]:
        lines = ["", "The OCR engine's usual mistakes in this manuscript (OCR -> approved text, times seen on other pages):"]
        lines += [f"- letter {a} read where the manuscript has {b} ({n})" for a, b, n in mistakes["letters"]]
        lines += [f"- word \"{a}\" read where the manuscript has \"{b}\" ({n})" for a, b, n in mistakes["words"]]
        parts.append("\n".join(lines))
    if gloss["abbreviations"] or gloss["words"]:
        lines = ["", "Glossary of this manuscript (as written in its approved text; keep these forms):"]
        if gloss["abbreviations"]:
            lines.append("Abbreviations: " + ", ".join(t for t, _ in gloss["abbreviations"]))
        if gloss["words"]:
            lines.append("Frequent words: " + ", ".join(t for t, _ in gloss["words"]))
        parts.append("\n".join(lines))
    if own:
        lines = ["", "Your own past mistakes on other pages of this manuscript (do not repeat them):"]
        lines += [f"- you changed \"{o['from']}\" to \"{o['to']}\", but the approved line is: {o['approved']}" for o in own]
        parts.append("\n".join(lines))
    return "\n".join(parts)


def _doubt_key(f: dict) -> tuple:
    return (f.get("line"), str(f.get("from") or "").strip(), str(f.get("to") or "").strip())


def run(ms_dir: Path, model: Path, learn: list[int], test: list[int], out_dir: Path, *,
        effort: str = "low", max_usd: float = 5.0, threads: int = 3, workers: int = 4) -> dict:
    import anthropic

    if set(learn) & set(test):
        raise ValueError("a learning page is also a test page")
    t0 = time.monotonic()
    out_dir.mkdir(parents=True, exist_ok=True)
    client = anthropic.Anthropic(max_retries=4)
    learn_pages, test_pages = _pages(ms_dir, learn), _pages(ms_dir, test)

    def read(pages, name):
        (out_dir / "work" / f"in-{name}").mkdir(parents=True, exist_ok=True)
        altos = [_write_alto(tp, img, out_dir / "work" / f"in-{name}" / f"{n:04d}.xml") for n, tp, img in pages]
        rows = read_lines(model, altos, out_dir / "work" / f"read-{name}", threads)
        return {lid: h for _, lid, _, h in rows}, {lid: r for _, lid, r, _ in rows}

    print(f"[read] {sum(len(tp['lines']) for _, tp, _ in learn_pages)} learning lines, "
          f"{sum(len(tp['lines']) for _, tp, _ in test_pages)} test lines", flush=True)
    l_hyp, l_ref = read(learn_pages, "learn")
    t_hyp, t_ref = read(test_pages, "general")
    # the experiment page reads work/in and work/read-general
    (out_dir / "work" / "in").mkdir(parents=True, exist_ok=True)
    for f in (out_dir / "work" / "in-general").glob("*.xml"):
        (out_dir / "work" / "in" / f.name).write_bytes(f.read_bytes())

    spent = {"usd": 0.0}
    ask_a = lambda img, band: review.ask_band(client, img, band, effort=effort)

    # 1. the proofreader's own mistakes, from the learning pages with request A
    learn_res = pc._proofread("claude", ask_a, "learn", learn_pages, l_hyp, l_ref, out_dir, workers, spent, max_usd)
    learn_judged = json.loads((out_dir / "fixes-learn-claude.json").read_text(encoding="utf-8"))

    mistakes = engine_mistakes([(l_hyp[l], l_ref[l]) for l in l_ref])
    gloss = glossary(list(l_ref.values()))
    own = own_mistakes(learn_judged)
    text = package_text(mistakes, gloss, own)
    (out_dir / "package.json").write_text(json.dumps({"engine_mistakes": mistakes, "glossary": gloss, "own_mistakes": own},
                                                     ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "package.txt").write_text(text, encoding="utf-8")
    prompt_b = review.PROMPT + "\n\n" + text.replace("{", "{{").replace("}", "}}")

    # 2. A and B on the test pages
    res_a = pc._proofread("claude", ask_a, "general", test_pages, t_hyp, t_ref, out_dir, workers, spent, max_usd)
    raw_b: list = []

    def ask_b(img, band):
        got: list = []
        fixes, use, err = review.ask_band(client, img, band, effort=effort, prompt=prompt_b,
                                          schema=SCHEMA_DOUBT, raw_out=got)
        doubtful = {_doubt_key(f) for _, fs in got for f in fs if isinstance(f, dict) and f.get("doubt")}
        keep, held = [], []
        for f in fixes:
            line_no = next(i + 1 for i, l in enumerate(band) if l["id"] == f["line_id"])
            (held if (line_no, f["from"], f["to"]) in doubtful else keep).append(f)
        raw_b.extend(held)
        return keep, use, err

    # _proofread names its file by reading and proofreader, so A's file is moved aside while B
    # runs and B's is renamed after
    a_file, keep_a = out_dir / "fixes-general-claude.json", out_dir / "fixes-general-claude.A.json"
    a_file.rename(keep_a)
    res_b = pc._proofread("claude", ask_b, "general", test_pages, t_hyp, t_ref, out_dir, workers, spent, max_usd)
    a_file.rename(out_dir / "fixes-general-claude_rules.json")
    keep_a.rename(a_file)
    doubts = []
    for f in raw_b:
        _, j = pc.apply_fixes(t_hyp[f["line_id"]], t_ref[f["line_id"]], [f])
        doubts += j
    (out_dir / "doubts-general-claude_rules.json").write_text(json.dumps(doubts, ensure_ascii=False, indent=1), encoding="utf-8")

    for r in (learn_res, res_a, res_b):
        r.pop("_corrected", None)
        r.pop("_covered", None)
    report = {"manuscript": ms_dir.name, "kind": "rules-experiment", "learn_pages": learn, "test_pages": test,
              "approved_lines": len(t_ref), "learn_lines": len(l_ref),
              "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "claude_model": review.MODEL, "claude_effort": effort, "max_usd": max_usd,
              "package": {"engine_letter_swaps": len(mistakes["letters"]), "engine_word_pairs": len(mistakes["words"]),
                          "abbreviations": len(gloss["abbreviations"]), "glossary_words": len(gloss["words"]),
                          "own_mistakes": len(own), "chars": len(text)},
              "learn": learn_res,
              "doubts": {v: sum(1 for d in doubts if d["verdict"] == v) for v in ("right", "harmful", "neutral", "not_applied")},
              "readings": {"general": {"model": model.name, "raw": score([(t_hyp[l], t_ref[l]) for l in t_ref]),
                                       "proofreaders": {"claude": res_a, "claude_rules": res_b}}}}
    report["ai_usd"] = round(spent["usd"], 4)
    report["seconds"] = round(time.monotonic() - t0, 1)
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report
