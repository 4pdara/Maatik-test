"""A tiny stand-in for the engine API, for screenshots of the editor and the AI review table on a
GitHub runner (no Modal, no money, no real manuscript). One synthetic page: lines drawn in a font,
what the "engine" read (with mistakes), doubt marks and a review with waiting corrections."""

import io
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image, ImageDraw, ImageFont, features

SLUG, W, H = "demo", 1600, 1100
FONT = ImageFont.truetype(sys.argv[1] if len(sys.argv) > 1 else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 46)
# (what the scan says, what the engine read)
LINES = [
    ("כי חטאנו לפני אלהינו", "כיחטאנו לפני אלהינו"),
    ("ויאמר משה אל העם", "ויאמר משח אל העם"),
    ("ביום השלישי לחדש", "ביום השלישי לחדש"),
    ("ר' יעקב בן שמואל", "ר יעקב בן שמואל"),
    ("והיה כאשר ירים ידו", "והיה כאשר ירים ידו"),
    ("שנת תקפ\"ג לפ\"ק", "שנת תקפג לפק"),
]

RAQM = features.check("raqm")  # with raqm PIL lays Hebrew out right to left itself
img = Image.new("RGB", (W, H), (236, 226, 204))
draw = ImageDraw.Draw(img)
lines = []
for i, (scan, read) in enumerate(LINES):
    y = 120 + i * 150
    x_end = W - 140
    words, x = [], x_end
    scan_words, read_words = scan.split(" "), read.split(" ")
    boxes = []
    for w in scan_words:  # right to left; PIL lays out left to right, so draw reversed
        wd = draw.textlength(w, font=FONT)
        draw.text((x - wd, y), w if RAQM else w[::-1], font=FONT, fill=(52, 40, 30))
        boxes.append([int(x - wd), y, int(wd), 60])
        x -= wd + 26
    # engine words: spread over the same span (a joined word takes two boxes)
    j = 0
    for k, w in enumerate(read_words):
        n = 2 if (i == 0 and k == 0) else 1
        bx = boxes[j:j + n]
        x0 = min(b[0] for b in bx); x1 = max(b[0] + b[2] for b in bx)
        words.append({"text": w, "confidence": 0.9, "box": [x0, y, x1 - x0, 60], "alternatives": [], "doubtful": False})
        j += n
    left = x + 26
    lines.append({
        "id": f"l{i + 1}", "order": i + 1, "region": "main",
        "baseline": [[x_end, y + 52], [left, y + 52]],
        "boundary": [[x_end + 10, y - 14], [left - 10, y - 14], [left - 10, y + 74], [x_end + 10, y + 74]],
        "text": read, "words": words, "engine_text": read, "llm": None, "source": "engine",
        "status": "approved" if i == 2 else "pending", "model_version": "v3",
    })
# A word written between the lines above line 2, kept with it (engine wrap.left_out, 16.12.2026).
_top = lines[1]["boundary"][0][1]
_wd = draw.textlength("בשורה", font=FONT) * 0.6
_small = FONT.font_variant(size=28)
draw.text((900 - _wd, _top - 34), "בשורה" if RAQM else "בשורה"[::-1], font=_small, fill=(52, 40, 30))
lines.append({"id": "lb", "order": 2.5, "region": "interlinear", "of": "l2",
              "baseline": [[906, _top - 2], [int(894 - _wd), _top - 2]],
              "boundary": [[906, _top - 38], [int(894 - _wd), _top - 38], [int(894 - _wd), _top + 2], [906, _top + 2]],
              "text": "בשורה", "words": [], "engine_text": "בשורה", "llm": None, "source": "engine",
              "status": "pending", "model_version": "v3"})
buf = io.BytesIO(); img.save(buf, "PNG"); PNG = buf.getvalue()
thumb = img.copy(); thumb.thumbnail((240, 240)); tb = io.BytesIO(); thumb.save(tb, "PNG"); THUMB = tb.getvalue()

doubt = {l["id"]: [{"s": 0.1, "level": None} for _ in l["words"]] for l in lines}
doubt["l5"][2] = {"s": 0.7, "level": "check", "alt": ["ירום"]}  # a dictionary mark, for comparison
PAGE = {"schema_version": 1, "revision": 4, "image": {"file": "0001.png", "width": W, "height": H},
        "lines": lines, "doubt": doubt, "known_words": []}
items = [
    ("l1", 1, "כיחטאנו", "כי חטאנו", "split", True, "בסריקה יש רווח בין כי לחטאנו."),
    ("l2", 2, "משח", "משה", "letter", False, "האות האחרונה בסריקה היא ה״א, לא חי״ת."),
    ("l4", 4, "ר", "ר'", "quotes", True, "אחרי הרי״ש יש גרש בסריקה."),
    ("l6", 6, "תקפג", "תקפ\"ג", "quotes", True, "בסריקה יש גרשיים לפני הגימ״ל."),
    ("l6", 6, "לפק", "לפ\"ק", "quotes", True, "בסריקה יש גרשיים לפני הקו״ף."),
]
KINDS = {"split": "הפרדת מילים מחוברות", "letter": "חילוף אות דומה", "quotes": "גרשיים או גרש"}
REVIEW = {"at": "2026-12-15T11:00:00+00:00", "by": "בדיקה", "model": "claude", "bands": 1, "errors": [], "usd": 0.14,
          "revision": 4, "lines": [{"line_no": l["order"], "id": l["id"], "text": l["text"], "engine_text": l["engine_text"],
                                     "status": l["status"]} for l in lines if l["id"] != "lb"],
          "items": [{"id": f"r{n + 1}", "line_id": lid, "line_no": no, "from": f, "to": t, "kind": k, "kind_label": KINDS[k],
                     "why": why, "mechanical": mech, "status": "suggested", "approved_line": False}
                    for n, (lid, no, f, t, k, mech, why) in enumerate(items)]}
MS = {"slug": SLUG, "name": "כתב יד לדוגמה", "active_model": "v3", "split": {"test": [], "train": [1]}, "page_labels": {}}
PAGES = [{"page": 1, "label": None, "test": False, "recognized": True, "lines": 6, "approved": 1, "revision": 4}]

ROUTES = {
    f"/v1/manuscripts/{SLUG}": MS,
    f"/v1/manuscripts/{SLUG}/pages": PAGES,
    f"/v1/manuscripts/{SLUG}/pages/1": PAGE,
    f"/v1/manuscripts/{SLUG}/pages/1/review": REVIEW,
    f"/v1/manuscripts/{SLUG}/training": {"approved_train_lines": 1, "last_trained_lines": 1, "last_version": "v3", "job": None},
    "/v1/manuscripts": [{**MS, "pages": 1, "recognized": 1, "approved_lines": 1, "lines": 6}],
}


class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(data)))
        self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0].rstrip("/")
        if path.endswith("/pages/1/image"):
            return self._send(200, PNG, "image/png")
        if path.endswith("/thumb"):
            return self._send(200, THUMB, "image/png")
        if path in ROUTES:
            return self._send(200, ROUTES[path])
        sys.stderr.write(f"mock: no route GET {path}\n")
        self._send(404, {"detail": "not in mock"})

    def do_POST(self):
        sys.stderr.write(f"mock: POST {self.path}\n")
        self._send(200, {})

    def log_message(self, *a):
        pass


ThreadingHTTPServer(("127.0.0.1", 8765), H).serve_forever()
