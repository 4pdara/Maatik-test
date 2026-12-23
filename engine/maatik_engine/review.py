"""AI review of a page: a second check after our model (the owner's request, 13.12.2026).

Claude gets the page in bands of a few lines (the scan cut around them, large enough to read)
and the text of those lines, and lists what does not match the scan: words read joined, a word
split in two, missing quote marks of an abbreviation, a letter read as a similar one, a letter
missing or extra. For each: the line, the words as typed, the correction, the kind, and why.

What is done with them (rule 3 of CLAUDE.md, as the owner decided on 15.12.2026; before that,
13.12.2026, the corrections that only move a space or quote marks went in by themselves):
- Nothing goes into the page by itself. Every correction is offered in the review table, with
  the words before, the words after and the scan of that line, and the owner ticks the ones to
  take. A correction that keeps every letter and only moves a space or adds quote marks (joined
  words, a split word, ‭זצל → זצ"ל‬) is marked as clear (`mechanical`, checked here letter by
  letter, not taken on Claude's word), so the table ticks it in advance; it still waits for the
  owner's approval. In the trial Claude fixed 23 of 58 misread words and broke 6 right ones
  (experiments/ai_options, 09.12.2026).
- The offered corrections are also marked in the editor, on the words of the line as the model
  read them (beside the dictionary's doubt marks), to take or turn down there.
- Approved lines are never changed by the review; corrections there are offered only.
- A correction taken does not approve the line: the line is approved by a person, as always,
  so nothing Claude wrote reaches training unless a person approved that line.
- What the engine read (engine_text) is never changed. Every correction is kept with the words
  it replaced, shown in the review table, and can be taken back.
- No abbreviation is expanded, no spelling, grammar or wording changed (checked: a correction
  that adds brackets, or turns an abbreviation with quote marks into longer words without them,
  is dropped). A correction may add letters otherwise: the engine may have missed a word.
"""

from __future__ import annotations

import io
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

MODEL = "claude-opus-5-5"
EFFORT = "high"
MAX_TOKENS = 16000
BAND = 6               # lines per request: large enough to read (measured on bands of 6)
BAND_WIDTH = 1900      # the band's scan is made this wide at most

KINDS = {
    "split": "הפרדת מילים מחוברות",
    "join": "איחוד מילה מפוצלת",
    "quotes": "גרשיים או גרש",
    "final": "אות סופית",
    "letter": "חילוף אות דומה",
    "missing": "אות חסרה",
    "extra": "אות מיותרת",
    "word": "מילה שנקראה לא נכון",
}

PROMPT = """This image shows {n} consecutive lines of a handwritten Hebrew manuscript (rabbinic, 18th to 20th century), top to bottom.
An OCR engine read them as follows (line 1 is the top line in the image; each line is read right to left):
{lines}
Check each line against the image and list the places where the OCR text does not match what is written:
- words read joined that are two words in the image (a missing space), or one word read as two;
- quote marks of an abbreviation (״ or ׳) that are in the image but missing in the text;
- a letter read as a similar letter (ב/כ, ד/ר, ה/ח, ו/ז/ן, ם/ס, ע/צ, נ/כ and so on), a final letter read as a regular one, a letter missing or extra.
Rules:
- Copy the manuscript as written. Do not modernize spelling, do not fix grammar, do not expand abbreviations, do not add words that are not in the image.
- "from" must be copied exactly from the OCR text of that line (whole words). "to" is what the image shows in the same place.
- Report only what you can see in the image. If the OCR text is right, do not list it.
- "why": a few words in Hebrew."""

SCHEMA = {
    "type": "object",
    "properties": {"fixes": {"type": "array", "items": {
        "type": "object",
        "properties": {"line": {"type": "integer"}, "from": {"type": "string"}, "to": {"type": "string"},
                       "kind": {"type": "string", "enum": list(KINDS)}, "why": {"type": "string"}},
        "required": ["line", "from", "to", "kind", "why"], "additionalProperties": False}}},
    "required": ["fixes"],
    "additionalProperties": False,
}

_QUOTES = str.maketrans({"״": '"', "“": '"', "”": '"', "׳": "'", "‘": "'", "’": "'"})


# A word the writer crossed out, as the v2 rules have the AI write it in "to" (22.12.2026): the
# text keeps the word, and the strike is kept beside the text as an erased mark (textmarks.py).
STRIKE = re.compile(r"~~([^~]+?)~~")
# Geresh and gershayim are one sign for the owner's count (22.12.2026: everything is an error
# except ׳ against ״).
_ONE_QUOTE = str.maketrans({c: "״" for c in "׳״'\"“”‘’"})


def plain(to: str) -> str:
    """The text a correction puts in the line: its words without the strike signs."""
    return STRIKE.sub(r"\1", to or "")


def struck(to: str) -> list[str]:
    """The words a correction says the writer crossed out."""
    return [m.group(1).strip() for m in STRIKE.finditer(to or "")]


def strike_ok(to: str) -> bool:
    """Strike signs only around whole words, and no stray ~ left."""
    if "~" not in (to or ""):
        return True
    if "~" in STRIKE.sub("", to):
        return False
    for m in STRIKE.finditer(to):
        a, b = m.start(), m.end()
        inner = m.group(1)
        if inner != inner.strip() or (a > 0 and not to[a - 1].isspace()) or (b < len(to) and not to[b].isspace()):
            return False
    return True


def same_but_quotes(a: str, b: str) -> bool:
    """The same text once ׳ and ״ count as one sign (a change the owner does not count)."""
    norm = lambda s: " ".join(unicodedata.normalize("NFC", s or "").translate(_ONE_QUOTE).split())
    return norm(a) == norm(b)


def occurrences(text: str, frm: str) -> int:
    """How many times `frm` stands in `text` as whole words (same rule as _find)."""
    n = 0
    for m in re.finditer(re.escape(frm), text or ""):
        a, b = m.start(), m.end()
        if (a == 0 or text[a - 1].isspace()) and (b == len(text) or text[b].isspace() or not text[b].isalpha()):
            n += 1
    return n


def letters(s: str) -> str:
    """The letters of a text: no spaces, no quote marks, no punctuation."""
    s = unicodedata.normalize("NFC", s or "").translate(_QUOTES)
    return "".join(c for c in s if c.isalpha())


def expands_abbreviation(frm: str, to: str) -> bool:
    """Does the correction open an abbreviation, or add an explanation, rather than say what is
    written? Brackets of any kind in the correction; or the words had quote marks (an
    abbreviation, ‭נר"ו‬) and the correction has none and more letters (‭נטריה רחמנא ופרקיה‬). A long
    correction is fine otherwise: the engine may have missed a word."""
    if any(c in to for c in "[](){}<>"):
        return True
    q = lambda s: any(c in s for c in "\"'״׳“”‘’")
    return q(frm) and not q(to) and len(letters(to)) > len(letters(frm))


def mechanical(frm: str, to: str) -> bool:
    """Does the correction keep every letter, in order, and change only spaces and quote marks?
    A strike is not: it is a reading of the scan, never ticked in advance."""
    return bool(frm.strip()) and frm != to and not struck(to) and letters(frm) == letters(to)


def _find(text: str, frm: str) -> int:
    """Where `frm` is in `text` as whole words (-1 when it is not)."""
    for m in re.finditer(re.escape(frm), text):
        a, b = m.start(), m.end()
        if (a == 0 or text[a - 1].isspace()) and (b == len(text) or text[b].isspace() or not text[b].isalpha()):
            return a
    return -1


def replace_once(text: str, frm: str, to: str) -> str | None:
    i = _find(text, frm)
    return None if i < 0 else text[:i] + to + text[i + len(frm):]


def apply_to_line(line: dict, frm: str, to: str) -> bool:
    """Put a correction into a line: its words in the text (without strike signs), and each word
    it says was crossed out as an erased mark beside the text. False when `frm` is not there."""
    from . import textmarks

    text = line.get("text") or ""
    i = _find(text, frm)
    if i < 0:
        return False
    new = plain(to)
    line["text"] = text[:i] + new + text[i + len(frm):]
    marks = textmarks.clean(text, line.get("marks")) or []
    # the marks after the change keep their place by their own text (textmarks.clean)
    taken = []
    for w in struck(to):
        j = _find(new, w)
        while j >= 0 and any(a <= j < b for a, b in taken):
            k = _find(new[j + 1:], w)
            j = -1 if k < 0 else j + 1 + k
        if j >= 0:
            taken.append((j, j + len(w)))
            marks.append({"kind": "erased", "start": i + j, "end": i + j + len(w), "t": w, "box": None})
    cleaned = textmarks.clean(line["text"], marks)
    if cleaned:
        line["marks"] = cleaned
    else:
        line.pop("marks", None)
    return True


def undo_on_line(line: dict, frm: str, to: str) -> bool:
    """Take a correction back: its words back to `frm`, and the strikes it added off."""
    from . import textmarks

    text = line.get("text") or ""
    new = plain(to)
    i = _find(text, new)
    if i < 0:
        return False
    gone = {w for w in struck(to)}
    marks = [m for m in (line.get("marks") or [])
             if not (m.get("kind") == "erased" and m.get("t") in gone and i <= m.get("start", -1) < i + len(new))]
    line["text"] = text[:i] + frm + text[i + len(new):]
    cleaned = textmarks.clean(line["text"], marks)
    if cleaned:
        line["marks"] = cleaned
    else:
        line.pop("marks", None)
    return True


def bands(lines: list[dict], size: int = BAND) -> list[list[dict]]:
    """The page's text lines in reading order, a few at a time (lines with no place on the scan
    or with no text are left out)."""
    body = [l for l in sorted(lines, key=lambda l: l["order"])
            if l.get("region") not in ("decoration",) and (l.get("boundary") or l.get("baseline")) and (l.get("text") or "").strip()]
    return [body[i:i + size] for i in range(0, len(body), size)]


def band_jpeg(img_path: Path, band: list[dict], pad: int = 16) -> bytes:
    from PIL import Image

    pts = [p for l in band for p in (l.get("boundary") or l["baseline"])]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    with Image.open(img_path) as im:
        im = im.convert("RGB")
        c = im.crop((max(0, min(xs) - pad), max(0, min(ys) - pad), min(im.width, max(xs) + pad), min(im.height, max(ys) + pad)))
        if c.width > BAND_WIDTH:
            c = c.resize((BAND_WIDTH, max(1, round(c.height * BAND_WIDTH / c.width))))
        b = io.BytesIO()
        c.save(b, "JPEG", quality=90)
        return b.getvalue()


def clean_fixes(raw: list, band: list[dict]) -> list[dict]:
    """Keep the corrections that fit: a line of the band, `from` really in that line's text,
    something changed, strike signs only around whole words, not only ׳ against ״. The same
    words more than once in the line are marked `ambiguous` (fix_gates holds them as doubts)."""
    out = []
    for f in raw or []:
        if not isinstance(f, dict) or not isinstance(f.get("line"), int) or not 1 <= f["line"] <= len(band):
            continue
        l = band[f["line"] - 1]
        frm, to = str(f.get("from") or "").strip(), str(f.get("to") or "").strip()
        text = l.get("text") or ""
        if not frm or not to or frm == to or _find(text, frm) < 0:
            continue
        # ~~word~~: a word the writer crossed out (v2); only around whole words
        if not strike_ok(to) or not plain(to).strip():
            continue
        if expands_abbreviation(frm, plain(to)):
            continue
        # only ׳ against ״: not an error for the owner (22.12.2026)
        if not struck(to) and same_but_quotes(frm, to):
            continue
        kind = f.get("kind") if f.get("kind") in KINDS else "word"
        fix = {"line_id": l["id"], "from": frm, "to": to, "kind": kind, "why": str(f.get("why") or "")[:200],
               "mechanical": mechanical(frm, to)}
        # the same words more than once in the line: which one is meant is not known, so it is
        # never put in by itself (a code gate makes it a doubt), and never the first one blindly
        if occurrences(text, frm) > 1:
            fix["ambiguous"] = True
        out.append(fix)
    return out


def ask_band(client, img_path: Path, band: list[dict], *, effort: str | None = None,
             prompt: str | None = None, schema: dict | None = None,
             raw_out: list | None = None) -> tuple[list[dict], dict, str | None]:
    """(corrections, token use, error) for one band. The experiments of the test site may ask
    with another effort, prompt or schema; the site's own check uses the defaults.
    With raw_out, Claude's corrections as it wrote them are added to it (before cleaning)."""
    import base64

    import anthropic

    from .assistant import cost

    text = "\n".join(f"{k + 1}: {l.get('text') or ''}" for k, l in enumerate(band))
    try:
        r = client.beta.messages.create(
            model=MODEL, max_tokens=MAX_TOKENS,
            output_config={"effort": effort or EFFORT, "format": {"type": "json_schema", "schema": schema or SCHEMA}},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": base64.standard_b64encode(band_jpeg(img_path, band)).decode()}},
                {"type": "text", "text": (prompt or PROMPT).format(n=len(band), lines=text)}]}])
    except anthropic.AuthenticationError:
        return [], {}, "המפתח של Claude לא תקין."
    except anthropic.RateLimitError:
        return [], {}, "Claude עמוס כרגע."
    except anthropic.APIStatusError as e:
        return [], {}, f"Claude החזיר שגיאה ({e.status_code})."
    except anthropic.APIConnectionError:
        return [], {}, "אין חיבור ל-Claude."
    use = {"input_tokens": r.usage.input_tokens, "output_tokens": r.usage.output_tokens,
           "usd": cost(r.usage.input_tokens, r.usage.output_tokens)}
    if r.stop_reason == "refusal":
        return [], use, "Claude לא ענה על הקטע הזה."
    try:
        reply = json.loads(next((b.text for b in r.content if b.type == "text"), "") or "")
    except ValueError:
        return [], use, "התשובה של Claude נקטעה."
    if raw_out is not None:
        raw_out.append((band, reply.get("fixes") or []))
    return clean_fixes(reply.get("fixes"), band), use, None


def run(page: dict, img_path: Path, by: str | None = None, workers: int = 6) -> tuple[dict, dict]:
    """Review the whole page: (review, page) — the review record, and the page unchanged (every
    correction waits for the owner, see `decide`). Raises RuntimeError when every band failed."""
    from concurrent.futures import ThreadPoolExecutor

    import anthropic

    client = anthropic.Anthropic(max_retries=4)  # reads ANTHROPIC_API_KEY
    parts = bands(page.get("lines", []))
    with ThreadPoolExecutor(workers) as ex:
        answers = list(ex.map(lambda b: ask_band(client, img_path, b), parts))
    errors = [e for _, _, e in answers if e]
    if parts and len(errors) == len(parts):
        raise RuntimeError(errors[0])
    use = {"input_tokens": sum(u.get("input_tokens", 0) for _, u, _ in answers),
           "output_tokens": sum(u.get("output_tokens", 0) for _, u, _ in answers),
           "usd": round(sum(u.get("usd", 0.0) for _, u, _ in answers), 4)}
    order = {l["id"]: k + 1 for k, l in enumerate(sorted(page.get("lines", []), key=lambda l: l["order"]))}
    by_id = {l["id"]: l for l in page.get("lines", [])}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    items = []
    for fixes, _, _ in answers:
        for f in fixes:
            l = by_id[f["line_id"]]
            items.append({**f, "id": f"r{len(items) + 1}", "line_no": order.get(l["id"]), "kind_label": KINDS[f["kind"]],
                          "status": "suggested", "approved_line": l.get("status") == "approved"})
    items.sort(key=lambda i: (i["line_no"] or 0))
    review = {"at": now, "by": by, "model": MODEL, "bands": len(parts), "errors": errors, "usd": use["usd"],
              "input_tokens": use["input_tokens"], "output_tokens": use["output_tokens"], "items": items,
              "lines": [{"line_no": order[l["id"]], "id": l["id"], "text": l.get("text") or "", "engine_text": l.get("engine_text") or "",
                         "status": l.get("status")} for p in parts for l in p]}
    return review, page


def auto_apply(review: dict, page: dict) -> int:
    """Put every correction the AI offers into its line at once (the owner, 23.12.2026: "להכניס
    מיד עם ביטול"): not its doubts (a gate held them, or the AI was unsure) and not on an approved
    line; each one stays undoable (decide reject). Its status is "auto": not yet a person's
    decision. It counts as right for the learning lists only once the line is approved with it
    (learning._verdict), and as wrong when it is undone. Changes the page in place; returns how
    many went in."""
    by_id = {l["id"]: l for l in page.get("lines", [])}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    n = 0
    for it in review.get("items", []):
        if it.get("status") != "suggested" or it.get("doubt"):
            continue
        l = by_id.get(it["line_id"])
        if not l or l.get("status") == "approved" or not apply_to_line(l, it["from"], it["to"]):
            continue
        l.setdefault("ai_fixes", []).append({"from": it["from"], "to": it["to"], "kind": it["kind"], "at": now, "by": "ai",
                                             "why": it.get("why") or "", "auto": True,
                                             **({"gate": it["gate"]} if it.get("gate") else {})})
        it["status"], it["decided_by"], it["decided_at"] = "auto", "ai", now
        n += 1
    return n


def decide(review: dict, page: dict, accept: list[str], reject: list[str], by: str | None = None) -> dict:
    """The owner's choices on a review: take offered corrections (`accept`), or take back
    applied ones and turn down offered ones (`reject`). Changes the page in place; returns
    {"accepted": n, "undone": n, "rejected": n, "missing": [ids whose words are no longer there]}."""
    by_id = {l["id"]: l for l in page.get("lines", [])}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out = {"accepted": 0, "undone": 0, "rejected": 0, "missing": []}
    for it in review.get("items", []):
        l = by_id.get(it["line_id"])
        if it["id"] in accept and it["status"] in ("suggested", "rejected"):
            if not l or not apply_to_line(l, it["from"], it["to"]):
                out["missing"].append(it["id"])
                continue
            # with its reason, for the editor's hover on the changed words (22.12.2026)
            l.setdefault("ai_fixes", []).append({"from": it["from"], "to": it["to"], "kind": it["kind"], "at": now, "by": by or "owner",
                                                 "why": it.get("why") or "",
                                                 # who made it (a code check's own offer, or the AI's): the editor's highlight
                                                 **({"gate": it["gate"]} if it.get("gate") else {})})
            it["status"], it["decided_by"], it["decided_at"] = "accepted", by, now
            out["accepted"] += 1
        elif it["id"] in reject:
            if it["status"] in ("applied", "accepted", "auto"):
                if not l or not undo_on_line(l, it["from"], it["to"]):
                    out["missing"].append(it["id"])
                    continue
                l["ai_fixes"] = [x for x in l.get("ai_fixes", []) if not (x["from"] == it["from"] and x["to"] == it["to"])] or None
                if l["ai_fixes"] is None:
                    l.pop("ai_fixes")
                out["undone"] += 1
            elif it["status"] == "suggested":
                out["rejected"] += 1
            it["status"], it["decided_by"], it["decided_at"] = "rejected", by, now
    return out
