WITH typed AS (
  SELECT
    STRFTIME(
      COALESCE(
        TRY_CAST(txn_dt AS TIMESTAMP),
        TRY_STRPTIME(CAST(txn_dt AS VARCHAR), '%Y/%m/%d %H:%M')
      ),
      '%Y-%m'
    ) AS txn_month,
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
monthly AS (
  SELECT
    txn_month,
    COUNT(*) AS txn_count,
    SUM(CASE WHEN direction = 'in' THEN 1 ELSE 0 END) AS in_count,
    SUM(CASE WHEN direction = 'out' THEN 1 ELSE 0 END) AS out_count,
    SUM(CASE WHEN direction = 'in' THEN amount_num ELSE 0 END) AS in_volume,
    SUM(CASE WHEN direction = 'out' THEN amount_num ELSE 0 END) AS out_volume,
    AVG(amount_num) AS avg_amount,
    MAX(amount_num) AS max_amount
  FROM typed
  WHERE txn_month IS NOT NULL
  GROUP BY txn_month
),
ranked AS (
  SELECT
    *,
    AVG(out_volume) OVER () AS avg_monthly_out_volume,
    AVG(txn_count) OVER () AS avg_monthly_txn_count
  FROM monthly
)
SELECT
  txn_month,
  txn_count,
  in_count,
  out_count,
  in_volume,
  out_volume,
  avg_amount,
  max_amount,
  CASE WHEN avg_monthly_out_volume > 0 THEN out_volume / avg_monthly_out_volume ELSE NULL END AS out_volume_vs_avg,
  CASE WHEN avg_monthly_txn_count > 0 THEN txn_count / avg_monthly_txn_count ELSE NULL END AS txn_count_vs_avg
FROM ranked
ORDER BY txn_month DESC
LIMIT {{ limit }};
