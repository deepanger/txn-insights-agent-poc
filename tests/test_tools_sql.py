from tools_sql import validate_where_clause, tool_sql_query_freeform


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
