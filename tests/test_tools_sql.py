from pathlib import Path

from tools_sql import tool_monthly_in_out_summary, tool_sql_query_freeform, validate_where_clause


def test_validate_where_clause_allows_simple_filter():
    ok, _ = validate_where_clause("amount >= 1000 AND direction = 'out'")
    assert ok


def test_validate_where_clause_blocks_union():
    ok, reason = validate_where_clause("amount >= 1000 UNION SELECT 1")
    assert not ok
    assert "banned" in reason


def test_free_sql_tool_blocks_unsafe_clause():
    out = tool_sql_query_freeform.invoke(
        {
            "customer_id": "100428660",
            "transactions_path": "data/poc_transactions.csv",
            "where_clause": "amount >= 1000 UNION SELECT 1",
            "limit": 10,
        }
    )
    assert out["row_count"] == 0
    assert "error" in out


def test_monthly_summary_template_loads_outside_repo_cwd(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    transactions = str((Path(__file__).resolve().parents[1] / "data" / "poc_transactions.csv").resolve())
    out = tool_monthly_in_out_summary.invoke(
        {
            "customer_id": "100428A08",
            "transactions_path": transactions,
            "limit": 3,
        }
    )
    assert "row_count" in out
