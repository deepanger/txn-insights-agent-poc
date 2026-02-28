from graph import run_investigation


def test_toolnode_flow_runs_with_mock_planner():
    out = run_investigation(
        {
            "customer_id": "100428A08",
            "risk_label": "round_amount",
            "registry_path": "tool_registry.yaml",
            "transactions_path": "data/poc_transactions.csv",
            "use_llm": False,
            "max_iterations": 2,
            "allow_free_sql": False,
        }
    )

    assert 1 <= out["iteration"] <= 2
    assert len(out["tool_observations"]) == out["iteration"]
    assert "final_summary" in out


def test_satisfied_finalize_stops_immediately(monkeypatch):
    def _mock_finalize(**_: object):
        return {"action": "finalize", "satisfied": True, "reason": "enough evidence"}

    monkeypatch.setattr("graph.plan_next_action_with_claude", _mock_finalize)
    monkeypatch.setattr("graph.plan_next_action_mock", lambda **_: {"action": "tool_call", "tool_name": "tool_round_amount_txn", "arguments": {}})

    out = run_investigation(
        {
            "customer_id": "100428A08",
            "risk_label": "round_amount",
            "registry_path": "tool_registry.yaml",
            "transactions_path": "data/poc_transactions.csv",
            "use_llm": True,
            "env_file": ".env",
            "max_iterations": 3,
            "allow_free_sql": False,
        }
    )

    assert out["done"] is True
    assert out["stop_reason"] == "enough evidence"
    assert out["iteration"] == 0
