"""The engine's HTTP API (modal_app.api) on a temporary data folder, without Modal: the routes that
only read and write files (no recognition, training or Claude). Written before splitting
modal_app.py (16.12.2026), so the split can be checked against it. Skipped when modal or fastapi
is not installed."""

import io
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

modal = pytest.importorskip("modal")
pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

TOKEN = "test-token-123"


class _Volume:
    def reload(self):
        pass

    def commit(self):
        pass


def _jpeg(w=400, h=300):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "JPEG")
    return buf.getvalue()


def _line(i, text, status="pending"):
    y = 40 + i * 60
    return {"id": f"l_{i:012x}", "order": i, "region": "main",
            "baseline": [[380, y + 40], [20, y + 40]], "boundary": [[20, y], [380, y], [380, y + 50], [20, y + 50]],
            "text": text, "words": [], "engine_text": text, "llm": None, "source": "engine",
            "status": status, "model_version": "ppocrv6-small"}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    import modal_app as m
    from maatik_engine import users as usr

    data = tmp_path / "data"
    data.mkdir()
    for name, value in {"DATA": data, "SHARED": data / "models", "LEXICON": data / "lexicon" / "sefaria-forms.tsv.gz",
                        "USER_WORDS": data / "lexicon" / "user-words.json",
                        "ASSISTANT_USAGE": data / "assistant" / "usage.jsonl",
                        "WRITER_INDEX": data / "models" / "writers" / "index.json"}.items():
        monkeypatch.setattr(m, name, value)
    monkeypatch.setattr(m, "volume", _Volume())
    monkeypatch.setenv("MAATIK_API_TOKEN", TOKEN)
    users = [usr.new_user("owner", "בעל השירות", "secret-password-1", "admin", None),
             usr.new_user("moti", "מגיה", "secret-password-2", "editor", "owner")]
    (data / "users.json").write_text(json.dumps(users, ensure_ascii=False), encoding="utf-8")
    raw = getattr(m.api, "_raw_f_", None) or m.api.info.raw_f
    c = TestClient(raw())
    c.headers["Authorization"] = f"Bearer {TOKEN}"
    c.data = data
    return c


def _seed(c):
    r = c.post("/v1/manuscripts", json={"name": "כתב יד לבדיקה"}, headers={"x-maatik-user": "owner"})
    assert r.status_code == 200, r.text
    slug = r.json()["slug"]
    assert c.put(f"/v1/manuscripts/{slug}/pages/1/image", content=_jpeg()).status_code == 200
    page = {"schema_version": 1, "revision": 1, "image": {"file": "0001.jpg", "width": 400, "height": 300},
            "lines": [_line(0, "שלום עליכם", "approved"), _line(1, "ועל כל ישראל"), _line(2, "אמן")]}
    (c.data / "manuscripts" / slug / "pages" / "0001.json").write_text(json.dumps(page, ensure_ascii=False), encoding="utf-8")
    return slug


def test_auth_and_health(client):
    assert client.get("/v1/health").status_code == 200
    assert client.get("/v1/health", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_read_routes(client):
    slug = _seed(client)
    ok = [
        "/v1/manuscripts", f"/v1/manuscripts/{slug}", f"/v1/manuscripts/{slug}/pages",
        f"/v1/manuscripts/{slug}/pages/1", f"/v1/manuscripts/{slug}/pages/1/image",
        f"/v1/manuscripts/{slug}/training", f"/v1/manuscripts/{slug}/export.txt",
        f"/v1/manuscripts/{slug}/export.docx", f"/v1/manuscripts/{slug}/search?q=ישראל",
        f"/v1/manuscripts/{slug}/doubt-stats", f"/v1/manuscripts/{slug}/models", "/v1/users", "/v1/stats",
        "/v1/shared-models", "/v1/dictionary", "/v1/storage",
    ]
    for path in ok:
        r = client.get(path, headers={"x-maatik-user": "owner"})
        assert r.status_code == 200, (path, r.status_code, r.text[:200])
    assert "ועל כל ישראל" in client.get(f"/v1/manuscripts/{slug}/export.txt").text
    hits = client.get(f"/v1/manuscripts/{slug}/search?q=ישראל").json()
    assert json.dumps(hits, ensure_ascii=False).count("ישראל") >= 1
    assert client.get(f"/v1/manuscripts/{slug}/pages/2").status_code == 404
    assert client.get("/v1/manuscripts/BAD/pages/1").status_code in (400, 404, 422)


def test_home_page_asks_once(client):
    """?progress=true gives what the page lists say, also after a save and a deleted page."""
    slug = _seed(client)
    url = "/v1/manuscripts?progress=true"
    assert "progress" not in client.get("/v1/manuscripts").json()[0]
    assert client.get(url).json()[0]["progress"] == {"first": 1, "lines": 3, "approved": 1, "recognized": 1, "off_pages": []}
    pg = client.get(f"/v1/manuscripts/{slug}/pages/1").json()
    for l in pg["lines"]:
        l["status"] = "approved"
    assert client.put(f"/v1/manuscripts/{slug}/pages/1", json=pg, headers={"x-maatik-user": "owner"}).status_code == 200
    assert client.get(url).json()[0]["progress"]["approved"] == 3
    row = client.get(f"/v1/manuscripts/{slug}/pages").json()[0]
    assert (row["page"], row["approved"], row["revision"], row["test"], row["label"]) == (1, 3, 2, False, None)
    assert client.delete(f"/v1/manuscripts/{slug}/pages/1", headers={"x-maatik-user": "owner"}).status_code == 200
    assert client.get(url).json()[0]["progress"]["first"] is None


def test_home_page_sort_times(client):
    """The home page sorts by when a manuscript was added and when it last changed (23.12.2026):
    both are in the list with progress; a page saved later makes it newer than its record."""
    import os
    from datetime import datetime

    import modal_app as m

    slug = _seed(client)
    url = "/v1/manuscripts?progress=true"
    row = client.get(url).json()[0]
    assert datetime.fromisoformat(row["created_at"])
    assert "updated_at" not in client.get("/v1/manuscripts").json()[0]
    first = datetime.fromisoformat(row["updated_at"])
    # Make every file old, then the page newer than the record (the index keeps settled pages only).
    ms = m.DATA / "manuscripts" / slug
    for f in [ms / "manuscript.json", *(ms / "pages").glob("*")]:
        os.utime(f, (1_000_000_000, 1_000_000_000))
    os.utime(ms / "pages" / "0001.json", (1_700_000_000, 1_700_000_000))
    row = client.get(url).json()[0]
    assert datetime.fromisoformat(row["updated_at"]).timestamp() == 1_700_000_000
    assert datetime.fromisoformat(row["updated_at"]) < first


def test_lighter_copy_of_a_scan(client):
    """size=read: smaller, the same proportions, made once, moved with the page; the scan stays."""
    from PIL import Image

    import modal_app as m

    slug = _seed(client)
    scan = m._page_dir(slug) / "0001.jpg"
    Image.effect_noise((3000, 4200), 60).convert("RGB").save(scan, "JPEG", quality=90)
    before = scan.read_bytes()
    url = f"/v1/manuscripts/{slug}/pages/1/image"
    r = client.get(url + "?size=read")
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    with Image.open(io.BytesIO(r.content)) as im:
        assert im.size == (1429, 2000)
    assert len(r.content) < len(before) / 2
    copy = m._page_dir(slug) / "0001.read.webp"
    made = copy.stat().st_mtime_ns
    assert client.get(url + "?size=read").content == r.content and copy.stat().st_mtime_ns == made
    assert client.get(url).content == before == scan.read_bytes()
    from maatik_engine.pagestore import page_files

    assert copy in page_files(m._ms_dir(slug), 1)
    assert [p["page"] for p in client.get(f"/v1/manuscripts/{slug}/pages").json()] == [1]
    copy.unlink()
    scan.write_bytes(b"\xff\xd8 broken")  # no copy can be made: the scan itself is the answer
    assert client.get(url + "?size=read").content == scan.read_bytes()


def test_slow_guess_does_not_hold_the_page_back(client, monkeypatch):
    """The writer's guess waits for another machine; the page's text comes meanwhile."""
    import threading
    import time

    import modal_app as m

    slug = _seed(client)
    asked, let_go = threading.Event(), threading.Event()

    class Guess:
        @staticmethod
        def remote(slug, page):
            asked.set()
            let_go.wait(10)
            return {"writer": None}

    monkeypatch.setattr(m, "writer_guess", Guess)
    with client:  # one event loop for both requests, as in the container
        t = threading.Thread(target=lambda: client.get(f"/v1/manuscripts/{slug}/pages/1/writer-guess?ask=true"))
        t.start()
        assert asked.wait(5)
        t0 = time.monotonic()
        got = []
        t2 = threading.Thread(target=lambda: got.append(client.get(f"/v1/manuscripts/{slug}/pages/1").status_code))
        t2.start()
        t2.join(3)
        took = time.monotonic() - t0
        let_go.set()
        t.join(5)
        t2.join(5)
    assert got == [200] and took < 2


def test_writer_is_guessed_once(client, monkeypatch):
    """Asked again only when the known writers or the page's lines changed, not its text."""
    import json

    import modal_app as m

    slug = _seed(client)
    m.WRITER_INDEX.parent.mkdir(parents=True, exist_ok=True)
    m.WRITER_INDEX.write_text('{"pages": [1]}')
    guesses = []

    def guess(slug, page):
        guesses.append(page)
        return {"writer": f"w{len(guesses)}"}

    monkeypatch.setattr(m, "_guess_writer", guess)
    body = getattr(m.writer_guess, "_raw_f_", None) or m.writer_guess.info.raw_f
    monkeypatch.setattr(m, "writer_guess", type("G", (), {"remote": staticmethod(body)}))
    url = f"/v1/manuscripts/{slug}/pages/1/writer-guess"
    ask = lambda: client.get(url + "?ask=true").json()["writer"]
    opened = client.get(url)  # opening a page never guesses
    assert (opened.status_code, opened.json(), guesses) == (200, None, [])
    assert [ask(), ask()] == ["w1", "w1"]
    f = m._page_dir(slug) / "0001.json"
    pg = json.loads(f.read_text(encoding="utf-8"))
    pg["lines"][0]["text"] += " x"
    f.write_text(json.dumps(pg), encoding="utf-8")
    assert ask() == "w1"
    pg["lines"][0]["baseline"] = [[5, 5], [1, 5]]
    f.write_text(json.dumps(pg), encoding="utf-8")
    assert client.get(url).json()["writer"] == "w1"  # opening shows the last guess
    assert ask() == "w2"
    m.WRITER_INDEX.write_text('{"pages": [1, 2]}')
    assert [ask(), ask()] == ["w3", "w3"]


def test_reading_a_page_guesses_its_writer_once(client, monkeypatch):
    import json

    import modal_app as m

    slug = _seed(client)
    started = []
    monkeypatch.setattr(m, "writer_guess", type("G", (), {"spawn": staticmethod(lambda s, p: started.append(p))}))
    m._guess_writer_once(slug, 1)  # no known writers yet
    m.WRITER_INDEX.parent.mkdir(parents=True, exist_ok=True)
    m.WRITER_INDEX.write_text('{"pages": [1]}')
    assert started == []
    m._guess_writer_once(slug, 1)
    assert started == [1]
    f = m._writer_guess_file(slug, 1)
    f.parent.mkdir(parents=True)
    f.write_text('{"key": "old", "guess": {"writer": null}}')
    m._guess_writer_once(slug, 1)  # read again: guessed already
    f.unlink()
    mf = m._ms_dir(slug) / "manuscript.json"
    mf.write_text(json.dumps({**json.loads(mf.read_text(encoding="utf-8")), "page_writers": {"1": "x"}}), encoding="utf-8")
    m._guess_writer_once(slug, 1)  # its writer is known
    assert started == [1]


def test_training_counts_approved_lines_with_text(client):
    import modal_app as m

    slug = _seed(client)
    assert client.get(f"/v1/manuscripts/{slug}/training").json()["approved_train_lines"] == 1 == m._approved_train_lines(slug)


def test_models_screen_counts_as_training_does_and_reads_a_page_once(client, monkeypatch):
    import modal_app as m
    from maatik_engine import shared, train_lines

    slug = _seed(client)
    mf, pf = m._ms_dir(slug) / "manuscript.json", m._page_dir(slug) / "0001.json"
    mf.write_text(json.dumps({**json.loads(mf.read_text(encoding="utf-8")), "training_permission": "owner"}), encoding="utf-8")
    page = json.loads(pf.read_text(encoding="utf-8"))
    for l in page["lines"]:
        l.update(text="ועל כל ישראל", status="approved")
    page["lines"][0]["text"] = "(...)"  # approved, but nothing in it to learn from
    pf.write_text(json.dumps(page, ensure_ascii=False), encoding="utf-8")
    os.utime(pf, (1_700_000_000, 1_700_000_000))

    def exact():
        return sum(len(tp["lines"]) for *_, tp, _ in shared.collect(m.DATA / "manuscripts", [slug], skip_test_pages=True))

    read = []
    real = train_lines.training_page
    monkeypatch.setattr(train_lines, "training_page", lambda p: read.append(1) or real(p))

    def shown():
        r = client.get("/v1/shared-models")
        assert r.status_code == 200, r.text
        return next(l for l in r.json()["layers"] if l["layer"] == "general")["estimate_all"]

    assert exact() == len(page["lines"]) - 1 == m._approved_train_lines(slug) - 1  # not the approved lines
    assert shown() == shared.estimate(exact(), 6)
    assert shown() == shared.estimate(exact(), 6) and len(read) == 1  # the second time: ready
    page["lines"][1]["status"] = "pending"
    pf.write_text(json.dumps(page, ensure_ascii=False), encoding="utf-8")
    os.utime(pf, (1_700_000_100, 1_700_000_100))
    assert shown() == shared.estimate(exact(), 6) and len(read) == 2  # changed: read again
    # A test page is never counted.
    mf.write_text(json.dumps({**json.loads(mf.read_text(encoding="utf-8")), "split": {"test": [1], "train": []}}), encoding="utf-8")
    assert shown() == shared.estimate(0, 6) == shared.estimate(exact(), 6)


OPENED: list[str] | None = None  # the files opened while a request is looked at


def _note_open(event, args):
    if OPENED is not None and event == "open":
        OPENED.append(str(args[0]))


sys.addaudithook(_note_open)


def test_no_screen_reads_many_files_again_at_every_visit(client):
    """The API answers one request at a time, so a screen that reads the library's pages, or the
    hundreds of small log files, holds everyone for up to a minute (the models screen and the
    statistics, 23.12.2026). What is counted from pages comes from an index (page_index.py,
    train_lines.py), what the logs say from kept_files.py. A new request of a screen belongs in this list."""
    import modal_app as m

    global OPENED
    slug = _seed(client)
    mf, d = m._ms_dir(slug) / "manuscript.json", m._page_dir(slug)
    mf.write_text(json.dumps({**json.loads(mf.read_text(encoding="utf-8")), "training_permission": "owner"}), encoding="utf-8")
    page = json.loads((d / "0001.json").read_text(encoding="utf-8"))
    page["lines"][0].update(text="ועל כל ישראל", status="approved")
    for n in range(1, 13):
        (d / f"{n:04d}.jpg").write_bytes((d / "0001.jpg").read_bytes())
        f = d / f"{n:04d}.json"
        f.write_text(json.dumps({**page, "page": n}, ensure_ascii=False), encoding="utf-8")
        os.utime(f, (1_700_000_000 + n, 1_700_000_000 + n))
    who = {"x-maatik-user": "owner"}
    u = f"/v1/manuscripts/{slug}"
    # The logs: a file for each start of the API, and for each run.
    from maatik_engine import runlog
    old = time.time() - 2 * 86400
    at = datetime.fromtimestamp(old, timezone.utc).isoformat(timespec="seconds")
    logs = []
    for i in range(40):
        f = m.DATA / "activity" / at[:7] / f"ta-{i}.jsonl"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"ts": at[:14] + f"{i:02d}:00+00:00", "user": "moti", "kind": "active", "slug": slug}) + "\n", encoding="utf-8")
        logs += [f, runlog.write(m.ASSISTANT_USAGE, {"kind": "assistant", "at": at, "by": "owner", "slug": slug, "usd": 0.01}),
                 runlog.write(m._ms_dir("other") / "runs.jsonl", {"kind": "doubt", "status": "ok", "estimated_usd": 0.02, "summary": {"pages": [1]}})]
        v = m._ms_dir(slug) / "models" / f"v{i + 1}" / "metrics.json"
        v.parent.mkdir(parents=True)
        v.write_text(json.dumps({"version": f"v{i + 1}", "created_at": at, "promoted": False, "started_by": "moti", "train_lines": 1}), encoding="utf-8")
        logs.append(v)
    (m._ms_dir("other") / "runs.jsonl").write_text("", encoding="utf-8")
    for f in logs:
        os.utime(f, (old, old))
    screens = ["/v1/manuscripts?progress=true", "/v1/manuscripts", "/v1/shared-models", "/v1/stats?days=30",
               "/v1/assistant/usage?days=30", "/v1/users", "/v1/users/owner", "/v1/invites", "/v1/dictionary",
               u, f"{u}/pages", f"{u}/training", f"{u}/models", f"{u}/doubt/estimate"]
    asks = [(p, lambda p=p: client.get(p, headers=who)) for p in screens]
    asks.append(("improve all the models", lambda: client.post("/v1/calibrate-all", json={"dry_run": True}, headers=who)))
    for what, ask in asks:
        first = ask()
        assert first.status_code == 200, (what, first.text)
        OPENED = []
        again = ask()
        read, OPENED = [f for f in OPENED if re.search(r"/pages/[0-9]{4}\.json$|/activity/|/runs\.d/|usage\.d/", f)
                        or ("/metrics.json" in f and what.startswith("/v1/stats"))], None
        assert again.status_code == 200 and again.json() == first.json(), what
        assert not read, (what, len(read))
    s = {x["user"]: x for x in client.get("/v1/stats?days=30", headers=who).json()["users"]}["moti"]
    assert s["active_minutes"] == 40 and len(s["trainings"]) == 40
    assert client.get("/v1/assistant/usage?days=30", headers=who).json()["period"]["requests"] == 40
    assert client.get(f"{u}/doubt/estimate", headers=who).json()["based_on_pages"] == 40
    # The next start of the API takes them from the kept files, and sees a new minute of work.
    raw = getattr(m.api, "_raw_f_", None) or m.api.info.raw_f
    again = TestClient(raw())
    again.headers.update(client.headers)
    f = m.DATA / "activity" / at[:7] / "ta-new.jsonl"
    f.write_text(json.dumps({"ts": at[:14] + "50:00+00:00", "user": "moti", "kind": "active", "slug": slug}) + "\n", encoding="utf-8")
    OPENED = []
    s = {x["user"]: x for x in again.get("/v1/stats?days=30", headers=who).json()["users"]}["moti"]
    read, OPENED = [x for x in OPENED if "/activity/" in x or "metrics.json" in x], None
    assert s["active_minutes"] == 41
    # local.jsonl is this API's own log, written a moment ago: such a file is never kept on disk.
    assert {Path(x).name for x in read} == {"local.jsonl", "ta-new.jsonl"}
    row = next(r for r in client.post("/v1/calibrate-all", json={}, headers=who).json()["manuscripts"] if r["slug"] == slug)
    assert row["approved_train_lines"] == m._approved_train_lines(slug) == 12


def test_save_page_and_conflict(client):
    slug = _seed(client)
    page = client.get(f"/v1/manuscripts/{slug}/pages/1").json()
    page["lines"][1]["text"] = "ועל כל ישראל אמן"
    page["lines"][1]["status"] = "approved"
    r = client.put(f"/v1/manuscripts/{slug}/pages/1", json=page, headers={"x-maatik-user": "moti"})
    assert r.status_code == 200, r.text
    saved = client.get(f"/v1/manuscripts/{slug}/pages/1").json()
    assert saved["revision"] == page["revision"] + 1
    assert saved["lines"][1]["text"] == "ועל כל ישראל אמן" and saved["lines"][1]["status"] == "approved"
    # an old revision is refused (no lost updates)
    assert client.put(f"/v1/manuscripts/{slug}/pages/1", json=page).status_code == 409


def test_erased_and_hole_marks_are_kept_on_save_and_exported(client):
    slug = _seed(client)
    page = client.get(f"/v1/manuscripts/{slug}/pages/1").json()
    page["lines"][1]["marks"] = [{"kind": "erased", "start": 4, "end": 6, "t": "כל", "box": [10, 20, 30, 40]},
                                 {"kind": "hole", "start": 12, "end": 12, "t": ""},
                                 {"kind": "bogus", "start": 0, "end": 1}]
    r = client.put(f"/v1/manuscripts/{slug}/pages/1", json=page, headers={"x-maatik-user": "moti"})
    assert r.status_code == 200, r.text
    saved = client.get(f"/v1/manuscripts/{slug}/pages/1").json()
    assert [(m["kind"], m["start"], m["end"]) for m in saved["lines"][1]["marks"]] == [("erased", 4, 6), ("hole", 12, 12)]
    assert saved["lines"][1]["marks"][0]["box"] == [10, 20, 30, 40]
    assert "marks" not in saved["lines"][0]
    assert "ועל [מחוק: כל] ישראל[חור]" in client.get(f"/v1/manuscripts/{slug}/export.txt").text
    # Taking the marks off (no field) removes them.
    saved["lines"][1].pop("marks")
    assert client.put(f"/v1/manuscripts/{slug}/pages/1", json=saved, headers={"x-maatik-user": "moti"}).status_code == 200
    assert "marks" not in client.get(f"/v1/manuscripts/{slug}/pages/1").json()["lines"][1]


def test_export_per_page_and_model_reading(client):
    import io
    import zipfile

    slug = _seed(client)
    # Seed a second page and edit+approve page 1 so current text differs from engine_text.
    p1_path = client.data / "manuscripts" / slug / "pages" / "0001.json"
    p2_path = client.data / "manuscripts" / slug / "pages" / "0002.json"
    p2 = json.loads(p1_path.read_text(encoding="utf-8"))
    p2["page"] = 2
    p2["lines"][0]["text"] = "עמוד שני טקסט"
    p2["lines"][0]["engine_text"] = "עמוד שני מודל"
    p2_path.write_text(json.dumps(p2, ensure_ascii=False), encoding="utf-8")

    page1 = client.get(f"/v1/manuscripts/{slug}/pages/1").json()
    page1["lines"][1]["text"] = "טקסט שאושר על ידי המגיה"
    page1["lines"][1]["status"] = "approved"
    assert client.put(f"/v1/manuscripts/{slug}/pages/1", json=page1, headers={"x-maatik-user": "moti"}).status_code == 200

    # Single-page text export (page 2 only)
    r_p2 = client.get(f"/v1/manuscripts/{slug}/export.txt?pages=2")
    assert r_p2.status_code == 200
    assert "עמוד 2" in r_p2.text and "עמוד שני טקסט" in r_p2.text
    assert "עמוד 1" not in r_p2.text

    # Model-reading text export keeps original OCR even on approved edited lines
    r_mod = client.get(f"/v1/manuscripts/{slug}/export.txt?pages=1&source=model")
    assert r_mod.status_code == 200
    assert "ועל כל ישראל" in r_mod.text
    assert "טקסט שאושר" not in r_mod.text

    # Per-page ZIP export (txt & docx)
    r_zip = client.get(f"/v1/manuscripts/{slug}/export.zip?kind=txt&source=model")
    assert r_zip.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(r_zip.content))
    assert sorted(zf.namelist()) == ["0001.txt", "0002.txt"]
    assert "ועל כל ישראל" in zf.read("0001.txt").decode("utf-8")
    assert "עמוד שני מודל" in zf.read("0002.txt").decode("utf-8")

    r_zip_docx = client.get(f"/v1/manuscripts/{slug}/export.zip?kind=docx&pages=1-2")
    assert r_zip_docx.status_code == 200
    zfd = zipfile.ZipFile(io.BytesIO(r_zip_docx.content))
    assert sorted(zfd.namelist()) == ["0001.docx", "0002.docx"]

    # Bad page spec / source rejected cleanly
    assert client.get(f"/v1/manuscripts/{slug}/export.txt?pages=abc").status_code == 400
    assert client.get(f"/v1/manuscripts/{slug}/export.txt?pages=99").status_code == 404
    assert client.get(f"/v1/manuscripts/{slug}/export.txt?source=bad").status_code == 400


def test_manuscript_ai_review_estimate_and_batch(client, monkeypatch):
    import modal_app as M

    slug = _seed(client)
    # Seed a second page that is already fully approved, and mark page 1 with a logged review cost.
    p1_path = client.data / "manuscripts" / slug / "pages" / "0001.json"
    p2_path = client.data / "manuscripts" / slug / "pages" / "0002.json"
    p2 = json.loads(p1_path.read_text(encoding="utf-8"))
    p2["page"] = 2
    for l in p2["lines"]:
        l["status"] = "approved"
    p2_path.write_text(json.dumps(p2, ensure_ascii=False), encoding="utf-8")

    # An old Claude review is not the current model: the estimate falls back to the experiment.
    from maatik_engine import runlog
    runlog.write(M.ASSISTANT_USAGE, {
        "at": "2026-12-16T10:00:00+00:00", "kind": "review", "slug": slug, "page": 1,
        "usd": 0.90, "seconds": 30.0, "model": "claude-opus-5-5", "error": None,
    })
    old = client.get(f"/v1/manuscripts/{slug}/review/estimate?scope=unreviewed", headers={"x-maatik-user": "owner"}).json()
    assert old["basis"] == "experiment" and old["usd_per_page"] == M.REVIEW_EXPERIMENT_USD_PER_PAGE
    assert old["based_on_pages"] == 0 and old["minutes"] is None

    # A review with the current model gives a real per-page USD average.
    runlog.write(M.ASSISTANT_USAGE, {
        "at": "2026-12-16T10:00:00+00:00", "kind": "review", "slug": slug, "page": 1,
        "usd": 0.15, "seconds": 30.0, "model": M.REVIEW_MODEL, "error": None,
    })

    # Editor (non-admin) is refused on whole-manuscript costly review endpoints.
    assert client.get(f"/v1/manuscripts/{slug}/review/estimate", headers={"x-maatik-user": "moti"}).status_code == 403
    assert client.post(f"/v1/manuscripts/{slug}/review", json={"scope": "unreviewed"}, headers={"x-maatik-user": "moti"}).status_code == 403

    # Admin sees exact counts and cost estimate (page 1 unreviewed, page 2 approved).
    r_est = client.get(f"/v1/manuscripts/{slug}/review/estimate?scope=unreviewed", headers={"x-maatik-user": "owner"})
    assert r_est.status_code == 200, r_est.text
    est = r_est.json()
    assert est["pages"] == [1]
    assert est["counts"]["total"] == 2 and est["counts"]["already_approved"] == 1 and est["counts"]["unreviewed"] == 1
    assert est["usd_per_page"] == 0.15 and est["usd"] == 0.15 and est["basis"] == "this manuscript"

    r_all = client.get(f"/v1/manuscripts/{slug}/review/estimate?scope=all", headers={"x-maatik-user": "owner"})
    assert r_all.status_code == 200 and r_all.json()["pages"] == [1, 2] and r_all.json()["usd"] == 0.30

    # Starting batch spawns review_all (stubbed) and writes batch.json status.
    spawned = []
    class _FakeCall:
        object_id = "fc-reviewbatch123"
        def get(self, timeout=0):
            raise TimeoutError
    monkeypatch.setattr(M.review_all, "spawn", lambda s, pages, who: (spawned.append((s, pages, who)) or _FakeCall()))
    monkeypatch.setattr(M.modal.FunctionCall, "from_id", staticmethod(lambda jid: _FakeCall()))

    r_go = client.post(f"/v1/manuscripts/{slug}/review", json={"scope": "unreviewed"}, headers={"x-maatik-user": "owner"})
    assert r_go.status_code == 200, r_go.text
    assert r_go.json() == {"job_id": "fc-reviewbatch123", "pages": [1]}
    assert spawned == [(slug, [1], "owner")]

    r_st = client.get(f"/v1/manuscripts/{slug}/review/status", headers={"x-maatik-user": "owner"})
    assert r_st.status_code == 200 and r_st.json()["batch"]["status"] == "running" and r_st.json()["batch"]["total"] == 1

    # Double-starting while already running is rejected with 409.
    assert client.post(f"/v1/manuscripts/{slug}/review", json={"scope": "all"}, headers={"x-maatik-user": "owner"}).status_code == 409


def test_save_keeps_the_line_a_word_between_the_lines_belongs_to(client):
    slug = _seed(client)
    page = client.get(f"/v1/manuscripts/{slug}/pages/1").json()
    word = dict(_line(3, "בשורה"), region="interlinear", of=page["lines"][1]["id"], order=2)
    word["boundary"] = [[200, 90], [260, 90], [260, 105], [200, 105]]
    word["baseline"] = [[260, 104], [200, 104]]
    page["lines"][2]["order"] = 3
    page["lines"].append(word)
    path = client.data / "manuscripts" / slug / "pages" / "0001.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    stored["lines"].append(dict(word))  # made by the engine (reread_line), then saved by the editor
    path.write_text(json.dumps(stored, ensure_ascii=False), encoding="utf-8")
    r = client.put(f"/v1/manuscripts/{slug}/pages/1", json=page, headers={"x-maatik-user": "moti"})
    assert r.status_code == 200, r.text
    saved = client.get(f"/v1/manuscripts/{slug}/pages/1").json()
    got = next(l for l in saved["lines"] if l["id"] == word["id"])
    assert got["of"] == page["lines"][1]["id"] and [l["id"] for l in saved["lines"]][2] == word["id"]
    # Attached to another line by the person, then to a line that is not on the page (dropped).
    for of, want in ((page["lines"][0]["id"], page["lines"][0]["id"]), ("l_000000000fff", None)):
        page = saved
        next(l for l in page["lines"] if l["id"] == word["id"])["of"] = of
        assert client.put(f"/v1/manuscripts/{slug}/pages/1", json=page).status_code == 200
        saved = client.get(f"/v1/manuscripts/{slug}/pages/1").json()
        assert next(l for l in saved["lines"] if l["id"] == word["id"])["of"] == want


def test_admin_only_and_page_delete_restore(client):
    slug = _seed(client)
    assert client.post("/v1/invites", json={"role": "editor"}, headers={"x-maatik-user": "moti"}).status_code == 403
    assert client.post(f"/v1/manuscripts/{slug}/pages/1/doubt", headers={"x-maatik-user": "moti"}).status_code == 403
    r = client.delete(f"/v1/manuscripts/{slug}/pages/1", headers={"x-maatik-user": "owner"})
    assert r.status_code == 200, r.text
    assert client.get(f"/v1/manuscripts/{slug}/pages/1").status_code == 404
    r = client.post(f"/v1/manuscripts/{slug}/pages/1/restore", headers={"x-maatik-user": "owner"})
    assert r.status_code == 200, r.text
    assert client.get(f"/v1/manuscripts/{slug}/pages/1").json()["lines"][0]["text"] == "שלום עליכם"


def test_backup_needs_engine_token_only(client):
    _seed(client)
    assert client.get("/v1/backup/parts", headers={"x-maatik-user": "owner"}).status_code == 403
    parts = client.get("/v1/backup/parts").json()["parts"]
    assert {p["name"] for p in parts} >= {"system"}



def test_approved_words_in_dictionary(client):
    """The rare words of approved lines are not marked any more on the pages of their manuscript
    (approved_words.py): at once after the save; taken back with the approval; out for good when
    the person removes one. Common words never go in."""
    from maatik_engine import approved_words as aw

    owner = {"x-maatik-user": "owner"}
    slug = _seed(client)
    # Without the counts file nothing goes in (a common word could hide real misreadings).
    assert client.get(f"/v1/manuscripts/{slug}/pages/1", headers=owner).json()["known_words"] == []
    (client.data / "lexicon").mkdir(exist_ok=True)
    aw.build_count_db(client.data / "lexicon" / "counts.sqlite", [{"שלום": 5000, "ישראל": 50, "עליכם": 3}])
    assert client.post("/v1/dictionary/approved/rebuild", headers=owner).status_code == 200
    page = client.get(f"/v1/manuscripts/{slug}/pages/1", headers=owner).json()
    assert page["known_words"] == ["עליכם"]  # line 0 approved; "שלום" is common
    page["lines"][1]["status"] = "approved"  # "ועל כל ישראל": ישראל 50 > 49 stays out
    page["lines"][2]["status"] = "approved"
    page["lines"][0]["status"] = "pending"
    r = client.put(f"/v1/manuscripts/{slug}/pages/1", json=page, headers=owner)
    assert r.status_code == 200, r.text
    assert r.json()["known_words"] == ["אמן", "ועל", "כל"]
    d = client.get("/v1/dictionary", headers=owner).json()
    assert sorted(w["w"] for w in d["approved"]["words"]) == ["אמן", "ועל", "כל"]
    assert d["words"] == [] and d["approved"]["rule"]["scope"] == "manuscript"
    # another manuscript does not get them
    other = client.post("/v1/manuscripts", json={"name": "כתב יד אחר"}, headers=owner).json()["slug"]
    assert client.put(f"/v1/manuscripts/{other}/pages/1/image", content=_jpeg()).status_code == 200
    pg = {"schema_version": 1, "revision": 1, "image": {"file": "0001.jpg", "width": 400, "height": 300},
          "lines": [_line(0, "אמן")]}
    (client.data / "manuscripts" / other / "pages" / "0001.json").write_text(json.dumps(pg, ensure_ascii=False), encoding="utf-8")
    assert client.get(f"/v1/manuscripts/{other}/pages/1", headers=owner).json()["known_words"] == []
    # removed by the person: stays out, also after a rebuild; added by hand: back
    assert client.post("/v1/dictionary/remove", json={"word": "אמן"}, headers=owner).status_code == 200
    assert client.post("/v1/dictionary/approved/rebuild", headers=owner).status_code == 200
    d = client.get("/v1/dictionary", headers=owner).json()
    assert "אמן" not in [w["w"] for w in d["approved"]["words"]] and [w["w"] for w in d["approved"]["removed"]] == ["אמן"]
    assert "אמן" not in client.get(f"/v1/manuscripts/{slug}/pages/1", headers=owner).json()["known_words"]
    assert client.post("/v1/dictionary", json={"word": "אמן"}, headers=owner).status_code == 200
    d = client.get("/v1/dictionary", headers=owner).json()
    assert "אמן" in [w["w"] for w in d["approved"]["words"]] and d["approved"]["removed"] == []
    # a deleted page takes its words out
    assert client.delete(f"/v1/manuscripts/{slug}/pages/1", headers=owner).status_code == 200
    assert client.get("/v1/dictionary", headers=owner).json()["approved"]["words"] == []


def test_page_scorer_runs_without_a_general_model(client, tmp_path):
    # 21.12.2026: review_page failed with NameError on the site (shared was not imported here)
    import modal_app as M

    assert M._page_scorer("ms-x", {"image": {"file": "0001.jpg"}, "lines": []}, tmp_path / "w")[0] is None
