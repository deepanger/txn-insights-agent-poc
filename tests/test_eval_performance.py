from pathlib import Path

from scripts.eval_performance import (
    _append_jsonl,
    _default_run_name,
    _json_dumps,
    _metrics,
    _output_paths,
    _pred_positive,
    _resolve_input_path,
    _truth_for_label,
    parse_args,
)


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


def test_default_run_name_prefix():
    run_name = _default_run_name()
    assert run_name.startswith("run_")


def test_output_paths_include_run_and_latest():
    run_dir, latest_dir = _output_paths("/tmp/perf", "run_20260301_120000")
    assert run_dir == Path("/tmp/perf") / "run_20260301_120000"
    assert latest_dir == Path("/tmp/perf") / "latest"


def test_parse_args_supports_log_level(monkeypatch):
    monkeypatch.setattr(
        "sys.argv",
        ["eval_performance.py", "--log-level", "DEBUG"],
    )
    args = parse_args()
    assert args.log_level == "DEBUG"


def test_append_jsonl_keeps_full_content(tmp_path):
    target = tmp_path / "run_details.jsonl"
    row = {
        "customer_id": "C1",
        "summary": "full summary text",
        "report": "full report text with newline\\nline2",
        "nested": {"a": [1, 2, 3], "b": {"x": "y"}},
    }
    _append_jsonl(target, row)
    lines = target.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    parsed = __import__("json").loads(lines[0])
    assert parsed["summary"] == row["summary"]
    assert parsed["report"] == row["report"]
    assert parsed["nested"] == row["nested"]


def test_json_dumps_handles_non_serializable():
    class Obj:
        def __str__(self) -> str:
            return "obj"

    text = _json_dumps({"k": Obj()})
    assert '"k": "obj"' in text
