"""Some lines of one page of the test site, as the editor shows them, sealed for the one who asked
(the owner, 23.12.2026: "איך הוא לא זיהה את זה"): the text, the engine's first reading, which model
read each line, the engine's doubt marks still on it, the AI check's items (from, to, kind, why,
doubt, gate, status), the rules version of the check, and each line cut from the scan (JPEG).

The log is public, so nothing readable is printed: everything is encrypted to the RSA public key
given (base64 DER) with a fresh Fernet key, and printed as SEALED-BEGIN/SEALED-END base64. Read only.
"""

from __future__ import annotations

import base64
import io
import json
import os
import sys
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from copy_models import must, test  # noqa: E402


def main() -> None:
    assert os.environ.get("MODAL_ENVIRONMENT") == "maatik-test"
    slug, page, rng, pub = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
    a, b = (int(x) for x in rng.split("-"))
    d = Path(tempfile.mkdtemp())
    must(test("get", f"manuscripts/{slug}/pages/{page:04d}.json", str(d / "p.json")), "page")
    pg = json.loads((d / "p.json").read_text(encoding="utf-8"))
    rv = dd = None
    if test("get", f"manuscripts/{slug}/reviews/{page:04d}.json", str(d / "r.json")).returncode == 0:
        rv = json.loads((d / "r.json").read_text(encoding="utf-8"))
    if test("get", f"manuscripts/{slug}/pages/{page:04d}.doubt.json", str(d / "d.json")).returncode == 0:
        dd = json.loads((d / "d.json").read_text(encoding="utf-8"))
    must(test("get", f"manuscripts/{slug}/pages/{pg['image']['file']}", str(d / "img")), "image")
    m = {}
    if test("get", f"manuscripts/{slug}/manuscript.json", str(d / "m.json")).returncode == 0:
        m = json.loads((d / "m.json").read_text(encoding="utf-8"))
    img = Image.open(d / "img").convert("RGB")
    lines = sorted(pg.get("lines") or [], key=lambda l: l["order"])
    out = {"rules_of_manuscript": m.get("review_rules"), "active_model": m.get("active_model"),
           "review": {k: (rv or {}).get(k) for k in ("at", "model", "rules", "usd", "learning")} if rv else None, "lines": []}
    for i, l in enumerate(lines, 1):
        if not a <= i <= b:
            continue
        marks = ((dd or {}).get("lines") or {}).get(l["id"])
        crop = None
        pts = l.get("boundary") or l.get("baseline") or []
        if pts:
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            box = (max(0, min(xs) - 10), max(0, min(ys) - 10), min(img.width, max(xs) + 10), min(img.height, max(ys) + 10))
            buf = io.BytesIO()
            img.crop(box).save(buf, "JPEG", quality=80)
            crop = base64.b64encode(buf.getvalue()).decode()
        out["lines"].append({
            "no": i, "status": l.get("status"), "text": l.get("text"), "engine_text": l.get("engine_text"),
            "model_version": l.get("model_version"), "source": l.get("source"),
            "engine_marks": [{"w": w.get("text"), "level": (mk or {}).get("level"), "alt": (mk or {}).get("alt")}
                             for w, mk in zip([w for w in l.get("words") or [] if w.get("text", "").strip()], (marks or {}).get("marks") or [])
                             if (mk or {}).get("level")] if marks and marks.get("engine_text") == l.get("engine_text") else [],
            "items": [{k: it.get(k) for k in ("from", "to", "kind", "kind_label", "why", "doubt", "gate", "status", "mechanical", "preticked")}
                      for it in (rv or {}).get("items") or [] if it.get("line_id") == l["id"]],
            "crop": crop})
    data = json.dumps(out, ensure_ascii=False).encode()
    fk = Fernet.generate_key()
    key = serialization.load_der_public_key(base64.b64decode(pub))
    sealed_key = key.encrypt(fk, padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
    print("SEALED-BEGIN")
    print(base64.b64encode(sealed_key).decode())
    print(Fernet(fk).encrypt(data).decode())
    print("SEALED-END")
    print(json.dumps({"lines": len(out["lines"]), "bytes": len(data)}))


if __name__ == "__main__":
    main()
