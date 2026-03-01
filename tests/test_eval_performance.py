from pathlib import Path

from scripts.eval_performance import _metrics, _pred_positive, _resolve_input_path, _truth_for_label


def test_truth_mapping():
    row = {"true_round_amount": "1", "true_structuring": "0"}
    assert _truth_for_label(row, "round_amount") == 1
    assert _truth_for_label(row, "structuring") == 0
    assert _truth_for_label(row, "unknown") == 0


def test_pred_positive_uses_real_txn_ids():
    observations = [
        {"sample_txn_ids": []},
        {"sample_txn_ids": ["T1", "T1", "T2"]},
    ]
    assert _pred_positive(observations) == 1
    assert _pred_positive([{"sample_txn_ids": []}]) == 0


def test_metrics_math():
    rows = [
        {"truth_positive": 1, "pred_positive": 1, "iterations": 2, "run_status": "ok"},
        {"truth_positive": 1, "pred_positive": 0, "iterations": 1, "run_status": "ok"},
        {"truth_positive": 0, "pred_positive": 1, "iterations": 3, "run_status": "error"},
        {"truth_positive": 0, "pred_positive": 0, "iterations": 1, "run_status": "ok"},
    ]
    m = _metrics(rows)
    assert m["tp"] == 1
    assert m["fp"] == 1
    assert m["tn"] == 1
    assert m["fn"] == 1
    assert m["precision"] == 0.5
    assert m["recall"] == 0.5
    assert m["f1"] == 0.5
    assert m["accuracy"] == 0.5
    assert m["planner_error_count"] == 1


def test_resolve_input_path_uses_project_root_for_relative_registry():
    resolved = _resolve_input_path("tool_registry.yaml")
    expected = (Path(__file__).resolve().parents[1] / "tool_registry.yaml").resolve()
    assert resolved == expected
