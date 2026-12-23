"""The owner's assistant in the editor, step 1: diagnosis only (owner's decision, 09.12.2026).
Step 2 (13.12.2026, the owner asked for it): it also sees the whole transcription file (where
this page's text is, paragraphs left out at upload that are on the scans, pages whose placement
is off) and may suggest fixing the placement across the book (fix_file); the editor shows what
would change and the owner applies it. The same day the owner asked that the assistant can do
whatever he can do in the editor: every suggested action has a "do it" button in the editor,
which runs the editor's own tool (with its own confirm and Ctrl+Z, or an undo for fix_file).
Claude itself still writes nothing; the owner presses.

The owner asks a question about one page, in Hebrew. Claude gets the scan (made smaller), the
page's lines as the engine stores them (in reading order: status, marks, place on the scan,
text and what the engine read), and what the engine's own checks find (transcription placement,
a fold between two pages, columns, lines across them). It answers in simple Hebrew and may
suggest actions, only from the editor's own tools (ACTIONS). It writes nothing itself: the
suggested actions are shown with a button, and only the owner's press runs them.

Spending: every request is logged with its cost (usage.jsonl); requests stop at the monthly cap
(CAP_USD, the owner's choice). The key comes from the Modal secret maatik-test-anthropic (the GitHub
secret ANTHROPIC_API_KEY); it is never logged.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

MODEL = "claude-opus-5-5"
EFFORT = "high"
MAX_TOKENS = 16000
# Anthropic list prices per million tokens (the same as experiments/ai_options/app.py).
USD_PER_MTOK_IN, USD_PER_MTOK_OUT = 4.0, 20.0
CAP_USD = 50.0
MAX_QUESTION = 1000
IMAGE_LONG_SIDE = 1568

# The editor's tools the assistant may suggest: key -> the menu item the owner looks for.
ACTIONS = {
    "realign": "שבץ מחדש את התעתוק",
    "split_across": "פצל את השורות שחוצות את הטורים",
    "order_columns": "סדר לפי הטורים",
    "order_lines": "סדר את השורות (בלחיצות)",
    "merge_windows": "אחד לשורה אחת (שורה שנחתכה בגלל חלון בכתב)",
    "merge": "אחד עם השורה הבאה",
    "split": "פצל שורה",
    "edit_box": "ערוך את המסגרת של השורה",
    "reread_line": "קרא מחדש את השורה",
    "add_line": "הוסף שורה שחסרה",
    "delete_line": "מחק שורה",
    "read_sideways": "קרא כתב שכתוב לרוחב",
    "paste_page": "הדבק תעתוק לעמוד",
    "recognize_again": "זהה מחדש את העמוד",
    "check_by_hand": "לבדוק בעין ולתקן ידנית",
    "fix_file": "תקן את השיבוץ בכל הקובץ",
}
FILE_EXCERPT = 4000      # letters of the file shown around this page's place
LEFT_OUT_EXCERPT = 1500  # letters of a left-out paragraph that is on this page

SYSTEM = """You help the owner of a Hebrew manuscript transcription service (handwritten rabbinic manuscripts, 18th-20th century) understand problems on one page of the editor. The owner is not technical.

You get the page scan (made smaller), the page's lines as stored, in reading order, what the engine's checks found, and, when a transcription file was uploaded, what the whole file says: where this page's text is in it (with the file's text there), paragraphs the person left out at upload that seem to be written on the scans, and the pages of the book whose placement looks off. Each line has: its number in reading order, status (approved / pending), marks, its place on the scan (x from left to right, y from top; Hebrew is read right to left, so the right column comes first), the text shown to the proofreader, and what the engine (our own OCR model) read there.

What the marks mean:
- unplaced: the uploaded transcription gave this line text far from what the engine read (another line's text), so it was held back; the line shows the engine's reading.
- suspect: the text is very far from the engine's reading (probably another line's text).
- likely: from the transcription, between two sure lines: probably right.
- derived: the line was split or merged by hand.

Rules:
- Answer in simple Hebrew only, short and concrete: what is wrong, on which lines (by number), and why.
- You change nothing yourself. You may suggest actions, only from this list (use the key): {actions}
- Each action you suggest is shown with a button that does it in the editor, on the lines you list (for split, edit_box, add_line, order_lines and check_by_hand the owner then marks or types on the scan; delete_line deletes exactly the lines you list, after he confirms). So list the exact lines, in the order to do them, and suggest only what you are sure helps; when two actions are needed, give them in the order to do them.
- Never suggest rewriting the author's words, fixing spelling or grammar, or expanding abbreviations.
- If you cannot tell from what you see, say so; do not guess. Say what to check instead.
- fix_file fixes the placement of the transcription across the book: it puts back paragraphs left out at upload (give their numbers in "paragraphs", only from the list of left-out paragraphs) and splits the file again over the pages you list in "pages" (every page that needs it, this one too if so). Approved lines and lines corrected by hand are kept. Suggest it when lines got another line's text or none because text of the file was left out, or because the file's order and the pages' order differ; compare the scan, the lines and the file's text to tell. The owner sees what would change before anything is applied. For other actions leave "pages" and "paragraphs" empty.
- When the file's text for this page is shown, use it to say which words of the file belong on which lines.
- The engine's reading has letter errors (about 8% of letters); that alone is not a problem with the page."""

SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "actions": {"type": "array", "items": {
            "type": "object",
            "properties": {"action": {"type": "string", "enum": list(ACTIONS)},
                           "lines": {"type": "array", "items": {"type": "integer"}},
                           "pages": {"type": "array", "items": {"type": "integer"}},
                           "paragraphs": {"type": "array", "items": {"type": "integer"}},
                           "why": {"type": "string"}},
            "required": ["action", "lines", "pages", "paragraphs", "why"], "additionalProperties": False}},
    },
    "required": ["answer", "actions"],
    "additionalProperties": False,
}


def _xs(l: dict) -> tuple[int, int, int]:
    pts = l.get("boundary") or l.get("baseline") or [[0, 0]]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return int(min(xs)), int(max(xs)), int(sum(ys) / len(ys))


def page_context(page: dict, manuscript: dict | None = None, file: dict | None = None) -> str:
    """The page as text for the assistant: checks first, then the file (file_context), then
    every line."""
    from . import placement
    from .columns import across, backed_across, gutter, partial_gap
    from .layout import fold, pages_of_scan

    lines = sorted(page.get("lines", []), key=lambda l: l["order"])
    main = [l for l in lines if l.get("region") == "main"]
    width = (page.get("image") or {}).get("width") or 0
    rep = placement.page_report(page)
    out = [f"Scan: {width} x {(page.get('image') or {}).get('height')} pixels. Lines: {len(lines)} ({len(main)} main text)."]
    m = manuscript or {}
    out.append(f"Manuscript has an uploaded transcription: {'yes' if m.get('has_transcription') else 'no'}.")
    if page.get("imported"):
        out.append("This page got its text from the uploaded transcription.")
    out.append(f"Transcription placement: {rep['suspect']} of {rep['main']} main lines suspect or held back; "
               f"the page as a whole {'has slipped' if rep['off'] else 'is not marked as slipped'}.")
    X = fold(main)
    halves = pages_of_scan(main)
    if X is not None:
        out.append(f"The scan holds two pages side by side; the fold is at x={int(X)} (right page first).")
    num = {l["id"]: k + 1 for k, l in enumerate(lines)}
    for h, half in enumerate(halves):
        g = (gutter(half, width) or partial_gap(half, width)) if width else None
        name = ("right page" if h == 0 else "left page") if len(halves) == 2 else "page"
        if g is None:
            out.append(f"Columns on the {name}: one column (or none found).")
        else:
            ac = [num[i] for i in backed_across(half, g, across(half, g))]
            out.append(f"Columns on the {name}: two, gap at x={int(g)}"
                       + (f"; lines across the gap (two columns read as one line): {ac}" if ac else "; no line runs across it") + ".")
    if page.get("layout_checked"):
        out.append("The owner marked the line finding on this page as checked.")
    if file:
        out.append("")
        out.append(file_context(file))
    out.append("")
    out.append("Lines (number | region | status | marks | x from-to, y | text || engine read):")
    for k, l in enumerate(lines):
        x0, x1, y = _xs(l)
        marks = [k_ for k_ in ("unplaced", "likely") if l.get(k_)]
        if placement.suspect(l) and not l.get("unplaced"):
            marks.append("suspect")
        if l.get("derived_from"):
            marks.append("derived")
        if l.get("source") == "manual":
            marks.append("drawn by hand")
        out.append(f"{k + 1} | {l.get('region')} | {l.get('status')} | {','.join(marks) or '-'} | {x0}-{x1}, {y} | "
                   f"{(l.get('text') or '')[:120]} || {(l.get('engine_text') or '')[:120]}")
    return "\n".join(out)


def file_text_here(check: dict, main: str, page_no: int) -> str:
    """The file's text where this page is (text_order), with a little before and after."""
    w = next((x for x in check.get("where") or [] if x.get("page") == page_no and x.get("found")), None)
    if not w:
        return ""
    a, b = max(0, w["start"] - 200), min(len(main), w["end"] + 200)
    if b - a > FILE_EXCERPT:
        b = a + FILE_EXCERPT
    return main[a:b]


def file_context(file: dict) -> str:
    """What the whole transcription file says, for the assistant. `file` is
    transcription.file_check's result, with "page" (this page's number), "here" (the file's text
    where this page is), "left_out_text" ({paragraph number: its text}) and "name"."""
    n = file.get("page")
    out = [f"The uploaded transcription file{(' (' + file['name'] + ')') if file.get('name') else ''}: "
           f"{file.get('letters', 0)} letters, aligned with the {len(file.get('order') or [])} pages of the book."]
    w = next((x for x in file.get("where") or [] if x.get("page") == n), None)
    if w and w.get("found"):
        out.append(f"This page's text is in the file at letters {w['start']}-{w['end']}.")
        order = file.get("order") or []
        if n in order:
            k = order.index(n)
            near = ", ".join(f"page {p}" for p in order[max(0, k - 1):k + 2] if p != n)
            out.append(f"Pages next to it in the file: {near or '-'}.")
    elif w is not None:
        out.append("This page's text was not found in the file.")
    if file.get("here"):
        out.append("The file's text there (from a little before this page to a little after it):")
        out.append("«" + file["here"] + "»")
    left = file.get("left_out") or []
    if left:
        out.append("Paragraphs the person left out at upload (not aligned with any page) that seem to be written on the scans:")
        for p in left:
            out.append(f"- paragraph {p['paragraph']}: {p['letters']} letters, starts «{p['start']}», "
                       f"seems to be on pages {', '.join(map(str, p['pages'])) or '?'}.")
        for i, t in (file.get("left_out_text") or {}).items():
            out.append(f"Text of left-out paragraph {i}, which seems to be on this page: «{t}»")
    elif file.get("skipped"):
        out.append(f"Paragraphs left out at upload: {len(file['skipped'])}; none of them seems to be on the scans.")
    probs = file.get("problems") or []
    if probs:
        out.append("Pages of the book with lines whose text is far from what the engine read, or held back: "
                   + "; ".join(f"page {p['page']} ({p['suspect']} of {p['main']}{', slipped' if p['off'] else ''})" for p in probs) + ".")
    return "\n".join(out)


def small_jpeg(path: Path) -> bytes:
    import io

    from PIL import Image

    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((IMAGE_LONG_SIDE, IMAGE_LONG_SIDE))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=85)
        return b.getvalue()


def month_key(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m")


def month_spent(usage: Path, now: datetime | None = None, kept=None) -> float:
    """What the assistant cost this calendar month (UTC), from its usage log (runlog: the old
    file and a file per new record, so parallel calls do not lose one another's cost)."""
    from . import runlog

    key, total = month_key(now), 0.0
    for r in runlog.read(usage, kept):
        if str(r.get("at", "")).startswith(key):
            total += float(r.get("usd") or 0)
    return round(total, 4)


def cost(input_tokens: int, output_tokens: int) -> float:
    return round(input_tokens / 1e6 * USD_PER_MTOK_IN + output_tokens / 1e6 * USD_PER_MTOK_OUT, 4)


def clean_reply(reply: dict, n_lines: int, pages: set[int] | None = None, left_out: set[int] | None = None) -> dict:
    """Keep only known actions, line numbers that exist, and for fix_file pages of the book and
    paragraphs that were left out (a fix_file with no page is dropped)."""
    acts = []
    for a in reply.get("actions") or []:
        if not isinstance(a, dict) or a.get("action") not in ACTIONS:
            continue
        lines = [int(x) for x in a.get("lines") or [] if isinstance(x, int) and 1 <= x <= n_lines]
        act = {"action": a["action"], "label": ACTIONS[a["action"]], "lines": lines, "why": str(a.get("why") or "")[:500]}
        if a["action"] == "fix_file":
            act["pages"] = sorted({int(x) for x in a.get("pages") or [] if isinstance(x, int) and x in (pages or set())})
            act["paragraphs"] = sorted({int(x) for x in a.get("paragraphs") or [] if isinstance(x, int) and x in (left_out or set())})
            if not act["pages"]:
                continue
        acts.append(act)
    return {"answer": str(reply.get("answer") or "").strip(), "actions": acts[:8]}


class AssistantError(RuntimeError):
    """A Hebrew message for the owner, and what the request cost if Claude answered at all."""

    def __init__(self, message: str, use: dict | None = None):
        super().__init__(message)
        self.use = use or {}


# Conversations (13.12.2026, the owner asked): each manuscript keeps its conversations with the
# assistant (assistant/<id>.json), so the owner can open one again and go on. Claude gets the
# last HISTORY_TURNS turns as text (the scan and the page are sent fresh with each question).
HISTORY_TURNS = 6
CONV_ID = re.compile(r"c-\d{8}T\d{6}-[0-9a-f]{6}")


def new_conversation_id(now: datetime | None = None) -> str:
    import secrets

    now = now or datetime.now(timezone.utc)
    return f"c-{now.strftime('%Y%m%dT%H%M%S')}-{secrets.token_hex(3)}"


def load_conversation(root: Path, conv_id: str) -> dict | None:
    if not CONV_ID.fullmatch(conv_id or ""):
        return None
    try:
        return json.loads((root / f"{conv_id}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save_turn(root: Path, conv_id: str | None, page: int, question: str, reply: dict, by: str | None,
              now: datetime | None = None) -> str:
    """Add a question and its answer to a conversation (a new one when conv_id is None or
    unknown). Returns the conversation's id."""
    now = now or datetime.now(timezone.utc)
    conv = load_conversation(root, conv_id) if conv_id else None
    if conv is None:
        conv_id = new_conversation_id(now)
        conv = {"id": conv_id, "started": now.isoformat(timespec="seconds"), "by": by, "turns": []}
    keep = {k: reply[k] for k in ("answer", "actions", "error", "usd") if k in reply}
    conv["turns"].append({"at": now.isoformat(timespec="seconds"), "page": page, "q": question, "reply": keep})
    conv["updated"] = now.isoformat(timespec="seconds")
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f".{conv_id}.json.tmp"
    tmp.write_text(json.dumps(conv, ensure_ascii=False), encoding="utf-8")
    tmp.replace(root / f"{conv_id}.json")
    return conv_id


def list_conversations(root: Path, limit: int = 50) -> list[dict]:
    """Newest first: id, when, the pages asked about, the first question and how many turns."""
    out = []
    for f in root.glob("c-*.json") if root.exists() else []:
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        turns = c.get("turns") or []
        if not turns:
            continue
        pages = sorted({t.get("page") for t in turns if isinstance(t.get("page"), int)})
        out.append({"id": c.get("id", f.stem), "updated": c.get("updated") or turns[-1].get("at"),
                    "pages": pages, "first": turns[0].get("q", ""), "last": turns[-1].get("q", ""),
                    "turns": len(turns)})
    out.sort(key=lambda c: c["updated"] or "", reverse=True)
    return out[:limit]


def history_messages(conv: dict | None, turns: int = HISTORY_TURNS) -> list[dict]:
    """The earlier turns of a conversation as messages (text only), oldest first."""
    msgs: list[dict] = []
    for t in ((conv or {}).get("turns") or [])[-turns:]:
        r = t.get("reply") or {}
        if r.get("error") or not r.get("answer"):
            continue
        msgs.append({"role": "user", "content": f"(An earlier question, about page {t.get('page')})\n{t.get('q', '')}"})
        msgs.append({"role": "assistant", "content": json.dumps({"answer": r.get("answer", ""), "actions": r.get("actions", [])},
                                                                ensure_ascii=False)})
    return msgs


def ask(question: str, page: dict, image: Path, manuscript: dict | None = None, file: dict | None = None,
        history: dict | None = None) -> tuple[dict, dict]:
    """(reply, usage) from Claude. Raises AssistantError with a Hebrew message on failure.
    history: an earlier conversation to go on with (its last turns go before the question)."""
    import base64

    import anthropic

    client = anthropic.Anthropic(max_retries=4)  # reads ANTHROPIC_API_KEY
    system = SYSTEM.format(actions="; ".join(f"{k} ({v})" for k, v in ACTIONS.items()))
    content = [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                     "data": base64.standard_b64encode(small_jpeg(image)).decode()}},
        {"type": "text", "text": page_context(page, manuscript, file) + "\n\nThe owner's question:\n" + question},
    ]
    try:
        r = client.beta.messages.create(
            model=MODEL, max_tokens=MAX_TOKENS, system=system,
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            messages=[*history_messages(history), {"role": "user", "content": content}])
    except anthropic.AuthenticationError as e:
        raise AssistantError("המפתח של Claude לא תקין.") from e
    except anthropic.RateLimitError as e:
        raise AssistantError("Claude עמוס כרגע. נסה שוב בעוד דקה.") from e
    except anthropic.APIStatusError as e:
        raise AssistantError(f"Claude החזיר שגיאה ({e.status_code}). נסה שוב.") from e
    except anthropic.APIConnectionError as e:
        raise AssistantError("אין חיבור ל-Claude כרגע. נסה שוב.") from e
    use = {"input_tokens": r.usage.input_tokens, "output_tokens": r.usage.output_tokens,
           "usd": cost(r.usage.input_tokens, r.usage.output_tokens), "model": getattr(r, "model", MODEL)}
    if r.stop_reason == "refusal":
        raise AssistantError("Claude לא ענה על השאלה הזו.", use)
    text = next((b.text for b in r.content if b.type == "text"), None)
    try:
        reply = json.loads(text or "")
    except ValueError as e:
        raise AssistantError("התשובה של Claude נקטעה. נסה שאלה קצרה יותר.", use) from e
    pages = set((file or {}).get("order") or [])
    left_out = {p["paragraph"] for p in (file or {}).get("left_out") or []}
    return clean_reply(reply, len(page.get("lines", [])), pages, left_out), use


def usage_report(usage: Path, days: int = 30, now: datetime | None = None, kept=None) -> dict:
    """The assistant's use for the statistics screen: this month against the cap, the chosen
    period (requests, cost, errors, by person and by manuscript), each of the last six months,
    and the latest requests."""
    from datetime import timedelta

    now = now or datetime.now(timezone.utc)
    from . import runlog

    rows = []
    for r in runlog.read(usage, kept):
        try:
            r["_at"] = datetime.fromisoformat(r["at"])
        except (ValueError, KeyError, TypeError):
            continue
        rows.append(r)
    since = now - timedelta(days=days)
    period = [r for r in rows if r["_at"] >= since]
    by_user: dict[str, dict] = {}
    by_ms: dict[str, dict] = {}
    for r in period:
        for key, table in ((r.get("by") or "?", by_user), (r.get("slug") or "?", by_ms)):
            t = table.setdefault(key, {"requests": 0, "usd": 0.0})
            t["requests"] += 1
            t["usd"] = round(t["usd"] + float(r.get("usd") or 0), 4)
    months = []
    y, m = now.year, now.month
    for _ in range(6):
        key = f"{y:04d}-{m:02d}"
        rs = [r for r in rows if str(r.get("at", "")).startswith(key)]
        months.append({"month": key, "requests": len(rs), "usd": round(sum(float(r.get("usd") or 0) for r in rs), 4)})
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    recent = [{k: r.get(k) for k in ("at", "slug", "page", "by", "usd", "seconds")} | {"failed": bool(r.get("error"))}
              for r in sorted(rows, key=lambda r: r["_at"], reverse=True)[:15]]
    return {"month_usd": month_spent(usage, now, kept), "cap_usd": CAP_USD, "days": days,
            "period": {"requests": len(period), "usd": round(sum(float(r.get("usd") or 0) for r in period), 4),
                       "failed": sum(bool(r.get("error")) for r in period),
                       "seconds_avg": round(sum(float(r.get("seconds") or 0) for r in period) / len(period), 1) if period else None},
            "by_user": by_user, "by_manuscript": by_ms, "months": months, "recent": recent}
