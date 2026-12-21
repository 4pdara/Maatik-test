"""The calibration experiment trains on the training pages only and measures the test pages."""

import pytest

from maatik_engine import calib_experiment as ce
from tests.test_learning_run import _ms


def test_trains_on_training_pages_only_and_reads_test_pages_with_both_models(tmp_path):
    ms = _ms(tmp_path, n_pages=5)
    seen = {}

    def fake_finetune(base, fit, out, *, eval_files=None, **kw):
        seen["fit"], seen["val"] = [p.stem for p in fit], [p.stem for p in eval_files or []]
        out.mkdir(parents=True)
        (out / "best_0.97.safetensors").write_bytes(b"x")
        return {"exit_code": 0, "seconds": 1.0, "weights": ["best_0.97.safetensors"], "epochs": [1, 2]}

    def fake_eval(model, files, work):
        seen.setdefault("read", []).append((model.name, sorted(p.stem for p in files)))
        return {"cer": 0.05 if model.name.startswith("best_") else 0.1, "wer": 0.2}

    rep = ce.run(ms, tmp_path / "general.safetensors", [1, 2, 3, 4], [5], tmp_path / "out",
                 _finetune=fake_finetune, _evaluate=fake_eval)
    assert sorted(seen["fit"] + seen["val"]) == ["0001", "0002", "0003", "0004"] and "0005" not in seen["fit"]
    assert seen["read"] == [("general.safetensors", ["0005"]), ("best_0.97.safetensors", ["0005"])]
    assert rep["general"]["cer"] == 0.1 and rep["calibrated"]["cer"] == 0.05
    assert rep["training"]["epochs_done"] == 2 and not rep["training"]["failed"]


def test_a_page_in_both_sets_is_refused(tmp_path):
    with pytest.raises(ValueError):
        ce.run(_ms(tmp_path), tmp_path / "m", [1, 2], [2], tmp_path / "out")
