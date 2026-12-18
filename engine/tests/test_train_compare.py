import json
import os
import time
from pathlib import Path

import pytest

from maatik_engine import base_compare
from maatik_engine.calibrate import split_validation
from maatik_engine.train import epoch_progress


def test_epoch_progress_reads_checkpoints_in_order(tmp_path):
    started = time.time() - 100
    for name, age in (("checkpoint_01-0.9736.ckpt", 10), ("checkpoint_00-0.9620.ckpt", 50), ("other.ckpt", 5)):
        f = tmp_path / name
        f.write_bytes(b"x")
        os.utime(f, (time.time() - age, time.time() - age))
    got = epoch_progress(tmp_path, started)
    assert [e["epoch"] for e in got] == [1, 2]
    assert got[0]["val_accuracy"] == 0.962
    assert 40 <= got[0]["seconds"] <= 60 and got[0]["seconds"] < got[1]["seconds"]


def test_split_validation_holds_out_whole_last_pages():
    files = [Path(f"{n:04d}.xml") for n in range(1, 9)]
    fit, val = split_validation(files)
    assert val == [Path("0008.xml")] and fit == files[:-1]
    assert split_validation([Path("0001.xml")]) == ([Path("0001.xml")], None)


def test_compare_never_overwrites_and_needs_a_stored_split(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "report.json").write_text("{}")
    with pytest.raises(FileExistsError):
        base_compare.run(tmp_path / "ms", {}, out)
    ms = tmp_path / "ms"
    ms.mkdir()
    (ms / "manuscript.json").write_text(json.dumps({"name": "x"}))
    with pytest.raises(ValueError, match="split"):
        base_compare.run(ms, {}, tmp_path / "out2")
    # The manuscript is only read.
    assert json.loads((ms / "manuscript.json").read_text()) == {"name": "x"}
