"""The text of a signature (the owner, 14.12.2026): in a book of signature forms each signature
is a box, and under it the editor of the book printed its full reading. The engine finds the
signature and frames it (region "signature", no text); this asks Claude, with the page's scan,
to copy into each empty signature line the reading printed for it on the scan, letter for letter
as printed. Nothing is approved: the owner looks and approves (CLAUDE.md rule 3, and the text
is the printed reading, not a rewrite). Each line keeps a note of where its text came from."""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path

from .assistant import IMAGE_LONG_SIDE, cost

MODEL = "claude-opus-5-5"
EFFORT = "high"
MAX_TOKENS = 8000

PROMPT = """This is one page of a printed book of signatures of the rabbis and judges of a Moroccan Jewish community. Each signature is a box: a heading with the name, the facsimile of the handwritten signature, and under it a printed line with the editor's full reading of that signature (often ending with ס"ט or סיל"ט).

The page's lines, top to bottom, as our OCR stored them (number, kind, text; "signature" is the facsimile, with no text yet):
{lines}

For each of these signature lines: {sigs}
copy the printed reading of that same signature, exactly as it is printed on the scan, letter for letter, with its abbreviations, geresh and gershayim. Do not take the OCR's text, which has letter errors; read the scan. Do not expand abbreviations or change spelling. If you cannot read it surely, give your best reading and set sure to false."""

SCHEMA = {
    "type": "object",
    "properties": {"signatures": {"type": "array", "items": {
        "type": "object",
        "properties": {"line": {"type": "integer"}, "text": {"type": "string"}, "sure": {"type": "boolean"}},
        "required": ["line", "text", "sure"], "additionalProperties": False}}},
    "required": ["signatures"], "additionalProperties": False,
}


def empty_signatures(page: dict) -> list[int]:
    """Numbers (1-based, reading order) of signature lines with no text, not approved."""
    return [k + 1 for k, l in enumerate(page["lines"])
            if l.get("region") == "signature" and not (l.get("text") or "").strip() and l.get("status") != "approved"]


def page_jpeg(img_path: Path) -> bytes:
    from PIL import Image

    im = Image.open(img_path).convert("RGB")
    s = IMAGE_LONG_SIDE / max(im.size)
    if s < 1:
        im = im.resize((round(im.width * s), round(im.height * s)))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def ask(client, page: dict, img_path: Path) -> tuple[list[dict], dict, str | None]:
    """(readings [{line, text, sure}], token use, error) for the page's empty signatures."""
    import anthropic

    sigs = empty_signatures(page)
    if not sigs:
        return [], {}, None
    lines = "\n".join(f"{k + 1}. {l.get('region', 'main')}: {l.get('text') or ''}" for k, l in enumerate(page["lines"]))
    try:
        r = client.beta.messages.create(
            model=MODEL, max_tokens=MAX_TOKENS,
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": base64.standard_b64encode(page_jpeg(img_path)).decode()}},
                {"type": "text", "text": PROMPT.format(lines=lines, sigs=", ".join(map(str, sigs)))}]}])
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
        return [], use, "Claude לא ענה על העמוד הזה."
    try:
        reply = json.loads(next((b.text for b in r.content if b.type == "text"), "") or "")
    except ValueError:
        return [], use, "התשובה של Claude נקטעה."
    out = []
    for s in reply.get("signatures") or []:
        if isinstance(s, dict) and s.get("line") in sigs and str(s.get("text") or "").strip():
            out.append({"line": s["line"], "id": page["lines"][s["line"] - 1]["id"],
                        "text": " ".join(str(s["text"]).split())[:300], "sure": bool(s.get("sure"))})
    return out, use, None


def apply(page: dict, readings: list[dict], at: str, by: str | None) -> int:
    """Put each reading into its signature line if that line is still empty and not approved."""
    n = 0
    by_id = {l["id"]: l for l in page["lines"]}
    for s in readings:
        l = by_id.get(s["id"])
        if l is None or l.get("region") != "signature" or (l.get("text") or "").strip() or l.get("status") == "approved":
            continue
        l["text"] = s["text"]
        l.setdefault("ai_fixes", []).append({"from": "", "to": s["text"], "kind": "signature" if s["sure"] else "signature_unsure",
                                             "at": at, "by": by or "ai"})
        n += 1
    return n
