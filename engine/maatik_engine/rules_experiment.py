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

Since 20.12.2026 (evening) B also passes code gates (fix_gates.py: big change, numbers,
dictionary brake, kinds that failed on the learning pages, words the engine is sure of, the
engine's own score of the corrected line); what a gate stops is kept as a doubt. B can run at
several Claude efforts (the owner: low, medium, high), and run A and the learning pass can be
taken from an earlier run (reuse_from), so only B is paid for again.

Writes a run folder in the proofread-compare layout, so the "ניסוי הגהה" page shows it: the
reading "general", the proofreader "claude" (A) and "claude_rules_<effort>" (B), with B's doubts.
Also writes package.json, package.txt (what B added to the request) and gates.json. The report
holds numbers only.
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
from .calibrate import _write_alto, load_json, page_numbers, read_lines
from . import fix_gates as fg
import math
import shutil
import xml.etree.ElementTree as ET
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
6. Check word boundaries first: a missing space or a word split in two is the most common OCR error here. Fix that before changing any letter.
7. Doubt: when a word is too damaged to decide and a correction could change the meaning, set "doubt" to true on that correction instead of guessing. Never write brackets or notes inside "to"."""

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
    each with how many times, from (reading, approved) pairs of lines. Each row is [read, approved,
    times wrong, times the engine read that form] (the last since 22.12.2026, rules v2: a mistake
    of 3 in 40 is not one of 3 in 3)."""
    letters, words = Counter(), Counter()
    seen_words = Counter(w for hyp, _ in pairs for w in hyp.split())
    seen_letters = Counter(c for hyp, _ in pairs for c in hyp if not c.isspace())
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
    return {"letters": [[a, b, n, max(n, seen_letters[a])] for (a, b), n in letters.most_common(top_letters) if n >= 2],
            "words": [[a, b, n, max(n, seen_words[a])] for (a, b), n in words.most_common(top_words) if n >= 1]}


# Titles before a person's name in these manuscripts, as letters only (ר׳, מוהר״ר, הרב...): the
# word after one is taken as a name for the v2 glossary (abbreviations and names only).
_TITLES = {"ר", "רבי", "רבינו", "הרב", "מוהרר", "מהרר", "הרר", "כמהרר", "כמוהרר", "כהרר", "הרהג", "הגאון",
           "החכם", "החכם", "הרבני", "מרן", "רבנו"}


def glossary(refs: list[str], top_abbr: int = 60, top_words: int = 60, top_names: int = 40) -> dict:
    """Abbreviations, frequent words and names of the approved text, with how many times. A name
    is a word without quote marks right after a title (ר׳, מוהר״ר, הרב...). v1 sends the
    abbreviations and the frequent words; v2 the abbreviations and the names only."""
    toks = [t for r in refs for t in r.split()]
    abbr = Counter(t for t in toks if _ABBR.search(t) and len(review.letters(t)) >= 2)
    common = Counter(t for t in toks if not _ABBR.search(t) and len(t) >= 3)
    names: Counter = Counter()
    for r in refs:
        ws = r.split()
        for a, b in zip(ws, ws[1:]):
            if review.letters(a) in _TITLES and not _ABBR.search(b) and len(review.letters(b)) >= 2:
                names[b] += 1
    return {"abbreviations": [[t, n] for t, n in abbr.most_common(top_abbr)],
            "words": [[t, n] for t, n in common.most_common(top_words) if n >= 2],
            "names": [[t, n] for t, n in names.most_common(top_names)]}


def own_mistakes(judged: list[dict], top: int = 20) -> list[dict]:
    """The proofreader's corrections that moved a line away from the approved text."""
    bad = [j for j in judged if j.get("verdict") == "harmful"]
    return [{"from": j["from"], "to": j["to"], "approved": j.get("approved", "")} for j in bad[:top]]


def package_text(mistakes: dict, gloss: dict, own: list[dict]) -> str:
    parts = [OWNER_RULES]
    if mistakes["letters"] or mistakes["words"]:
        lines = ["", "The OCR engine's usual mistakes in this manuscript (OCR -> approved text, times seen on other pages):"]
        lines += [f"- letter {a} read where the manuscript has {b} ({n})" for a, b, n, *_ in mistakes["letters"]]
        lines += [f"- word \"{a}\" read where the manuscript has \"{b}\" ({n})" for a, b, n, *_ in mistakes["words"]]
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


GEMINI_TAGS = {"gemini-4-neon": "gemini", "gemini-helium": "helium"}
GEMINI_LABELS = {"gemini-4-neon": "Neon", "gemini-helium": "Helium"}


def _doubt_key(f: dict) -> tuple:
    return (f.get("line"), str(f.get("from") or "").strip(), str(f.get("to") or "").strip())


def word_confidences(alto_xml: str) -> dict[str, list[float]]:
    """The engine's confidence per word (String WC), per line id, in word order."""
    out = {}
    for tl in ET.fromstring(alto_xml).iter():
        if tl.tag.endswith("TextLine"):
            vals = []
            for s in tl:
                if s.tag.endswith("String"):
                    try:
                        vals.append(float(s.get("WC", "nan")))
                    except ValueError:
                        vals.append(float("nan"))
            out[tl.get("ID")] = vals
    return out


def engine_scorer(model: Path, altos: list[Path]):
    """(score, error): score(line id, text) is -log p(text | the line image) under the engine's
    model (CTC), computed from the model's output on each line once. None and the reason when the
    model or kraken does not allow it: the gate is then off."""
    try:
        import torch
        import torch.nn.functional as F
        from kraken.configs import RecognitionInferenceConfig
        from kraken.lib.bidi import get_display
        from kraken.lib.xml import XMLPage
        from kraken.models.loaders import load_models
        from PIL import Image

        nets = [m for m in load_models(str(model)) if "recognition" in getattr(m, "model_type", [])]
        if not nets:
            return None, "no recognition model in the file"
        net = nets[0]
        cfg = RecognitionInferenceConfig()
        cfg.return_logits = True
        cfg.bidi_reordering = "R"
        net.prepare_for_inference(cfg)
        emis = {}
        for a in altos:
            seg = XMLPage(str(a)).to_container()
            with Image.open(seg.imagename) as im:
                im.load()
                for i, rec in enumerate(net.predict(im=im, segmentation=seg)):
                    lid = getattr(rec, "id", None) or seg.lines[i].id
                    lg = rec.logits
                    if lg is None:
                        continue
                    emis[lid] = lg.squeeze().float().clamp_min(1e-30).log().T.contiguous()
    except Exception as e:  # noqa: BLE001
        return None, f"{type(e).__name__}: {e}"[:300]
    cache: dict = {}

    def score(lid: str, text: str) -> float:
        key = (lid, text)
        if key in cache:
            return cache[key]
        e = emis.get(lid)
        val = float("nan")
        if e is not None and text.strip():
            try:
                labels = net.codec.encode(get_display(text, base_dir="R")).long()
                if 0 < len(labels) <= e.shape[0]:
                    val = float(F.ctc_loss(e.unsqueeze(1), labels.unsqueeze(0), torch.tensor([e.shape[0]]),
                                           torch.tensor([len(labels)]), blank=0, reduction="sum", zero_infinity=True))
            except Exception:  # noqa: BLE001
                val = float("nan")
        cache[key] = val
        return val

    if not emis:
        return None, "the model gave no line outputs"
    return score, None


def _judge(fixes: list[dict], hyp: dict, ref: dict) -> tuple[list[dict], dict]:
    by_line: dict[str, list] = {}
    for f in fixes:
        by_line.setdefault(f["line_id"], []).append(f)
    judged, corrected = [], {}
    for lid in ref:
        corrected[lid], j = pc.apply_fixes(hyp[lid], ref[lid], by_line.get(lid, []))
        judged += [{**x, "approved": ref[lid]} for x in j]
    verdicts = {v: sum(1 for x in judged if x["verdict"] == v) for v in ("right", "harmful", "neutral", "not_applied")}
    pairs = [(corrected[l], ref[l]) for l in ref]
    return judged, {"after": score(pairs), "after_quotes_same": score(pairs, quotes_same=True),
                    "fixes": len(judged), "verdicts": verdicts}


def _verdict_alone(f: dict, hyp: dict, ref: dict) -> str:
    return pc.apply_fixes(hyp[f["line_id"]], ref[f["line_id"]], [f])[1][0]["verdict"]


def run(ms_dir: Path, model: Path, learn: list[int], test: list[int], out_dir: Path, *,
        efforts: tuple[str, ...] = ("low",), max_usd: float = 5.0, threads: int = 3, workers: int = 4,
        reuse_from: Path | None = None, gates_on: bool = True, proofreader: str = "claude",
        gemini_model: str = "gemini-4-neon", gemini_max_output: int = 12000) -> dict:
    """proofreader "gemini": run B is sent to Gemini (each effort is its thinking level), with the
    rules package, the learning pass and run A of an earlier Claude run (reuse_from is required),
    so both proofreaders get the same package (the owner, 20.12.2026)."""
    import anthropic

    if set(learn) & set(test):
        raise ValueError("a learning page is also a test page")
    if proofreader not in ("claude", "gemini"):
        raise ValueError("unknown proofreader")
    if proofreader == "gemini" and not reuse_from:
        raise ValueError("Gemini takes the package of an earlier Claude run: give reuse_from")
    t0 = time.monotonic()
    out_dir.mkdir(parents=True, exist_ok=True)
    client = anthropic.Anthropic(max_retries=4)
    learn_pages, test_pages = _pages(ms_dir, learn), _pages(ms_dir, test)

    def read(pages, name):
        (out_dir / "work" / f"in-{name}").mkdir(parents=True, exist_ok=True)
        altos = [_write_alto(tp, img, out_dir / "work" / f"in-{name}" / f"{n:04d}.xml") for n, tp, img in pages]
        rows = read_lines(model, altos, out_dir / "work" / f"read-{name}", threads)
        confs = {}
        for a in altos:
            outp = out_dir / "work" / f"read-{name}" / a.name
            if outp.exists():
                confs.update(word_confidences(outp.read_text(encoding="utf-8")))
        return {lid: h for _, lid, _, h in rows}, {lid: r for _, lid, r, _ in rows}, confs, altos

    print(f"[read] {sum(len(tp['lines']) for _, tp, _ in learn_pages)} learning lines, "
          f"{sum(len(tp['lines']) for _, tp, _ in test_pages)} test lines", flush=True)
    l_hyp, l_ref, l_conf, l_altos = read(learn_pages, "learn")
    t_hyp, t_ref, t_conf, t_altos = read(test_pages, "general")
    (out_dir / "work" / "in").mkdir(parents=True, exist_ok=True)
    for f in (out_dir / "work" / "in-general").glob("*.xml"):
        (out_dir / "work" / "in" / f.name).write_bytes(f.read_bytes())

    spent = {"usd": 0.0}
    ask_a = lambda img, band: review.ask_band(client, img, band, effort="low")
    reused = None
    if reuse_from:
        # the learning pass and run A of an earlier run with the same pages and reading
        old = json.loads((reuse_from / "report.json").read_text(encoding="utf-8"))
        if old.get("learn_pages") != learn or old.get("test_pages") != test:
            raise ValueError("the earlier run used other pages")
        same_reading = old["readings"]["general"]["raw"] == score([(t_hyp[l], t_ref[l]) for l in t_ref])
        for name in ("fixes-learn-claude.json", "fixes-general-claude.json"):
            shutil.copyfile(reuse_from / name, out_dir / name)
        learn_res, res_a = old["learn"], old["readings"]["general"]["proofreaders"]["claude"]
        reused = reuse_from.name
    else:
        learn_res = pc._proofread("claude", ask_a, "learn", learn_pages, l_hyp, l_ref, out_dir, workers, spent, max_usd)
        res_a = pc._proofread("claude", ask_a, "general", test_pages, t_hyp, t_ref, out_dir, workers, spent, max_usd)
        for r in (learn_res, res_a):
            r.pop("_corrected", None)
            r.pop("_covered", None)
        same_reading = True
    # each B below is written by _proofread under A's file name: A's file is kept aside
    a_file, a_keep = out_dir / "fixes-general-claude.json", out_dir / "fixes-general-claude.A.json"
    shutil.copyfile(a_file, a_keep)
    learn_judged = json.loads((out_dir / "fixes-learn-claude.json").read_text(encoding="utf-8"))
    res_a = {**res_a, "label": "Claude, ההנחיה הנוכחית" + (" (מהרצה קודמת)" if reused else "")}

    mistakes = engine_mistakes([(l_hyp[l], l_ref[l]) for l in l_ref])
    gloss = glossary(list(l_ref.values()))
    own = own_mistakes(learn_judged)
    text = package_text(mistakes, gloss, own)
    (out_dir / "package.json").write_text(json.dumps({"engine_mistakes": mistakes, "glossary": gloss, "own_mistakes": own},
                                                     ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "package.txt").write_text(text, encoding="utf-8")
    prompt_b = review.PROMPT + "\n\n" + text.replace("{", "{{").replace("}", "}}")

    # the gates, set from the learning pages and the approved text outside the test pages
    gates = fg.Gates()
    gate_info: dict = {"on": gates_on}
    if gates_on:
        known = []
        for n in page_numbers(ms_dir):
            if n in test:
                continue
            page = load_json(ms_dir / "pages" / f"{n:04d}.json")
            if page:
                known += [l["text"] for l in pj.training_page(page)["lines"]]
        gates.vocab = fg.vocabulary(known)
        gates.kinds_off = fg.kinds_off(learn_judged)
        applied = [j for j in learn_judged if j.get("verdict") in ("right", "harmful") and "before" in j]
        conf_pts = [(fg.min_word_conf(j["before"], j["from"], l_conf.get(j["line_id"], [])), j["verdict"])
                    for j in applied if not review.mechanical(j["from"], j["to"])]
        gates.sure_at = fg.threshold_from(conf_pts)
        gates.word_conf = t_conf
        scorer, err = engine_scorer(model, l_altos + t_altos)
        score_pts = []
        if scorer:
            score_pts = [(scorer(j["line_id"], j["after"]) - scorer(j["line_id"], j["before"]), j["verdict"])
                         for j in applied]
            gates.score_over = fg.threshold_from(score_pts)
            gates.score = scorer
        gate_info.update({"vocab_words": len(gates.vocab), "kinds_off": gates.kinds_off,
                          "engine_sure_at": gates.sure_at, "engine_score_over": gates.score_over,
                          "engine_score_error": err, "learn_points_conf": len(conf_pts),
                          "learn_points_score": sum(1 for s, _ in score_pts if not math.isnan(s))})
    (out_dir / "gates.json").write_text(json.dumps(gate_info, ensure_ascii=False, indent=1), encoding="utf-8")

    proofreaders = {"claude": res_a}
    if proofreader == "gemini":
        pc.set_gemini_model(gemini_model)
        pc.GEMINI["max_output_tokens"] = gemini_max_output
        pc.GEMINI["input_tokens_guess"] = 6000  # the request with the package is about 4,500
    # each Gemini model keeps its own name, so the experiment page shows them side by side
    tag = GEMINI_TAGS.get(gemini_model, gemini_model) if proofreader == "gemini" else proofreader
    for effort in efforts:
        name = f"{tag}_rules_{effort}"
        every: list[dict] = []
        if proofreader == "gemini":
            pc.GEMINI["thinking_level"] = effort

        def ask_b(img, band):
            got: list = []
            if proofreader == "gemini":
                fixes, use, err = pc.ask_gemini(img, band, prompt=prompt_b, schema=SCHEMA_DOUBT, raw_out=got)
            else:
                fixes, use, err = review.ask_band(client, img, band, effort=effort, prompt=prompt_b,
                                                  schema=SCHEMA_DOUBT, raw_out=got)
            doubtful = {_doubt_key(f) for _, fs in got for f in fs if isinstance(f, dict) and f.get("doubt")}
            for f in fixes:
                line_no = next(i + 1 for i, l in enumerate(band) if l["id"] == f["line_id"])
                f["doubt"] = (line_no, f["from"], f["to"]) in doubtful
            every.extend(fixes)
            return fixes, use, err

        res = pc._proofread(proofreader, ask_b, "general", test_pages, t_hyp, t_ref, out_dir, workers, spent, max_usd)
        # _proofread judged every correction; what counts for B is judged again below
        res = {k: res[k] for k in ("answered_lines", "all_bands", "bands", "errors", "error_count",
                                    "stopped_at_cap", "input_tokens", "output_tokens", "usd") if k in res}
        # what the AI gave, before any gate but its own doubt, and after all gates
        ai_only = [f for f in every if not f.get("doubt")]
        _, no_gates = _judge(ai_only, t_hyp, t_ref)
        keep, held = (gates.split(every, t_hyp) if gates_on else
                      ([f for f in every if not f.get("doubt")], [{**f, "gate": "ai_doubt"} for f in every if f.get("doubt")]))
        judged, after = _judge(keep, t_hyp, t_ref)
        # what the person gets if they untick none of the doubts shown ticked
        _, with_preticked = _judge(keep + [f for f in held if f.get("preticked")], t_hyp, t_ref)
        (out_dir / f"fixes-general-{name}.json").write_text(json.dumps(judged, ensure_ascii=False, indent=1), encoding="utf-8")
        doubts = [{**f, "verdict": _verdict_alone(f, t_hyp, t_ref)} for f in held]
        (out_dir / f"doubts-general-{name}.json").write_text(json.dumps(doubts, ensure_ascii=False, indent=1), encoding="utf-8")
        by_gate: dict = {}
        for d in doubts:
            g = by_gate.setdefault(d["gate"], {"right": 0, "harmful": 0, "neutral": 0, "not_applied": 0})
            g[d["verdict"]] += 1
        by_kind: dict = {}
        for x in judged:
            k = by_kind.setdefault(x["kind"], {"right": 0, "harmful": 0, "neutral": 0, "not_applied": 0})
            k[x["verdict"]] += 1
        proofreaders[name] = {**res, **after, "by_kind": by_kind,
                              "label": f"{GEMINI_LABELS.get(gemini_model, gemini_model) if proofreader == 'gemini' else 'Claude'} עם כללים, חשיבה {effort}",
                              "without_gates": no_gates, "with_preticked": with_preticked, "doubts": by_gate, "effort": effort}
    a_keep.replace(a_file)
    for stray in (out_dir / "fixes-general-gemini.json",):
        stray.unlink(missing_ok=True)  # _proofread's own judging of B (all corrections), not used

    report = {"manuscript": ms_dir.name, "kind": "rules-experiment", "learn_pages": learn, "test_pages": test,
              "approved_lines": len(t_ref), "learn_lines": len(l_ref), "reused_from": reused,
              "same_reading_as_reused": same_reading,
              "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "claude_model": review.MODEL, "claude_effort": ",".join(efforts), "max_usd": max_usd,
              "proofreader": proofreader,
              "gemini": ({"model": gemini_model, "thinking_level": ",".join(efforts),
                          "max_output_tokens": gemini_max_output} if proofreader == "gemini" else None),
              "package": {"engine_letter_swaps": len(mistakes["letters"]), "engine_word_pairs": len(mistakes["words"]),
                          "abbreviations": len(gloss["abbreviations"]), "glossary_words": len(gloss["words"]),
                          "own_mistakes": len(own), "chars": len(text)},
              "gates": gate_info, "learn": learn_res,
              "readings": {"general": {"model": model.name, "raw": score([(t_hyp[l], t_ref[l]) for l in t_ref]),
                                       "proofreaders": proofreaders}}}
    report["ai_usd"] = round(spent["usd"], 4)
    report["seconds"] = round(time.monotonic() - t0, 1)
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report


def neon_probe(reuse_from: Path, out_dir: Path, *, levels: tuple[str, ...] = ("medium", "high"),
               max_output: int = 32000, max_usd: float = 1.0, model: str = "gemini-4-neon",
               input_guess: int = 6000) -> dict:
    """One band of the test pages, sent to Gemini once per thinking level with the rules package of
    an earlier run (its package.txt, its reading of the test pages): does it answer when its output
    cap is raised, and what does the thinking cost? (the owner, 20.12.2026: "תריץ"). Each request's
    worst case is reserved before it is sent; nothing is sent past max_usd."""
    from .calibrate import _texts_by_line_id

    out_dir.mkdir(parents=True, exist_ok=True)
    text = (reuse_from / "package.txt").read_text(encoding="utf-8")
    prompt_b = review.PROMPT + "\n\n" + text.replace("{", "{{").replace("}", "}}")
    first = sorted((reuse_from / "work" / "in-general").glob("*.xml"))[0]
    page = pj.from_alto(first.read_text(encoding="utf-8"))
    hyp = _texts_by_line_id((reuse_from / "work" / "read-general" / first.name).read_text(encoding="utf-8"))
    ref = {l["id"]: l["text"] for l in page["lines"]}
    lines = [dict(l, text=hyp.get(l["id"], "")) for l in page["lines"]]
    band = review.bands(lines)[0]
    img = Path(page["image"]["file"])
    pc.set_gemini_model(model)
    pc.GEMINI["max_output_tokens"] = max_output
    pc.GEMINI["input_tokens_guess"] = input_guess
    worst = pc.worst_cost("gemini")
    spent, results = 0.0, {}
    for level in levels:
        if spent + worst > max_usd:
            results[level] = {"skipped": "the cap would be passed"}
            continue
        pc.GEMINI["thinking_level"] = level
        got: list = []
        t0 = time.monotonic()
        fixes, use, err = pc.ask_gemini(img, band, prompt=prompt_b, schema=SCHEMA_DOUBT, raw_out=got)
        spent += use.get("usd") or (worst if err else 0.0)
        doubtful = {_doubt_key(f) for _, fs in got for f in fs if isinstance(f, dict) and f.get("doubt")}
        for f in fixes:
            line_no = next(i + 1 for i, l in enumerate(band) if l["id"] == f["line_id"])
            f["doubt"] = (line_no, f["from"], f["to"]) in doubtful
        taken = [f for f in fixes if not f["doubt"]]
        judged, after = _judge(taken, {l["id"]: l["text"] for l in band}, {l["id"]: ref[l["id"]] for l in band})
        (out_dir / f"probe-{level}.json").write_text(json.dumps({"fixes": fixes, "judged": judged}, ensure_ascii=False,
                                                                indent=1), encoding="utf-8")
        results[level] = {"answered": err is None, "error": (err or "")[:200], "seconds": round(time.monotonic() - t0, 1),
                          "input_tokens": use.get("input_tokens"), "output_and_thought_tokens": use.get("output_tokens"),
                          "thought_tokens": use.get("thought_tokens"), "usd": use.get("usd"),
                          "fixes": len(fixes), "doubts": sum(1 for f in fixes if f["doubt"]), "verdicts": after["verdicts"]}
        print(f"[probe {level}] {json.dumps(results[level])}", flush=True)
    if pc.RAW:
        (out_dir / "raw-probe-gemini.json").write_text(json.dumps(pc.RAW, ensure_ascii=False, indent=1), encoding="utf-8")
        pc.RAW.clear()
    report = {"kind": "neon-probe", "reused_from": reuse_from.name, "model": model, "max_output_tokens": max_output,
              "band_lines": len(band), "worst_per_request": round(worst, 4), "usd": round(spent, 4), "levels": results}
    (out_dir / "report-probe.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report
