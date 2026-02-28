from graph import run_investigation


def test_toolnode_flow_runs_with_mock_planner():
    out = run_investigation(
        {
            "customer_id": "100428660",
            "risk_label": "round_amount",
            "registry_path": "tool_registry.yaml",
            "transactions_path": "data/poc_transactions.csv",
            "use_llm": False,
            "max_iterations": 2,
            "allow_free_sql": False,
        }
    )

    assert out["iteration"] == 2
    assert len(out["tool_observations"]) == 2
    assert "final_summary" in out
