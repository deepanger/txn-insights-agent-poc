WITH typed AS (
  SELECT
    COALESCE(
      TRY_CAST(txn_dt AS TIMESTAMP),
      TRY_STRPTIME(CAST(txn_dt AS VARCHAR), '%Y/%m/%d %H:%M')
    ) AS txn_ts,
    TRY_CAST(amount AS DOUBLE) AS amount_num,
    direction
  FROM read_csv(
    '{{ transactions_path }}',
    header=true,
    delim=',',
    strict_mode=false,
    ignore_errors=true,
    null_padding=true
  ) t
  WHERE t.customer_id = '{{ customer_id }}'
),
bucketed AS (
  SELECT
    CASE
      WHEN '{{ bucket }}' = 'month' THEN DATE_TRUNC('month', txn_ts)
      WHEN '{{ bucket }}' = 'week' THEN DATE_TRUNC('week', txn_ts)
      ELSE DATE_TRUNC('day', txn_ts)
    END AS period_start,
    amount_num,
    direction
  FROM typed
  WHERE txn_ts IS NOT NULL
)
SELECT
  period_start,
  COUNT(*) AS txn_count,
  SUM(amount_num) AS total_amount,
  AVG(amount_num) AS avg_amount,
  SUM(CASE WHEN direction = 'in' THEN 1 ELSE 0 END) AS in_count,
  SUM(CASE WHEN direction = 'out' THEN 1 ELSE 0 END) AS out_count
FROM bucketed
GROUP BY period_start
ORDER BY period_start DESC
LIMIT {{ limit }};
