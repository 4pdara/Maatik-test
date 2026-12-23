"""Fake engine for the editor tests (web/scripts/e2e) and screenshots: one manuscript ("demo"),
synthetic pages, saves kept in memory. No real manuscript. Serves 127.0.0.1:8765 (or MOCK_PORT)."""
import io, json, os, re, sys, threading, time
from time import sleep
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[3] / "engine"))
from maatik_engine import invites as inv_mod, users as usr
USERS = {"owner": usr.new_user("owner", "בעל השירות", "secret-password-1", "admin", None),
         "moti": usr.new_user("moti", "מוטי כהן", "secret-password-2", "editor", "owner")}
from maatik_engine import activity as act, shared
import tempfile, pathlib
_now = usr.now_iso()
EVENTS = [{"ts": _now, "user": "owner", "kind": "login"}, {"ts": _now, "user": "owner", "kind": "active", "slug": "demo"},
          {"ts": _now, "user": "moti", "kind": "save", "slug": "demo", "page": 1, "changes": {"approved": 12, "corrected": 3, "edited": 4, "added": 0, "deleted": 0, "region": 0, "unapproved": 0}}]
# MOCK_BUSY=1: a month of work, as the statistics look in use (stats.test.mjs, screenshots).
TRAININGS, USED = [], None
if os.environ.get("MOCK_BUSY"):
    import datetime as _dt, random as _rnd
    _r, _t = _rnd.Random(7), _dt.datetime.now(_dt.timezone.utc)
    USERS["dina"] = usr.new_user("dina", "דינה לוי", "secret-password-3", "editor", "owner")
    USERS["old"] = usr.new_user("old", "יוסף אברהמי", "secret-password-4", "editor", "owner")
    for _name, _share, _speed in (("owner", 0.8, 95), ("moti", 0.55, 140), ("dina", 0.2, 60)):
        for _d in range(80, 0, -1):
            _day = _t - _dt.timedelta(days=_d)
            if _day.weekday() == 5 or _r.random() > _share: continue
            _n = _r.randint(12, 170)
            for _m in range(_n):
                EVENTS.append({"ts": (_day.replace(hour=8, minute=0) + _dt.timedelta(minutes=_m)).isoformat(timespec="seconds"), "user": _name, "kind": "active", "slug": "demo"})
            EVENTS.append({"ts": _day.replace(hour=12).isoformat(timespec="seconds"), "user": _name, "kind": "save", "slug": "demo", "page": _d,
                           "changes": {"approved": int(_n * _speed / 60), "corrected": int(_n * _speed / 150), "edited": 9, "added": _r.randint(0, 3), "deleted": _r.randint(0, 2), "region": 0, "unapproved": 0}})
    EVENTS.sort(key=lambda e: e["ts"])
    for _k in range(9):
        TRAININGS.append({"slug": ["demo", "ms-b"][_k % 2], "version": f"v{_k + 1}", "started_by": "owner", "created_at": (_t - _dt.timedelta(days=75 - 8 * _k)).isoformat(timespec="seconds"),
                          "promoted": _k % 3 != 2, "train_lines": 300 + 90 * _k, "before": {"cer": 0.12 - 0.008 * _k}, "after": {"cer": 0.11 - 0.008 * _k}})
    _ms = ["כתב יד לבדיקה", "אגרות 1", "דרשות לשבתות השנה", "חידושים על מסכת שבת", "פנקס הקהילה", "שאלות ותשובות, כרך ב", "פירוש על התורה"]
    USED = {"month_usd": 6.38, "cap_usd": 10.0, "days": 30, "period": {"requests": 91, "usd": 6.38, "failed": 3, "seconds_avg": 27.4},
            "by_user": {"owner": {"requests": 74, "usd": 5.2}, "moti": {"requests": 17, "usd": 1.18}},
            "by_manuscript": {("demo" if _i == 0 else "ms-b" if _i == 1 else f"ms-{_i}"): {"requests": 30 - 4 * _i, "usd": round(2.1 - 0.29 * _i, 2), "name": _n} for _i, _n in enumerate(_ms)},
            "months": [{"month": "2026-12", "requests": 91, "usd": 6.38}, {"month": "2026-11", "requests": 40, "usd": 2.71}] + [{"month": f"2026-{m:02d}", "requests": 0, "usd": 0} for m in (10, 9, 8, 7)],
            "recent": [{"at": (_t - _dt.timedelta(hours=5 * _i)).isoformat(timespec="seconds"), "slug": ["demo", "ms-b"][_i % 2], "page": _i + 1, "by": "owner", "usd": 0.07, "seconds": 21, "failed": _i == 3} for _i in range(15)]}
INVITES = []
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image, ImageDraw

W, H = 1600, 900
TEXTS = [
    "לחג הסוכות",
    "בעשור. עוד רמזה לנו סדר התשובה והתפילה, כשיכנסו לב\"ה ליל יום הכיפורים, צריך",
    "לומר כל נדרי ולהתיר הנדרים שנדרו בשנה שעברה, ואחר כך יאמרו",
    "וסלחת לעוננו ולחטאתנו ונחלתנו",
]
ENGINE = [
    "ש לחג הסוכות",
    "בעשור עוד רמזה ליו סדר התשובה והתפילה רשירנסו לבה ליליום הריפוחם צרין",
    "לומר כל נדרי ולהתיר הנדרים שנדרו בשנה שעברה ואחר כך יאמרו",
    "וסלחת לעוננו ולחטאתנו ונחלתנו",
]
def line(i):
    y = 120 + i * 170
    x0, x1 = 120, 1480
    if i == 0: x1 = 1250  # the engine's box missed the first word (as in the report)
    return {"id": f"l_{i:012x}", "order": i, "region": "main",
            "baseline": [[x1, y + 60], [x0, y + 60]], "boundary": [[x0, y], [x1, y], [x1, y + 80], [x0, y + 80]],
            "text": TEXTS[i], "words": [], "engine_text": ENGINE[i], "llm": None, "source": "engine",
            "status": "approved" if i in (0, 1) else "pending", "model_version": "ppocrv6-small"}
JOBS = {}
TRAIN = {}
UP = []
TURNED = set()
FAILED = []
QUEUE = [0.0]
ONE = threading.Lock()
PAGE = {"schema_version": 1, "revision": 3, "image": {"file": "0001.jpg", "width": W, "height": H},
        "lines": [line(i) for i in range(4)]}
_w = line(3); _w2 = dict(line(3), id="l_00000000000a", order=4, text="ונחלתנו", engine_text="ונחלתנו")
_w["boundary"] = [[900, 630], [1480, 630], [1480, 710], [900, 710]]; _w["baseline"] = [[1480, 690], [900, 690]]; _w["text"] = _w["engine_text"] = "וסלחת לעוננו ולחטאתנו"
_w2["boundary"] = [[120, 632], [520, 632], [520, 712], [120, 712]]; _w2["baseline"] = [[520, 692], [120, 692]]
PAGE["lines"][3] = _w; PAGE["lines"].append(_w2)
# A word written between the lines above line 3, kept with it (engine wrap.left_out, 16.12.2026).
PAGE["lines"].append(dict(line(2), id="l_00000000000b", order=5, region="interlinear", of="l_000000000002",
                          boundary=[[900, 425], [1100, 425], [1100, 458], [900, 458]], baseline=[[1100, 452], [900, 452]],
                          text="בשורה", engine_text="בשורה", status="pending"))
import os
# An AI check of page 1 (MOCK_REVIEW=1, web/scripts/e2e/ai-marks.test.mjs): one offer and one doubt
# not decided yet on line 3, and corrections already taken on lines 3 and 4 (one of them a word the
# writer crossed out, kept as an erased mark beside the text). Synthetic text only.
REVIEW = None
if os.environ.get("MOCK_REVIEW"):
    _l1, _l2, _l3 = PAGE["lines"][1], PAGE["lines"][2], PAGE["lines"][3]
    # 23.12.2026: the AI's offers go in by themselves (status auto), undoable: שנדרי on line 3
    _l2["text"] = _l2["text"].replace("שנדרו", "שנדרי")
    _l2["ai_fixes"] = [{"from": "ואחרכך", "to": "ואחר כך", "kind": "split", "at": _now, "by": "owner"},
                       {"from": "שנדרו", "to": "שנדרי", "kind": "letter", "at": _now, "by": "ai", "auto": True, "why": "האות האחרונה יוד"}]
    _l3["ai_fixes"] = [{"from": "לעוננו", "to": "~~לעוננו~~", "kind": "word", "at": _now, "by": "owner", "why": "קו מחיקה על המילה"}]
    _l3["marks"] = [{"kind": "erased", "start": 6, "end": 12, "t": "לעוננו", "box": None}]
    _it = lambda i, lid, frm, to, kind, label, why, status, **kw: {"id": f"r{i}", "line_id": lid, "line_no": 3, "from": frm, "to": to,
        "kind": kind, "kind_label": label, "why": why, "mechanical": False, "status": status, "approved_line": False, **kw}
    REVIEW = {"at": _now, "by": "owner", "model": "gemini-4-neon (חשיבה low) + כללים", "bands": 1, "errors": [], "usd": 0.05,
              "revision": 3, "lines": [], "items": [
                  _it(1, _l2["id"], "שנדרו", "שנדרי", "letter", "חילוף אות דומה", "האות האחרונה יוד", "auto"),
                  # on an approved line an offer stays an offer (nothing goes into an approved line by itself)
                  _it(7, _l1["id"], "רמזה", "רמז", "extra", "אות מיותרת", "אין ה בסוף", "suggested", approved_line=True),
                  _it(2, _l2["id"], "יאמרו", "יאמר", "extra", "אות מיותרת", "ספק באות האחרונה", "suggested",
                      doubt=True, gate="engine_score", preticked=True),
                  _it(3, _l2["id"], "ואחרכך", "ואחר כך", "split", "הפרדת מילים מחוברות", "רווח ברור בין המילים", "accepted"),
                  # 23.12.2026: a code check's doubt (the AI held back: the word is there twice) on line 2,
                  # the AI's own doubt on line 4, and a code check's offer that went in on line 2.
                  _it(4, _l1["id"], "צריך", "צריכין", "word", "מילה אחרת", "", "suggested", doubt=True, gate="number"),
                  _it(5, _l3["id"], "ולחטאתנו", "ולחטאותינו", "missing", "אות חסרה", "לא ברור בסריקה", "suggested", doubt=True, gate="ai_doubt"),
                  _it(6, _l1["id"], "לבה", 'לב"ה', "quotes", "גרשיים", "סימן ראשי התיבות כמו בשאר כתב היד", "accepted",
                      doubt=True, gate="abbreviation")]}
    # the engine unsure of one word on line 3 (its own doubt, for the switch that hides those marks)
    _l2["words"] = [{"text": w, "confidence": 0.2 if w == "ולהתיר" else 0.99, "box": None, "alternatives": [], "doubtful": False}
                    for w in _l2["engine_text"].split(" ")]
    _l1["ai_fixes"] = [{"from": "לבה", "to": 'לב"ה', "kind": "quotes", "at": _now, "by": "owner", "gate": "abbreviation"}]
if os.environ.get("MOCK_LONG"):
    def _ln(i):
        y = 40 + i * 28
        return {"id": f"l_{i + 100:012x}", "order": i, "region": "main", "baseline": [[1480, y + 20], [120, y + 20]],
                "boundary": [[120, y], [1480, y], [1480, y + 24], [120, y + 24]],
                "text": f"שורה מספר {i + 1} " + "ועוד טקסט ארוך של השורה " * 3, "words": [], "engine_text": f"שורה מספר {i + 1}",
                "llm": None, "source": "engine", "status": "pending", "model_version": "x"}
    PAGE["lines"] = [_ln(i) for i in range(30)]
if os.environ.get("MOCK_COLS"):
    def _cl(i, col):
        y = 60 + i * 50
        x0, x1 = (820, 1598) if col == 0 else (2, 800)
        return {"id": f"l_{i * 2 + col + 200:012x}", "order": i * 2 + col, "region": "main", "baseline": [[x1, y + 30], [x0, y + 30]],
                "boundary": [[x0, y], [x1, y], [x1, y + 40], [x0, y + 40]], "text": f"טור {col} שורה {i}", "words": [],
                "engine_text": f"טור {col} שורה {i}", "llm": None, "source": "engine", "status": "pending", "model_version": "x"}
    PAGE["lines"] = [_cl(i, c) for i in range(16) for c in (0, 1)]
    if os.environ.get("MOCK_MERGE"):
        # Rows 3, 7, 11: the engine took the line of each column as one line across the gap.
        out = []
        for i in range(16):
            if i in (3, 7, 11):
                y = 60 + i * 50
                out.append({"id": f"l_{i + 900:012x}", "order": 0, "region": "main", "baseline": [[1598, y + 30], [2, y + 30]],
                            "boundary": [[2, y], [1598, y], [1598, y + 40], [2, y + 40]], "text": f"טור 0 שורה {i} טור 1 שורה {i}",
                            "words": [], "engine_text": f"טור 0 שורה {i} טור 1 שורה {i}", "llm": None, "source": "engine",
                            "status": "pending", "model_version": "x"})
            else:
                out += [_cl(i, 0), _cl(i, 1)]
        pass
        from maatik_engine.layout import reading_order
        if os.environ.get("MOCK_RAGGED"):
            # Ragged columns: the edges at the gap differ from row to row.
            for l in out:
                xs = [p[0] for p in l["boundary"]]
                if min(xs) >= 800:   # right column: its left edge moves
                    d = (int(l["boundary"][0][1]) * 7) % 140
                    l["boundary"] = [[x + d if x == min(xs) else x, y] for x, y in l["boundary"]]
                    l["baseline"] = [[x + d if x == min(xs) else x, y] for x, y in l["baseline"]]
                elif max(xs) <= 800:  # left column: its right edge moves
                    d = (int(l["boundary"][0][1]) * 11) % 160
                    l["boundary"] = [[x - d if x == max(xs) else x, y] for x, y in l["boundary"]]
                    l["baseline"] = [[x - d if x == max(xs) else x, y] for x, y in l["baseline"]]
        PAGE["lines"] = reading_order(out)
        if os.environ.get("MOCK_MANUAL"):
            # A line a person added at the end: the order is no longer the engine's column order.
            PAGE["lines"].append({"id": "l_00000000abcd", "order": len(PAGE["lines"]), "region": "main",
                                  "baseline": [[300, 880], [600, 880]], "boundary": [[300, 850], [600, 850], [600, 890], [300, 890]],
                                  "text": "שורה שנוספה", "words": [], "engine_text": "", "llm": None, "source": "manual",
                                  "status": "approved", "model_version": None})
PAGES = {1: "MS006147_099A", 2: "MS006147_100A", 3: "MS006147_101A", 4: "MS006147_102A"}
DELETED = []
if os.environ.get("MOCK_SUSPECT"):
    for l in PAGE["lines"]:
        if l.get("status") == "pending" and (l["order"] == 3 or os.environ["MOCK_SUSPECT"] == "off"):
            l["text"] = "והנה טקסט אחר לגמרי משורה אחרת שאין לו קשר " + str(l["order"])
if os.environ.get("MOCK_LIKELY"):
    for l in PAGE["lines"]:
        if l.get("status") == "pending" and l["order"] in (3, 4):
            l["likely"] = True
MS = {"slug": "demo", "has_transcription": True, "name": "כתב יד לבדיקה", "active_model": None, "split": None, "page_labels": {},
      "script_type": None, "training_permission": "none"}
# MOCK_REAL=<folder>: page 1 is a real page of the test site and its review (page.json, review.json,
# written by .github/scripts/live_marks.py), for live-marks.mjs. Only on the runner; never printed.
if os.environ.get("MOCK_REAL"):
    _d = pathlib.Path(os.environ["MOCK_REAL"])
    PAGE = json.loads((_d / "page.json").read_text(encoding="utf-8"))
    REVIEW = json.loads((_d / "review.json").read_text(encoding="utf-8"))


def image():
    im = Image.new("RGB", (W, H), (236, 226, 204)); d = ImageDraw.Draw(im)
    for l in PAGE["lines"]:
        if not l.get("boundary"): continue
        xs, ys = [p[0] for p in l["boundary"]], [p[1] for p in l["boundary"]]
        x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
        x = x1
        while x > x0 + 40:
            w = 40 + (x * 7) % 90
            d.rectangle([x - w, y0 + min(25, (y1 - y0) // 4), x, max(y0 + min(25, (y1 - y0) // 4), y1 - min(10, (y1 - y0) // 4))], fill=(70, 55, 40)); x -= w + 22
    b = io.BytesIO(); im.save(b, "JPEG"); return b.getvalue()
IMG = image()
def light():
    """The lighter copy (engine: scancopy.py): here at 0.6 of the size, so that a mistake in the scale shows."""
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(IMG)); b = io.BytesIO()
    im.resize((round(im.width * 0.6), round(im.height * 0.6))).save(b, "WEBP", quality=80)
    return b.getvalue()
SLOW, ASKED, STUCK = [0.0], [], []
class H(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json"):
        if not isinstance(body, bytes): body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
    def who(self):
        return self.headers.get("X-Maatik-User")
    def do_GET(self):
        p = self.path.split("?")[0]
        # For loading.test.mjs: /mock/slow/<seconds> makes the lists slow; /mock/asked says what was asked since.
        if p.startswith("/mock/slow/"):
            SLOW[0] = float(p.rsplit("/", 1)[1]); ASKED.clear(); return self.send(200, {})
        # /mock/queue/<seconds>: as the real engine, one request at a time, each taking this long.
        if p.startswith("/mock/queue/"):
            QUEUE[0] = float(p.rsplit("/", 1)[1]); return self.send(200, {})
        if p == "/mock/asked": return self.send(200, ASKED)
        # /mock/stuck/<end of a path>: the next request for it is never answered (as seen live, 22.12.2026).
        if p.startswith("/mock/stuck/"): STUCK.append(p[len("/mock/stuck"):]); return self.send(200, {})
        ASKED.append(self.path)
        if STUCK and p.endswith(STUCK[0]): STUCK.clear(); sleep(40); return
        if QUEUE[0]:
            with ONE: sleep(QUEUE[0])
        if SLOW[0] and re.match(r"^/v1/(manuscripts(/demo(/pages)?)?|stats)$", p): sleep(SLOW[0])
        if p == "/v1/users": return self.send(200, [usr.public(u) for u in USERS.values()])
        m = re.match(r"^/v1/users/([a-z0-9._-]+)$", p)
        if m: return self.send(200, usr.public(USERS[m.group(1)])) if m.group(1) in USERS else self.send(404, {"detail": "no"})
        if p == "/v1/invites": return self.send(200, [inv_mod.public(i) for i in INVITES][::-1])
        if p == "/v1/dictionary": return self.send(200, {"words": [], "sources": {}, "approved": {"words": [], "removed": []}})
        if p == "/v1/stats":
            days = int((re.search(r"days=([0-9]+)", self.path) or [0, 30])[1])
            since = act.since_days(days).isoformat(timespec="seconds")
            out = act.summarize([e for e in EVENTS if e["ts"] >= since], TRAININGS)
            seen = {x["user"] for x in out["users"]}
            out["users"] += [act.empty_stats(n) for n in USERS if n not in seen]
            for x in out["users"]:
                x["display_name"] = USERS[x["user"]]["display_name"]; x["role"] = USERS[x["user"]]["role"]
            out["days"] = days
            if self.who() and USERS.get(self.who(), {}).get("role") != "admin": out["users"] = [x for x in out["users"] if x["user"] == self.who()]
            return self.send(200, out)
        if p == "/v1/shared-models":
            out = shared.summary(pathlib.Path(tempfile.mkdtemp()), {"demo": MS})
            for layer in out["layers"]:
                layer["estimate_all"] = shared.estimate(264, 6); layer["job"] = None
            out["manuscripts"] = [{"slug": "demo", "name": MS["name"], "script_type": MS["script_type"], "training_permission": "owner"}]
            return self.send(200, out)
        if p.endswith("/error-report"): return self.send(404, {"detail": "no report yet"})
        # The sort times (23.12.2026): demo is the one changed last, so it stays first by default.
        if p == "/v1/manuscripts": return self.send(200, [dict(MS, pages=1, approved=1, lines=4, reads_with="general:v2",
                 created_at="2026-12-10T08:00:00+00:00", updated_at="2026-12-23T09:00:00+00:00",
                 progress={"first": 1, "lines": 4 * len(PAGES), "approved": 1, "recognized": len(PAGES), "off_pages": [1, 3] if os.environ.get("MOCK_SUSPECT") == "off" else []}),
            {"slug": "cal", "name": "מכויל", "active_model": "v1", "reads_with": "general:v2", "pages": 3,
             "created_at": "2026-12-01T08:00:00+00:00", "updated_at": "2026-12-20T09:00:00+00:00",
             "progress": {"first": None, "lines": 10, "approved": 10, "recognized": 1, "off_pages": []}},
            {"slug": "scr", "name": "סוג כתב", "active_model": None, "reads_with": "script-moroccan:v1", "pages": 2,
             "created_at": "2026-12-15T08:00:00+00:00", "updated_at": "2026-12-16T09:00:00+00:00"},
            {"slug": "bas", "name": "בסיס", "active_model": None, "reads_with": "base:ppocrv6-small", "pages": 1}])
        if p == "/v1/manuscripts/demo": return self.send(200, dict(MS, deleted_pages=DELETED))
        if p == "/v1/manuscripts/demo/pages":
            return self.send(200, [{"page": n, "label": l, "test": n == 4, "recognized": True, "lines": 4, "approved": 1 if n == 3 else 0, "revision": 3,
                                    "image": f"{n:04d}.jpg" if n not in TURNED else f"{n:04d}.rot90.jpg", "poor_lines": n == 2,
                                    "placement": {"suspect": 5, "main": 20, "off": True} if os.environ.get("MOCK_SUSPECT") == "off" and n in (1, 3) else None} for n, l in sorted(PAGES.items())])
        if re.match(r"^/v1/manuscripts/demo/pages/\d+$", p):
            if os.environ.get("MOCK_ALT"):
                l2 = PAGE["lines"][2]
                if not l2["words"]:
                    l2["words"] = [{"text": w, "confidence": 0.9, "box": None, "alternatives": [], "doubtful": False} for w in l2["engine_text"].split(" ")]
                marks = [{"s": 0.1, "level": None} for _ in l2["words"]]
                marks[2] = {"s": 2.0, "level": "high", "alt": ["נדרים", "נדרו", "נדר"]}
                return self.send(200, dict(PAGE, doubt={l2["id"]: marks}))
            return self.send(200, PAGE)
        if re.match(r"^/v1/manuscripts/demo/pages/\d+/image$", p) and "retry=" not in self.path and len(FAILED) < 2:
            FAILED.append(1); return self.send(503, {"detail": "restarting"})
        if p.endswith("/image") and "size=read" in self.path: return self.send(200, light(), "image/webp")
        if re.match(r"^/v1/manuscripts/demo/pages/\d+/(image|thumb)$", p): return self.send(200, IMG, "image/jpeg")
        if p.endswith("/models"): return self.send(200, {"active_model": None, "split": None, "versions": []})
        if p.endswith("/training"):
            import time
            job = None
            if TRAIN:
                done = time.time() - TRAIN["t"] > 25
                job = {"job_id": "fc-train1", "epochs": 6, "started_at": "2026-12-01T18:00:00+00:00", "status": "done" if done else "running", "epochs_done": []}
                if done: job["result"] = {"status": "ok", "metrics": {"version": "v3", "promoted": True, "before": {"cer": 0.05}, "after": {"cer": 0.03}, "train_lines": 40, "test_lines": 10, "test_pages": [], "seconds": 300, "created_at": "2026-12-01T18:05:00+00:00", "trained_from": "v2", "training": {"seconds": 290, "weights": []}}, "estimated_usd": 0.1}
            return self.send(200, {"approved_train_lines": 41, "last_trained_lines": 0, "last_version": None, "job": job})
        if p.endswith("/doubt-stats"): return self.send(200, {})
        if p.startswith("/v1/manuscripts/ms-new/export."):
            return self.send(200, ("תעתוק לדוגמה " * 5).encode(), "text/plain; charset=utf-8")
        if p.endswith("/writer-guess"):
            return self.send(200, {"writer": "יוסף בירדוגו", "closeness": "very", "distance": 0.21, "threshold": 0.37, "known_writers": 9,
                                    "candidates": [{"writer": "יוסף בירדוגו", "distance": 0.21}, {"writer": "שמואל אבן דנאן", "distance": 0.33}, {"writer": "בנימין מורנו", "distance": 0.36}]})
        if p.startswith("/v1/jobs/"):
            j = JOBS.get(p.rsplit("/", 1)[1])
            if not j: return self.send(404, {"detail": "no job"})
            import time
            if time.time() - j["t"] < 2: return self.send(200, {"status": "running"})
            return self.send(200, {"status": "done", "result": j["result"]})
        if p == "/v1/experiments/proofread" and REVIEW:
            res = {"wrong_words": 3, "word_accuracy_pct": 70.0, "engine_marks": False,
                   "classes": {"hidden": 1, "blocked": 1, "ai_changed": 1}, "blocked_by_gate": {"number": 1},
                   "by_kind": {"abbreviation_mark": {"hidden": 1}, "one_letter_swap": {"blocked": 1, "ai_changed": 1}}}
            run = {"run": "demo-20261222T000000Z", "model": "gemini-4-neon, חשיבה low", "after": {"cer": 0.03, "wer": 0.3, "lines": 1},
                   "verdicts": {"right": 1}, "usd": 0.05, "answered_lines": 1, "label": "Neon, חשיבה low, כללים v1", "residual": res}
            line = {"page": 1, "line_id": "l_000000000002", "order": 3, "box": [120, 460, 1480, 540], "page_size": [1600, 900],
                    "approved": TEXTS[2], "engine": TEXTS[2], "ai": {"neon_low": {"text": TEXTS[2], "fixes": [], "doubts": [],
                    "residual": [{"got": "שנדרו", "want": "שנדרי", "words": 1, "class": "hidden", "kind": "one_letter_swap", "gate": None}]}}}
            return self.send(200, {"slug": "demo", "name": "כתב יד לבדיקה", "set": "calib", "label": "קריאה של המודל המכויל",
                                   "slugs": ["demo"], "sets": {"calib": "קריאה של המודל המכויל"}, "raw": {"cer": 0.05, "wer": 0.4, "lines": 1},
                                   "runs": {"neon_low": run}, "pages": [1], "lines": [line]})
        if p == "/v1/manuscripts/demo/pages/1/review":
            if REVIEW: return self.send(200, REVIEW)
            return self.send(404, {"detail": "no review yet"})
        if p == "/v1/assistant/usage": return self.send(200, USED or {"month_usd": 0.42, "cap_usd": 10.0, "days": 30,
            "period": {"requests": 6, "usd": 0.42, "failed": 1, "seconds_avg": 24.5},
            "by_user": {"owner": {"requests": 6, "usd": 0.42}},
            "by_manuscript": {"demo": {"requests": 4, "usd": 0.30, "name": "כתב יד לבדיקה"}, "ms-b": {"requests": 2, "usd": 0.12, "name": "אגרות 1"}},
            "months": [{"month": "2026-12", "requests": 6, "usd": 0.42}] + [{"month": f"2026-{m:02d}", "requests": 0, "usd": 0} for m in (11, 10, 9, 8, 7)],
            "recent": [{"at": "2026-12-09T23:40:00+00:00", "slug": "demo", "page": 1, "by": "owner", "usd": 0.07, "seconds": 21, "failed": False},
                       {"at": "2026-12-09T23:10:00+00:00", "slug": "ms-b", "page": 4, "by": "owner", "usd": 0.0, "seconds": 3, "failed": True}]})
        if p.endswith("/transcription"): return self.send(200, {"file": "sample.docx", "pages": [], "totals": {}})
        return self.send(404, {"detail": "mock: " + p})
    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        # Running the AI check of page 1 (23.12.2026): one new offer on line 4, put into the line at
        # once as the engine does (review.auto_apply), and the page's revision goes up.
        if self.path == "/v1/manuscripts/demo/pages/1/review" and REVIEW:
            from maatik_engine import review as _rv
            import time
            _l4 = PAGE["lines"][3]
            if not any(i["id"] == "r9" for i in REVIEW["items"]):
                REVIEW["items"].append({"id": "r9", "line_id": _l4["id"], "line_no": 4, "from": "וסלחת", "to": "וסלחתה", "kind": "missing",
                                        "kind_label": "אות חסרה", "why": "ה בסוף המילה", "mechanical": False, "status": "suggested", "approved_line": False})
            if _rv.auto_apply(REVIEW, PAGE): PAGE["revision"] += 1
            REVIEW["revision"] = PAGE["revision"]
            JOBS["fc-review"] = {"t": time.time(), "result": {"review": REVIEW, "usd": 0.05, "month_usd": 0.5, "cap_usd": 50}}
            return self.send(200, {"job_id": "fc-review"})
        # The owner's choices on the AI check of page 1, as the engine makes them (review.decide).
        if self.path == "/v1/manuscripts/demo/pages/1/review/decide" and REVIEW:
            from maatik_engine import review as _rv
            b = json.loads(raw or b"{}")
            if b.get("revision") != PAGE["revision"]: return self.send(409, {"detail": {"message": "changed", "revision": PAGE["revision"]}})
            res = _rv.decide(REVIEW, PAGE, [str(x) for x in b.get("accept") or []], [str(x) for x in b.get("reject") or []], self.who() or "owner")
            if res["accepted"] or res["undone"]: PAGE["revision"] += 1
            REVIEW["revision"] = PAGE["revision"]
            return self.send(200, {"page_json": PAGE, "review": REVIEW, "result": res})
        if self.path == "/v1/manuscripts/demo/pages/rotate":
            import time
            b = json.loads(raw); jobs = {}
            for n in b["pages"]:
                TURNED.add(n); JOBS[f"fc-t{n}"] = {"t": time.time(), "result": {"status": "ok"}}; jobs[str(n)] = f"fc-t{n}"
            return self.send(200, {"jobs": jobs, "has_work": [], "missing": []})
        if self.path == "/v1/manuscripts/demo/pages/1/assistant":
            import time
            JOBS["fc-asst"] = {"t": time.time(), "result": {
                "answer": "בשורות 3, 4 ו-5 הטקסט מהתעתוק שייך לשורות אחרות: מה שהמודל קרא שם שונה לגמרי. כנראה החלוקה של התעתוק זזה בשורה 3.\nבשאר העמוד השורות מזוהות ומסודרות נכון.",
                "actions": [{"action": "realign", "label": "שבץ מחדש את התעתוק", "lines": [3, 4, 5], "why": "אחרי שיבוץ מחדש כל שורה תקבל את הטקסט שלה לפי מה שהמודל קרא."},
                            {"action": "check_by_hand", "label": "לבדוק בעין ולתקן ידנית", "lines": [5], "why": "אם גם אחרי השיבוץ השורה לא מתאימה."}],
                "usd": 0.086, "month_usd": 0.506, "cap_usd": 10.0}}
            return self.send(200, {"job_id": "fc-asst"})
        if self.path == "/v1/calibrate-all":
            b = json.loads(raw or b"{}")
            rows = [{"slug": "demo", "name": "כתב יד לבדיקה", "approved_train_lines": 120, "last_trained_lines": 60, "new_lines": 60,
                     "will_train": True, "why_not": None, "estimated_usd": 0.07, "estimated_seconds": 400},
                    {"slug": "ms-b", "name": "אגרות 1", "approved_train_lines": 48, "last_trained_lines": 40, "new_lines": 8,
                     "will_train": False, "why_not": "few_new", "estimated_usd": 0.05, "estimated_seconds": 300},
                    {"slug": "ms-c", "name": "מסמך", "approved_train_lines": 0, "last_trained_lines": 0, "new_lines": 0,
                     "will_train": False, "why_not": "few_lines", "estimated_usd": 0.04, "estimated_seconds": 280}]
            print("CALALL", b, flush=True)
            return self.send(200, {"manuscripts": rows, "chosen": 1, "estimated_usd": 0.07, "estimated_minutes": 7,
                                   "started": [] if b.get("dry_run", True) is not False else ["demo"]})
        if self.path == "/v1/manuscripts/demo/pages/1/sideways":
            import time
            # Two lines written down the right margin.
            for k in range(2):
                x = 1540 - k * 30
                PAGE["lines"].append({"id": f"l_0000000a{k:04x}", "order": len(PAGE["lines"]), "region": "margin",
                    "baseline": [[x, 60], [x, 840]], "boundary": [[x - 24, 60], [x + 4, 60], [x + 4, 840], [x - 24, 840]],
                    "text": f"כתב לרוחב שורה {k + 1}", "words": [], "engine_text": f"כתב לרוחב שורה {k + 1}", "llm": None,
                    "source": "engine", "status": "pending", "model_version": "x"})
            PAGE["revision"] += 1
            JOBS["fc-side"] = {"t": time.time(), "result": {"status": "ok", "report": {"added": 2, "specks_removed": 5, "areas": [{}]}, "revision": PAGE["revision"]}}
            return self.send(200, {"job_id": "fc-side"})
        if self.path == "/v1/manuscripts":
            return self.send(200, {"slug": "ms-new"})
        m = re.match(r"^/v1/manuscripts/(?:ms-new|demo)/pages/(\d+)/recognize$", self.path)
        if m:
            import time
            JOBS[f"fc-r{m.group(1)}"] = {"t": time.time(), "result": {"summary": {"lines": 30}}}
            return self.send(200, {"job_id": f"fc-r{m.group(1)}"})
        if self.path == "/v1/auth/verify":
            b = json.loads(raw); u = USERS.get(b["username"])
            ok = u and usr.check_password(b["password"].strip(), u["password_hash"])
            return self.send(200, usr.public(u)) if ok else self.send(401, {"detail": "wrong"})
        if self.path == "/v1/invites":
            b = json.loads(raw); token, i = inv_mod.new_invite(b.get("role", "editor"), self.who(), int(b.get("days", 7)), b.get("note", ""))
            INVITES.append(i); return self.send(200, {"token": token, "invite": inv_mod.public(i)})
        if self.path == "/v1/invites/check":
            i = inv_mod.find(INVITES, json.loads(raw).get("token", ""))
            if not i or inv_mod.state(i) != "open": return self.send(410, {"detail": "x"})
            return self.send(200, {"role": i["role"], "expires_at": i["expires_at"], "note": i["note"]})
        if self.path == "/v1/invites/redeem":
            b = json.loads(raw); i = inv_mod.find(INVITES, b.get("token", ""))
            if not i or inv_mod.state(i) != "open": return self.send(410, {"detail": "הקישור כבר לא בתוקף. בקש קישור חדש."})
            name = b["username"].strip().lower()
            prob = usr.validate_new(name, b.get("display_name", ""), b.get("password", ""), i["role"])
            if prob: return self.send(422, {"detail": prob})
            if name in USERS: return self.send(409, {"detail": "שם המשתמש תפוס. בחר שם אחר."})
            USERS[name] = usr.new_user(name, b["display_name"], b["password"], i["role"], "invite")
            i["used_by"], i["used_at"] = name, usr.now_iso()
            return self.send(200, usr.public(USERS[name]))
        m = re.match(r"^/v1/manuscripts/demo/pages/1/lines/(l_[0-9a-f]{12})/box$", self.path)
        if m:
            import time
            body = json.loads(raw)
            if "baseline" in body:
                bl = [[int(v) for v in p] for p in body["baseline"]]
                q = [[x, y - 60] for x, y in bl] + [[x, y + 10] for x, y in reversed(bl)]
            elif "polygon" in body: q = [[int(v) for v in p] for p in body["polygon"]]
            elif "quad" in body: q = [[int(v) for v in p] for p in body["quad"]]
            else: x0, y0, x1, y1 = body["box"]; q = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
            l = next(x for x in PAGE["lines"] if x["id"] == m.group(1))
            if body["revision"] != PAGE["revision"]:
                JOBS["fc-mock"] = {"t": time.time(), "result": {"status": "conflict", "revision": PAGE["revision"]}}
            else:
                l["boundary"] = q
                l["engine_text"] = "דרוש לחג הסוכות"; PAGE["revision"] += 1
                JOBS["fc-mock"] = {"t": time.time(), "result": {"status": "ok", "revision": PAGE["revision"], "line": l}}
            self.server.last_box = body.get("box") or body.get("quad") or body.get("polygon") or body.get("baseline"); print("BOX", json.dumps(body)[:300], "npoly", len(body.get("polygon") or []), flush=True)
            return self.send(200, {"job_id": "fc-mock"})
        if self.path.startswith("/v1/manuscripts/demo/calibrate"):
            import time
            TRAIN["t"] = time.time(); return self.send(200, {"job_id": "fc-train1"})
        if self.path.startswith("/v1/manuscripts/demo/transcription?") or self.path == "/v1/manuscripts/demo/transcription":
            import copy, urllib.parse
            from maatik_engine import transcription as tr
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            skip = frozenset(int(i) for i in (q.get("skip", [""])[0]).split(",") if i)
            if q.get("from_last", ["false"])[0] == "true":
                raw = open("/tmp/claude-0/-home-user-maatik/6543b106-68e1-534d-98c6-297bf0ac053e/scratchpad/mock/sample.docx", "rb").read()
                print("FROM_LAST", flush=True)
            text = tr.read_file(raw, q.get("filename", ["t.docx"])[0])
            rep = tr.apply([(1, copy.deepcopy(PAGE))], text, file_name="t.docx", skip=skip, marks=MS.get("transcription_marks"))
            rep["dry_run"] = q.get("dry_run", ["true"])[0] == "true"
            print("IMPORT skip", sorted(skip), "dry", rep["dry_run"], flush=True)
            return self.send(200, rep)
        if self.path == "/v1/manuscripts/demo/transcription-marks":
            b = json.loads(raw); marks = dict(MS.get("transcription_marks") or {})
            if b.get("page") is None: marks.pop(b["which"], None)
            else: marks[b["which"]] = {"page": b["page"], "line": b["line"]}
            MS["transcription_marks"] = marks; print("MARK", json.dumps(marks), flush=True)
            return self.send(200, {"transcription_marks": marks})
        if self.path == "/v1/manuscripts/demo/pages/order-from-transcription":
            dry = json.loads(raw).get("dry_run", True) is not False
            print("ORDER dry", dry, flush=True)
            if not dry: MS["numbering"] = MS.get("numbering", 0) + 1
            return self.send(200, {"order": [3, 1, 2], "map": {"3": 1, "1": 2, "2": 3}, "not_found": [2], "dry_run": dry})
        if re.fullmatch(r"/v1/manuscripts/demo/pages/1/transcription", self.path):
            from maatik_engine import transcription as tr
            body = json.loads(raw)
            if body.get("revision") != PAGE["revision"]: return self.send(409, {"detail": {"message": "changed"}})
            print("PASTE", len(body["text"]), flush=True)
            info = tr.apply_page(PAGE, body["text"]); PAGE["revision"] += 1
            return self.send(200, {**info, "page": 1, "page_json": PAGE})
        if re.fullmatch(r"/v1/manuscripts/demo/pages/1/realign", self.path):
            if json.loads(raw).get("revision") != PAGE["revision"]: return self.send(409, {"detail": {"message": "changed"}})
            seq = ["א" * 5, "ב" * 5, "ג" * 5, "ד" * 5, "ה" * 5]
            for i, l in enumerate(sorted(PAGE["lines"], key=lambda l: l["order"])): l["text"] = seq[i]; l["status"] = "approved" if i < 3 else "pending"
            PAGE["revision"] += 1
            return self.send(200, {"page": 1, "lines": 5, "approved": 3, "suggested": 2, "unmatched": 0, "changed": 5, "page_json": PAGE})
        if self.path == "/v1/manuscripts/demo/delete":
            if json.loads(raw).get("confirm", "").strip() != MS["name"]:
                return self.send(422, {"detail": "השם שהוקלד לא תואם את שם כתב היד"})
            self.server.deleted_ms = True
            return self.send(200, {"deleted": "demo", "pages": 3, "mb": 12.3})
        if self.path == "/v1/manuscripts/demo/pages/delete":
            nums = json.loads(raw)["pages"]
            for n in nums:
                label = PAGES.pop(n)
                DELETED.append({"page": n, "label": label, "deleted_at": "2026-12-01T18:00:00+00:00", "by": "local", "test_page": False, "lines": 4, "approved": 0})
            return self.send(200, {"deleted": nums, "missing": []})
        m = re.match(r"^/v1/manuscripts/demo/pages/(\d+)/restore$", self.path)
        if m:
            n = int(m.group(1)); d = next(x for x in DELETED if x["page"] == n); DELETED.remove(d); PAGES[n] = d["label"]
        return self.send(200, {"ok": True})
    def do_DELETE(self):
        m = re.match(r"^/v1/manuscripts/demo/pages/(\d+)$", self.path)
        n = int(m.group(1)); label = PAGES.pop(n)
        e = {"page": n, "label": label, "deleted_at": "2026-12-01T16:40:00+00:00", "by": "local", "test_page": False, "lines": 4, "approved": 0}
        DELETED.append(e); return self.send(200, e)
    def do_PUT(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if "/v1/manuscripts/ms-new/" in self.path:
            if self.path.endswith("/meta"): print("META", raw.decode(), flush=True)
            if self.path.endswith("/image"): UP.append(self.path)
            return self.send(200, {"ok": True})
        if self.path.endswith("/image"):
            import io
            try:
                from PIL import Image
                w, h = Image.open(io.BytesIO(raw)).size
            except Exception: w = h = None
            print("IMAGE", self.path, len(raw), w, h, flush=True)
            return self.send(200, {"stored": self.path, "bytes": len(raw)})
        body = json.loads(raw or b"{}")
        if self.path == "/v1/manuscripts/demo/meta":
            if "name" in body:
                n = " ".join(str(body["name"]).split())
                if not n: return self.send(422, {"detail": "השם צריך להיות בין 1 ל-200 תווים"})
                MS["name"] = n
            for k in ("script_type", "training_permission"):
                if k in body: MS[k] = body[k]
            return self.send(200, {"name": MS["name"], "script_type": MS.get("script_type"), "training_permission": MS.get("training_permission", "none")})
        if "lines" in body: PAGE.update(body); PAGE["revision"] += 1
        return self.send(200, PAGE)
ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("MOCK_PORT", 8765))), H).serve_forever()
