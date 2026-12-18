import json
from datetime import datetime, timezone

from maatik_engine import assistant as asst


def _line(i, text, x0, x1, y, **kw):
    return {"id": f"l_{i:012x}", "order": i, "region": "main", "baseline": [[x0, y], [x1, y]],
            "boundary": [[x0, y - 30], [x1, y - 30], [x1, y + 5], [x0, y + 5]], "text": text,
            "engine_text": kw.pop("engine_text", text), "words": [], "source": "engine",
            "status": kw.pop("status", "pending"), **kw}


def test_page_context_lists_checks_and_lines():
    page = {"image": {"width": 1000, "height": 1500}, "lines": [
        _line(0, "אחר קריאת התורה", 100, 900, 100, status="approved"),
        _line(1, "לקיים מצות עשה של תקיעת שופר", 100, 900, 150, engine_text="ויאמר משה אל העם כולו היום", unplaced=True),
    ]}
    ctx = asst.page_context(page, {"has_transcription": True})
    assert "uploaded transcription: yes" in ctx
    assert "1 of 2 main lines suspect" in ctx
    assert "2 | main | pending | unplaced | 100-900, 137 |" in ctx


def test_month_spent_counts_this_month_only(tmp_path):
    p = tmp_path / "usage.jsonl"
    rows = [{"at": "2026-12-01T10:00:00+00:00", "usd": 0.12}, {"at": "2026-11-30T10:00:00+00:00", "usd": 5},
            {"at": "2026-12-09T10:00:00+00:00", "usd": 0.08}]
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n", encoding="utf-8")
    assert asst.month_spent(p, datetime(2026, 12, 9, tzinfo=timezone.utc)) == 0.2
    assert asst.month_spent(tmp_path / "none.jsonl") == 0.0


def test_clean_reply_keeps_known_actions_and_real_lines():
    out = asst.clean_reply({"answer": " תשובה ", "actions": [
        {"action": "split_across", "lines": [3, 99], "why": "שורה חוצה"},
        {"action": "rewrite_text", "lines": [1], "why": "x"}]}, 10)
    assert out["answer"] == "תשובה"
    assert out["actions"] == [{"action": "split_across", "label": asst.ACTIONS["split_across"], "lines": [3], "why": "שורה חוצה"}]


def test_cost():
    assert asst.cost(1_000_000, 100_000) == 6.0


def test_usage_report(tmp_path):
    p = tmp_path / "usage.jsonl"
    rows = [{"at": "2026-12-08T10:00:00+00:00", "usd": 0.07, "by": "uri", "slug": "a", "page": 1, "seconds": 20},
            {"at": "2026-12-09T10:00:00+00:00", "usd": 0.05, "by": "uri", "slug": "b", "page": 2, "seconds": 30, "error": "x"},
            {"at": "2026-10-01T10:00:00+00:00", "usd": 1.0, "by": "uri", "slug": "a", "page": 3}]
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    r = asst.usage_report(p, 30, datetime(2026, 12, 9, 12, tzinfo=timezone.utc))
    assert r["month_usd"] == 0.12 and r["period"] == {"requests": 2, "usd": 0.12, "failed": 1, "seconds_avg": 25.0}
    assert r["by_user"] == {"uri": {"requests": 2, "usd": 0.12}}
    assert r["months"][0] == {"month": "2026-12", "requests": 2, "usd": 0.12}
    assert r["months"][2] == {"month": "2026-10", "requests": 1, "usd": 1.0}
    assert r["recent"][0]["slug"] == "b" and r["recent"][0]["failed"]


def test_conversations_are_kept_listed_and_go_back_to_claude(tmp_path):
    from datetime import datetime, timezone

    from maatik_engine import assistant as asst

    t0 = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)
    cid = asst.save_turn(tmp_path, None, 26, "למה השיבוץ לא נכון?", {"answer": "פסקה הושמטה.", "actions": []}, "uri", t0)
    assert asst.CONV_ID.fullmatch(cid)
    t1 = t0.replace(minute=5)
    assert asst.save_turn(tmp_path, cid, 25, "ומה בעמוד 25?", {"answer": "אותו דבר.", "actions": [], "usd": 0.05}, "uri", t1) == cid
    other = asst.save_turn(tmp_path, "c-20991231T000000-abcdef", 3, "שאלה", {"error": "נכשל"}, "uri", t0)
    assert other != cid  # an unknown id starts a new conversation
    convs = asst.list_conversations(tmp_path)
    assert [c["id"] for c in convs] == [cid, other]
    assert convs[0]["pages"] == [25, 26] and convs[0]["turns"] == 2 and convs[0]["first"] == "למה השיבוץ לא נכון?"
    conv = asst.load_conversation(tmp_path, cid)
    msgs = asst.history_messages(conv)
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    assert "page 26" in msgs[0]["content"] and "פסקה הושמטה" in msgs[1]["content"]
    assert asst.history_messages(asst.load_conversation(tmp_path, other)) == []  # failed turns are not sent
    assert asst.load_conversation(tmp_path, "../x") is None
