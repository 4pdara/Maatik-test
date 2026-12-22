"""Which AI proofreads our reading better: Gemini or Claude (the owner's experiment, 18-19.12.2026).

For one manuscript, the approved lines of its test pages are read again with each model
(the base model and the general model), in their own approved outlines. Each reading is then
proofread by each AI with the same request the site's AI page check uses (review.PROMPT and
review.SCHEMA): the scan of a few lines and their text, and a list of corrections back.

Measured against the approved text of the same lines, for every reading and every AI:
- the error rate (letters and words) before and after taking every correction;
- each correction on its own: right (the line gets closer to the approved text), harmful
  (further from it) or neither;
- the cost of the AI calls.

An experiment only: the manuscript's pages, split and models are read and never written. The
report is saved under experiments/proofread-compare/ in the test site's volume.
"""

from __future__ import annotations

import base64
import threading
import json
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from . import pagejson as pj
from . import review
from .calibrate import _write_alto, load_json, read_lines
from .metrics import edit_distance, normalize, score

_LOCK = threading.Lock()
NO_CREDIT = {"hit": False}  # set on the first HTTP 402: no more requests are sent
RAW: list[dict] = []  # Gemini's whole replies, kept for diagnosis (written next to the report)


def _shape(o, depth=0):
    """The structure of a reply without its text: keys, types, string lengths."""
    if depth > 6:
        return "..."
    if isinstance(o, dict):
        return {k: _shape(v, depth + 1) for k, v in o.items()}
    if isinstance(o, list):
        return [_shape(v, depth + 1) for v in o[:12]]
    if isinstance(o, str):
        st = o.strip()
        return f"str[{len(o)}] json-like={st[:1] == '{' and st[-1:] == '}'}" if len(o) > 40 else o
    return o

GEMINI = {"url": "https://generativelanguage.googleapis.com/v1beta/interactions", "api_revision": "2026-05-20",
          "model": "gemini-3.8-flash", "thinking_level": os.environ.get("GEMINI_THINKING", "medium"), "resolution": "high",
          # ai.google.dev pricing, paid tier, read 19.12.2026 (rates until 31.12.2026; from
          # 1.1.2027 they double to 1.50 / 7.50). Output includes thinking tokens.
          "usd_per_mtok_in": 0.75, "usd_per_mtok_out": 3.75,
          # cap on what one request may write (thinking included), so its worst cost is known
          "max_output_tokens": 12000, "input_tokens_guess": 4000}


# Paid-tier prices per 1M tokens, ai.google.dev pricing read 19-20.12.2026 (flash: rates until 31.12.2026).
# per million tokens, thinking counted as output; gemini-helium from Google's announcement, 18.12.2026
GEMINI_PRICES = {"gemini-3.8-flash": (0.75, 3.75), "gemini-4-neon": (3.00, 15.00), "gemini-helium": (1.50, 7.50)}


def set_gemini_model(model: str) -> None:
    if model not in GEMINI_PRICES:
        raise ValueError(f"unknown Gemini model {model}")
    GEMINI["model"] = model
    GEMINI["usd_per_mtok_in"], GEMINI["usd_per_mtok_out"] = GEMINI_PRICES[model]


def worst_cost(proofreader: str) -> float:
    """What one request can cost at most. It is counted as spent before the request is sent
    and stays counted when the request times out or fails: the provider may bill a request
    whose answer never reached us (19.12.2026: Gemini used up the owner's credit that way)."""
    if proofreader == "gemini":
        return (GEMINI["input_tokens_guess"] * GEMINI["usd_per_mtok_in"]
                + GEMINI["max_output_tokens"] * GEMINI["usd_per_mtok_out"]) / 1e6
    return (4000 * 4.0 + review.MAX_TOKENS * 20.0) / 1e6  # Claude list prices (assistant.cost)


def _gemini_tokens(reply: dict) -> tuple[int, int]:
    """(input, output) tokens from the reply's usage. The Interactions API gives totals
    (total_input_tokens, total_output_tokens, total_thought_tokens) beside breakdowns of the
    same tokens (by modality, initial input), so the totals are taken when they are there."""
    u = reply.get("usage") if isinstance(reply, dict) else None
    if isinstance(u, dict) and "total_input_tokens" in u:
        return (int(u.get("total_input_tokens") or 0),
                int(u.get("total_output_tokens") or 0) + int(u.get("total_thought_tokens") or 0))
    tin = tout = 0

    def walk(o, in_usage=False):
        nonlocal tin, tout
        if isinstance(o, dict):
            for k, v in o.items():
                u = in_usage or "usage" in k.lower()
                kl = k.lower()
                if u and isinstance(v, int) and "token" in kl and "cached" not in kl:
                    if "input" in kl or "prompt" in kl:
                        tin += v
                    elif any(w in kl for w in ("output", "candidate", "thought", "reasoning")):
                        tout += v
                    # a grand total ("total_tokens") would count everything twice
                else:
                    walk(v, u)
        elif isinstance(o, list):
            for v in o:
                walk(v, in_usage)

    walk(reply)
    return tin, tout


def _gemini_texts(o, out: list) -> list:
    if isinstance(o, dict):
        for k, v in o.items():
            if k == "text" and isinstance(v, str):
                out.append(v)
            else:
                _gemini_texts(v, out)
    elif isinstance(o, list):
        for v in o:
            _gemini_texts(v, out)
    return out


def _gemini_send(prompt_text: str, img_path: Path, band: list[dict], schema: dict) -> tuple[list[str], dict, str | None]:
    """One request to Gemini with the band's scan: (the reply's texts, use, error)."""
    if NO_CREDIT["hit"]:
        return [], {}, "Gemini HTTP 402: skipped, no credit"
    body = {"model": GEMINI["model"],
            "input": [{"type": "text", "text": prompt_text},
                      {"type": "image", "data": base64.b64encode(review.band_jpeg(img_path, band)).decode(),
                       "mime_type": "image/jpeg", "resolution": GEMINI["resolution"]}],
            "generation_config": {"thinking_level": GEMINI["thinking_level"],
                                  "max_output_tokens": GEMINI["max_output_tokens"]},
            "response_format": {"type": "text", "mime_type": "application/json", "schema": schema}}
    req = urllib.request.Request(GEMINI["url"], data=json.dumps(body).encode(), method="POST", headers={
        "x-goog-api-key": os.environ["GEMINI_API_KEY"], "Content-Type": "application/json",
        "Api-Revision": GEMINI["api_revision"]})
    err = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=240) as r:
                reply = json.loads(r.read())
            with _LOCK:
                RAW.append(reply)
            print("[gemini reply shape]", json.dumps(_shape(reply), ensure_ascii=False)[:4000], flush=True)
            tin, tout = _gemini_tokens(reply)
            use = {"input_tokens": tin, "output_tokens": tout,
                   "usd": round(tin / 1e6 * GEMINI["usd_per_mtok_in"] + tout / 1e6 * GEMINI["usd_per_mtok_out"], 5)}
            u = reply.get("usage") if isinstance(reply, dict) else None
            if isinstance(u, dict) and "total_thought_tokens" in u:
                use["thought_tokens"] = int(u.get("total_thought_tokens") or 0)
            return _gemini_texts(reply, []), use, None
        except urllib.error.HTTPError as e:
            err = f"Gemini HTTP {e.code}: {e.read()[:300].decode(errors='replace')}"
            if e.code == 402:
                NO_CREDIT["hit"] = True
            if e.code not in (429, 500, 502, 503, 504):
                break  # 402 (no credit), 400, 403: retrying does not help
        except Exception as e:  # noqa: BLE001
            err = f"Gemini {type(e).__name__}"
            break  # a timeout is not retried: Google may still bill the request
        time.sleep(5 * (attempt + 1))
    return [], {}, err


def ask_gemini(img_path: Path, band: list[dict], prompt: str | None = None, schema: dict | None = None,
               raw_out: list | None = None) -> tuple[list[dict], dict, str | None]:
    """The same request as review.ask_band, sent to Gemini: (corrections, use, error)."""
    text = "\n".join(f"{k + 1}: {l.get('text') or ''}" for k, l in enumerate(band))
    texts, use, err = _gemini_send((prompt or review.PROMPT).format(n=len(band), lines=text), img_path, band,
                                   schema or review.SCHEMA)
    if err:
        return [], use, err
    for t in reversed(texts):
        try:
            raw = json.loads(t).get("fixes")
        except (ValueError, AttributeError):
            continue
        if raw_out is not None:
            raw_out.append((band, raw or []))
        return review.clean_fixes(raw, band), use, None
    return [], use, "Gemini returned no JSON"


def ask_gemini_json(img_path: Path, band: list[dict], prompt_text: str, schema: dict) -> tuple[dict | None, dict, str | None]:
    """Any JSON request about the band's scan (the blind transcription): (the answer, use, error)."""
    texts, use, err = _gemini_send(prompt_text, img_path, band, schema)
    if err:
        return None, use, err
    for t in reversed(texts):
        try:
            got = json.loads(t)
        except ValueError:
            continue
        if isinstance(got, dict):
            return got, use, None
    return None, use, "Gemini returned no JSON"


def _ask_claude_factory():
    import anthropic

    client = anthropic.Anthropic(max_retries=4)  # reads ANTHROPIC_API_KEY
    return lambda img, band: review.ask_band(client, img, band)


def _dist(a: str, b: str) -> int:
    return edit_distance(normalize(a), normalize(b))


def apply_fixes(hyp: str, ref: str, fixes: list[dict]) -> tuple[str, list[dict]]:
    """Take the corrections of one line in order. Each is judged on its own, against the text
    as it stands when it is taken: right, harmful or neither (same distance to the approved text)."""
    cur, judged = hyp, []
    for f in fixes:
        new = review.replace_once(cur, f["from"], review.plain(f["to"]))   # a strike keeps the word
        if new is None:
            judged.append({**f, "verdict": "not_applied"})
            continue
        before, after = _dist(cur, ref), _dist(new, ref)
        verdict = "right" if after < before else "harmful" if after > before else "neutral"
        judged.append({**f, "verdict": verdict, "before": cur, "after": new})
        cur = new
    return cur, judged


def _proofread(pname, fn, rname, pages, hyp, ref, out_dir, workers, spent, max_usd,
               band_offset: int = 0, max_bands: int | None = None) -> dict:
    fixes_by_line: dict[str, list] = {}
    use = {"input_tokens": 0, "output_tokens": 0, "usd": 0.0}
    errors, stopped = [], False
    jobs = []
    for n, tp, img in pages:
        lines = deepcopy(tp["lines"])
        for l in lines:
            l["text"] = hyp.get(l["id"], "")
        jobs += [(img, b) for b in review.bands(lines)]
    all_bands = len(jobs)
    jobs = jobs[band_offset:band_offset + max_bands] if max_bands else jobs[band_offset:]
    covered: set[str] = set()
    # in batches, so the spending cap can stop the run between them
    worst = worst_cost(pname)
    for i in range(0, len(jobs), workers):
        batch = jobs[i:i + workers]
        if pname == "gemini" and NO_CREDIT["hit"]:
            stopped = True
            print("[gemini] stopped: the Gemini account has no credit (HTTP 402)", flush=True)
            break
        with _LOCK:
            # reserve the worst case of the whole batch before sending it
            if spent["usd"] + worst * len(batch) > max_usd:
                stopped = True
                break
            spent["usd"] += worst * len(batch)
        with ThreadPoolExecutor(workers) as ex:
            answers = list(ex.map(lambda j: fn(*j), batch))
        for (img_, band), (fixes, u, e) in zip(batch, answers):
            if not e:
                covered.update(l["id"] for l in band)
            for f in fixes:
                fixes_by_line.setdefault(f["line_id"], []).append(f)
            for k in ("input_tokens", "output_tokens"):
                use[k] += u.get(k, 0)
            # a request with a known cost gives back the rest of its reservation;
            # one that failed with no answer stays counted at its worst case
            real = u.get("usd") if u.get("usd") else (0.0 if e and "HTTP 4" in e and "429" not in e else worst)
            use["usd"] = round(use["usd"] + real, 5)
            with _LOCK:
                spent["usd"] += real - worst
            if e:
                errors.append(e)
        print(f"[{rname}/{pname}] {min(i + workers, len(jobs))}/{len(jobs)} bands, ${use['usd']:.3f}, "
              f"answered lines so far {len(covered)}", flush=True)
    corrected, judged = {}, []
    for lid in ref:
        corrected[lid], j = apply_fixes(hyp[lid], ref[lid], fixes_by_line.get(lid, []))
        judged += [{**x, "approved": ref[lid]} for x in j]
    verdicts = {v: sum(1 for x in judged if x["verdict"] == v) for v in ("right", "harmful", "neutral", "not_applied")}
    by_kind: dict[str, dict] = {}
    for x in judged:
        k = by_kind.setdefault(x["kind"], {"right": 0, "harmful": 0, "neutral": 0, "not_applied": 0})
        k[x["verdict"]] += 1
    # what taking only the clear corrections (spaces and quote marks) would give
    only_clear = {lid: apply_fixes(hyp[lid], ref[lid], [f for f in fixes_by_line.get(lid, []) if f["mechanical"]])[0]
                  for lid in ref}
    if pname == "gemini" and RAW:
        with _LOCK:
            (out_dir / f"raw-{rname}-gemini.json").write_text(json.dumps(RAW, ensure_ascii=False, indent=1), encoding="utf-8")
            RAW.clear()
    (out_dir / f"fixes-{rname}-{pname}.json").write_text(json.dumps(judged, ensure_ascii=False, indent=1), encoding="utf-8")
    cov = [l for l in ref if l in covered]
    return {"_corrected": corrected, "_covered": sorted(covered),
            "after": score([(corrected[l], ref[l]) for l in ref]),
            "answered_lines": len(cov), "all_bands": all_bands, "band_offset": band_offset,
            "raw_answered": score([(hyp[l], ref[l]) for l in cov]) if cov else None,
            "after_answered": score([(corrected[l], ref[l]) for l in cov]) if cov else None,
            "after_clear_only": score([(only_clear[l], ref[l]) for l in ref]),
            "fixes": len(judged), "verdicts": verdicts, "by_kind": by_kind,
            "bands": len(jobs), "errors": errors[:20], "error_count": len(errors), "stopped_at_cap": stopped, **use}


def test_pages(ms_dir: Path) -> list[tuple[int, dict, Path]]:
    manuscript = load_json(ms_dir / "manuscript.json", {})
    test = (manuscript.get("split") or {}).get("test") or []
    if not test:
        raise ValueError("no test pages: the manuscript has no split yet")
    out = []
    for n in test:
        page = load_json(ms_dir / "pages" / f"{n:04d}.json")
        if not page:
            continue
        tp = pj.training_page(page)
        if tp["lines"]:
            out.append((n, tp, ms_dir / "pages" / page["image"]["file"]))
    if not out:
        raise ValueError("no approved lines on the test pages")
    return out


def run(ms_dir: Path, readers: dict[str, Path], proofreaders: list[str], out_dir: Path, *,
        threads: int = 4, workers: int = 8, max_usd: float = 5.0,
        band_offset: int = 0, max_bands: int | None = None) -> dict:
    t0 = time.monotonic()
    GEMINI["thinking_level"] = os.environ.get("GEMINI_THINKING", GEMINI["thinking_level"])
    GEMINI["max_output_tokens"] = int(os.environ.get("GEMINI_MAX_OUTPUT", GEMINI["max_output_tokens"]))
    set_gemini_model(os.environ.get("GEMINI_MODEL", GEMINI["model"]))
    out_dir.mkdir(parents=True, exist_ok=True)
    pages = test_pages(ms_dir)
    ask = {}
    if "claude" in proofreaders:
        ask["claude"] = _ask_claude_factory()
    if "gemini" in proofreaders:
        ask["gemini"] = ask_gemini
    spent = {"usd": 0.0}
    report = {"manuscript": ms_dir.name, "test_pages": [n for n, _, _ in pages],
              "approved_lines": sum(len(tp["lines"]) for _, tp, _ in pages),
              "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "prompt": "review.PROMPT (the site's AI page check)", "claude_model": review.MODEL,
              "claude_effort": review.EFFORT, "gemini": {k: v for k, v in GEMINI.items() if k != "url"},
              "max_usd": max_usd, "band_offset": band_offset, "max_bands": max_bands, "readings": {}}

    work = out_dir / "work"
    (work / "in").mkdir(parents=True, exist_ok=True)
    altos = [_write_alto(tp, img, work / "in" / f"{n:04d}.xml") for n, tp, img in pages]
    for rname, model in readers.items():
        print(f"[{rname}] reading {report['approved_lines']} approved lines", flush=True)
        rows = read_lines(model, altos, work / f"read-{rname}", threads)
        hyp = {lid: h for _, lid, _, h in rows}
        ref = {lid: r for _, lid, r, _ in rows}
        reading = {"model": str(model.name), "raw": score([(hyp[l], ref[l]) for l in ref]), "proofreaders": {}}
        # both AIs at once, each with its own pool of workers
        with ThreadPoolExecutor(len(ask)) as ex:
            done = dict(zip(ask, ex.map(lambda item: _proofread(item[0], item[1], rname, pages, hyp, ref, out_dir,
                                                                 workers, spent, max_usd, band_offset, max_bands), ask.items())))
        for d in done.values():
            d.pop("_corrected", None)
            d.pop("_covered", None)
        reading["proofreaders"] = done
        report["readings"][rname] = reading
    report["ai_usd"] = round(spent["usd"], 4)
    report["seconds"] = round(time.monotonic() - t0, 1)
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report
