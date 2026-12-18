import json

from maatik_engine import assistant, pagestore, runlog


def test_write_then_read_keeps_old_lines_and_new_records(tmp_path):
    log = tmp_path / "runs.jsonl"
    log.write_text('{"kind": "old", "usd": 1}\nnot json\n', encoding="utf-8")
    runlog.write(log, {"kind": "a"})
    runlog.write(log, {"kind": "b"})
    assert [r["kind"] for r in runlog.read(log)] == ["old", "a", "b"]
    assert (tmp_path / "runs.d").is_dir() and len(list((tmp_path / "runs.d").glob("*.json"))) == 2
    assert runlog.as_jsonl(log).count("\n") == 3


def test_parallel_writers_do_not_overwrite(tmp_path):
    # Two containers each write their own file: none is lost (the old append lost records).
    log = tmp_path / "runs.jsonl"
    names = {runlog.write(log, {"i": i}).name for i in range(50)}
    assert len(names) == 50 and len(runlog.read(log)) == 50


def test_missing_log_reads_empty(tmp_path):
    assert runlog.read(tmp_path / "runs.jsonl") == [] and runlog.as_jsonl(tmp_path / "runs.jsonl") == ""


def test_usage_log_other_name(tmp_path):
    usage = tmp_path / "usage.jsonl"
    runlog.write(usage, {"at": "2026-12-15T10:00:00+00:00", "usd": 0.25})
    assert (tmp_path / "usage.d").is_dir()
    from datetime import datetime, timezone
    assert assistant.month_spent(usage, datetime(2026, 12, 20, tzinfo=timezone.utc)) == 0.25
