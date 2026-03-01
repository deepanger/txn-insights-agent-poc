#!/usr/bin/env python3
"""Batch performance evaluation for AML investigation runs."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from graph import run_investigation
from state import InvestigationState

logger = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate AML investigation performance on fixed cohort")
    parser.add_argument("--transactions", default="data/poc_transactions.csv", help="transactions csv path")
    parser.add_argument("--kyc", default="data/poc_kyc.csv", help="kyc csv path")
    parser.add_argument("--truth", default="data/poc_truth.csv", help="truth csv path")
    parser.add_argument("--eval-customers", default="data/poc_eval_customers.csv", help="fixed cohort csv path")
    parser.add_argument("--registry", default="tool_registry.yaml", help="tool registry path")
    parser.add_argument("--risk-labels", default="round_amount,structuring", help="comma-separated risk labels")
    parser.add_argument("--max-iterations", type=int, default=3, help="max tool iterations per run")
    parser.add_argument("--allow-free-sql", action="store_true", help="allow free sql tool")
    parser.add_argument("--llm-model", default=None, help="override llm model")
    parser.add_argument("--env-file", default=".env", help="dotenv path")
    parser.add_argument("--output-dir", default="data/perf", help="output directory")
    parser.add_argument("--run-name", default=None, help="optional run folder name under output-dir")
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="logging verbosity",
    )
    parser.add_argument("--use-llm", action="store_true", help="use llm planner")
    parser.add_argument("--no-llm", action="store_true", help="disable llm planner")
    parser.set_defaults(use_llm=True)
    return parser.parse_args()


def _read_csv(path: str) -> list[dict[str, str]]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"file not found: {p}")
    with p.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _resolve_input_path(path: str) -> Path:
    p = Path(path).expanduser()
    if p.is_absolute():
        return p
    return (ROOT / p).resolve()


def _default_run_name() -> str:
    return f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}"


def _output_paths(output_dir: str, run_name: str) -> tuple[Path, Path]:
    base = Path(output_dir)
    return base / run_name, base / "latest"


def _truth_for_label(row: dict[str, str], risk_label: str) -> int:
    if risk_label == "round_amount":
        return int(row.get("true_round_amount", "0"))
    if risk_label == "structuring":
        return int(row.get("true_structuring", "0"))
    return 0


def _pred_positive(observations: list[dict[str, Any]]) -> int:
    txn_ids: list[str] = []
    for obs in observations:
        txn_ids.extend([str(t) for t in obs.get("sample_txn_ids", [])])
    return 1 if len(set(txn_ids)) > 0 else 0


def _metrics(rows: list[dict[str, Any]]) -> dict[str, float | int]:
    tp = sum(1 for r in rows if r["truth_positive"] == 1 and r["pred_positive"] == 1)
    fp = sum(1 for r in rows if r["truth_positive"] == 0 and r["pred_positive"] == 1)
    tn = sum(1 for r in rows if r["truth_positive"] == 0 and r["pred_positive"] == 0)
    fn = sum(1 for r in rows if r["truth_positive"] == 1 and r["pred_positive"] == 0)
    total = tp + fp + tn + fn

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    accuracy = (tp + tn) / total if total else 0.0

    planner_error_count = sum(1 for r in rows if r.get("run_status") == "error")
    avg_iterations = (sum(int(r.get("iterations", 0)) for r in rows) / len(rows)) if rows else 0.0
    pred_pos_rate = (sum(int(r["pred_positive"]) for r in rows) / len(rows)) if rows else 0.0

    return {
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
        "accuracy": round(accuracy, 6),
        "planner_error_count": planner_error_count,
        "planner_error_rate": round(planner_error_count / len(rows), 6) if rows else 0.0,
        "avg_iterations": round(avg_iterations, 6),
        "positive_prediction_rate": round(pred_pos_rate, 6),
    }


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for row in rows:
            w.writerow(row)


def _json_dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


def _append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(_json_dumps(row))
        f.write("\n")


def _build_report(
    run_rows: list[dict[str, Any]],
    by_label: dict[str, dict[str, float | int]],
    overall: dict[str, Any],
) -> str:
    lines: list[str] = []
    lines.append("# Performance Evaluation Report")
    lines.append("")
    lines.append("## Scope")
    lines.append(f"- total_runs: {len(run_rows)}")
    labels = sorted({r["risk_label"] for r in run_rows})
    lines.append(f"- risk_labels: {labels}")
    lines.append("")
    lines.append("## Metrics By Label")
    lines.append("| risk_label | precision | recall | f1 | accuracy | planner_error_rate | avg_iterations |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for label in labels:
        m = by_label[label]
        lines.append(
            f"| {label} | {m['precision']} | {m['recall']} | {m['f1']} | {m['accuracy']} | "
            f"{m['planner_error_rate']} | {m['avg_iterations']} |"
        )
    lines.append("")
    lines.append("## Overall")
    lines.append(f"- micro_precision: {overall['micro_precision']}")
    lines.append(f"- micro_recall: {overall['micro_recall']}")
    lines.append(f"- micro_f1: {overall['micro_f1']}")
    lines.append(f"- micro_accuracy: {overall['micro_accuracy']}")
    lines.append(f"- macro_precision: {overall['macro_precision']}")
    lines.append(f"- macro_recall: {overall['macro_recall']}")
    lines.append(f"- macro_f1: {overall['macro_f1']}")
    lines.append("")
    err_rows = [r for r in run_rows if r["run_status"] == "error"]
    lines.append("## Error Runs")
    if not err_rows:
        lines.append("- none")
    else:
        for r in err_rows:
            lines.append(
                f"- customer={r['customer_id']} label={r['risk_label']} stop_reason={r['stop_reason']} error={r['error_message']}"
            )
    return "\n".join(lines)


def _micro_metrics(label_metrics: list[dict[str, float | int]]) -> tuple[float, float, float, float]:
    tp = sum(int(m["tp"]) for m in label_metrics)
    fp = sum(int(m["fp"]) for m in label_metrics)
    tn = sum(int(m["tn"]) for m in label_metrics)
    fn = sum(int(m["fn"]) for m in label_metrics)
    total = tp + fp + tn + fn

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    accuracy = (tp + tn) / total if total else 0.0
    return precision, recall, f1, accuracy


def main() -> None:
    args = parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )
    if args.no_llm:
        args.use_llm = False

    args.transactions = str(_resolve_input_path(args.transactions))
    args.kyc = str(_resolve_input_path(args.kyc))
    args.truth = str(_resolve_input_path(args.truth))
    args.eval_customers = str(_resolve_input_path(args.eval_customers))
    args.registry = str(_resolve_input_path(args.registry))
    args.env_file = str(_resolve_input_path(args.env_file))
    run_name = args.run_name.strip() if args.run_name else _default_run_name()
    run_dir, latest_dir = _output_paths(args.output_dir, run_name)
    run_dir.mkdir(parents=True, exist_ok=True)
    latest_dir.mkdir(parents=True, exist_ok=True)

    log_file = run_dir / "eval.log"
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(getattr(logging, args.log_level, logging.INFO))
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s - %(message)s"))
    logging.getLogger().addHandler(file_handler)

    details_path = run_dir / "run_details.jsonl"
    if details_path.exists():
        details_path.unlink()

    truth_rows = _read_csv(args.truth)
    eval_rows = _read_csv(args.eval_customers)
    truth_by_customer = {r["customer_id"]: r for r in truth_rows}
    eval_customers = [r["customer_id"] for r in sorted(eval_rows, key=lambda x: int(x.get("selected_order", "999")))]
    risk_labels = [x.strip() for x in args.risk_labels.split(",") if x.strip()]

    run_rows: list[dict[str, Any]] = []
    for customer_id in eval_customers:
        truth_row = truth_by_customer.get(customer_id)
        if not truth_row:
            continue
        for risk_label in risk_labels:
            logger.info("eval start customer_id=%s risk_label=%s", customer_id, risk_label)
            state: InvestigationState = {
                "customer_id": customer_id,
                "risk_label": risk_label,
                "registry_path": args.registry,
                "transactions_path": args.transactions,
                "kyc_path": args.kyc,
                "use_llm": bool(args.use_llm),
                "llm_model": args.llm_model,
                "env_file": args.env_file,
                "max_iterations": int(args.max_iterations),
                "allow_free_sql": bool(args.allow_free_sql),
            }
            truth = _truth_for_label(truth_row, risk_label)
            try:
                out = run_investigation(state)
                observations = out.get("tool_observations", [])
                pred = _pred_positive(observations)
                sample_count = len({t for o in observations for t in o.get("sample_txn_ids", [])})
                logger.info(
                    "eval done customer_id=%s risk_label=%s status=ok iterations=%s stop_reason=%s",
                    customer_id,
                    risk_label,
                    int(out.get("iteration", 0)),
                    out.get("stop_reason", ""),
                )
                run_rows.append(
                    {
                        "customer_id": customer_id,
                        "risk_label": risk_label,
                        "truth_positive": truth,
                        "pred_positive": pred,
                        "iterations": int(out.get("iteration", 0)),
                        "stop_reason": out.get("stop_reason", ""),
                        "sample_txn_id_count": sample_count,
                        "planner_source": out.get("planner_source", ""),
                        "run_status": "ok" if out.get("stop_reason", "") != "llm_planner_error" else "error",
                        "error_message": out.get("last_error", ""),
                    }
                )
                _append_jsonl(
                    details_path,
                    {
                        "customer_id": customer_id,
                        "risk_label": risk_label,
                        "run_status": "ok",
                        "summary": out.get("final_summary", ""),
                        "report": out.get("final_report", ""),
                        "planner_source": out.get("planner_source", ""),
                        "planner_action": out.get("planner_action"),
                        "stop_reason": out.get("stop_reason", ""),
                        "tool_observations": observations,
                        "final_txn_ids": out.get("final_txn_ids", []),
                        "llm_trace": out.get("llm_trace", {}),
                        "llm_traces": out.get("llm_traces", []),
                        "investigation_output": out,
                    },
                )
            except Exception as e:
                logger.exception("eval failed customer_id=%s risk_label=%s error=%s", customer_id, risk_label, e)
                run_rows.append(
                    {
                        "customer_id": customer_id,
                        "risk_label": risk_label,
                        "truth_positive": truth,
                        "pred_positive": 0,
                        "iterations": 0,
                        "stop_reason": "runtime_exception",
                        "sample_txn_id_count": 0,
                        "planner_source": "runtime_exception",
                        "run_status": "error",
                        "error_message": str(e),
                    }
                )
                _append_jsonl(
                    details_path,
                    {
                        "customer_id": customer_id,
                        "risk_label": risk_label,
                        "run_status": "error",
                        "summary": "",
                        "report": "",
                        "planner_source": "runtime_exception",
                        "planner_action": {},
                        "stop_reason": "runtime_exception",
                        "tool_observations": [],
                        "final_txn_ids": [],
                        "llm_trace": {},
                        "llm_traces": [],
                        "error_message": str(e),
                    },
                )

    by_label_rows: list[dict[str, Any]] = []
    by_label_map: dict[str, dict[str, float | int]] = {}
    for label in risk_labels:
        subset = [r for r in run_rows if r["risk_label"] == label]
        m = _metrics(subset)
        by_label_map[label] = m
        by_label_rows.append(
            {
                "risk_label": label,
                **m,
            }
        )

    micro_p, micro_r, micro_f1, micro_acc = _micro_metrics([by_label_map[l] for l in risk_labels if l in by_label_map])
    macro_precision = sum(float(by_label_map[l]["precision"]) for l in risk_labels) / len(risk_labels) if risk_labels else 0.0
    macro_recall = sum(float(by_label_map[l]["recall"]) for l in risk_labels) / len(risk_labels) if risk_labels else 0.0
    macro_f1 = sum(float(by_label_map[l]["f1"]) for l in risk_labels) / len(risk_labels) if risk_labels else 0.0

    overall = {
        "micro_precision": round(micro_p, 6),
        "micro_recall": round(micro_r, 6),
        "micro_f1": round(micro_f1, 6),
        "micro_accuracy": round(micro_acc, 6),
        "macro_precision": round(macro_precision, 6),
        "macro_recall": round(macro_recall, 6),
        "macro_f1": round(macro_f1, 6),
        "total_runs": len(run_rows),
    }

    _write_csv(
        run_dir / "run_results.csv",
        [
            "customer_id",
            "risk_label",
            "truth_positive",
            "pred_positive",
            "iterations",
            "stop_reason",
            "sample_txn_id_count",
            "planner_source",
            "run_status",
            "error_message",
        ],
        run_rows,
    )
    _write_csv(
        run_dir / "metrics_by_label.csv",
        [
            "risk_label",
            "tp",
            "fp",
            "tn",
            "fn",
            "precision",
            "recall",
            "f1",
            "accuracy",
            "planner_error_count",
            "planner_error_rate",
            "avg_iterations",
            "positive_prediction_rate",
        ],
        by_label_rows,
    )
    (run_dir / "metrics_overall.json").write_text(json.dumps(overall, indent=2), encoding="utf-8")
    report = _build_report(run_rows, by_label_map, overall)
    (run_dir / "report.md").write_text(report, encoding="utf-8")

    for name in ["run_results.csv", "metrics_by_label.csv", "metrics_overall.json", "report.md", "run_details.jsonl", "eval.log"]:
        (latest_dir / name).write_text((run_dir / name).read_text(encoding="utf-8"), encoding="utf-8")
    (Path(args.output_dir) / "LATEST_RUN").write_text(f"{run_name}\n", encoding="utf-8")

    print(f"output_dir={run_dir}")
    print(f"latest_dir={latest_dir}")
    print(f"run_name={run_name}")
    print(f"total_runs={len(run_rows)}")
    print(f"risk_labels={risk_labels}")
    print(f"micro_f1={overall['micro_f1']}")


if __name__ == "__main__":
    main()
