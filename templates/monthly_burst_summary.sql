WITH base AS (
  SELECT
    COALESCE(
      TRY_CAST(txn_dt AS TIMESTAMP),
      TRY_STRPTIME(CAST(txn_dt AS VARCHAR), '%Y/%m/%d %H:%M')
    ) AS txn_ts,
    TRY_CAST(amount AS DOUBLE) AS amount_num,
    counter_party,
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
    AND direction = 'out'
    AND TRY_CAST(amount AS DOUBLE) IS NOT NULL
),
bucketed AS (
  SELECT
    STRFTIME(txn_ts, '%Y-%m') AS txn_month,
    FLOOR(EXTRACT(epoch FROM txn_ts) / ({{ window_minutes }} * 60)) AS bucket_id,
    amount_num,
    counter_party
  FROM base
  WHERE txn_ts IS NOT NULL
),
burst_windows AS (
  SELECT
    txn_month,
    bucket_id,
    COUNT(*) AS txn_count,
    SUM(amount_num) AS total_amount,
    MAX(amount_num) AS max_single_amount,
    COUNT(DISTINCT counter_party) AS counterparty_count
  FROM bucketed
  GROUP BY txn_month, bucket_id
  HAVING COUNT(*) >= {{ min_txn_count }}
     AND SUM(amount_num) >= {{ min_total_amount }}
     AND MAX(amount_num) <= {{ single_txn_cap }}
)
SELECT
  txn_month,
  COUNT(*) AS burst_bucket_count,
  SUM(txn_count) AS burst_txn_count,
  SUM(total_amount) AS burst_total_amount,
  MAX(txn_count) AS max_bucket_txn_count,
  MAX(total_amount) AS max_bucket_total_amount,
  AVG(counterparty_count) AS avg_burst_counterparty_count
FROM burst_windows
GROUP BY txn_month
ORDER BY txn_month DESC
LIMIT {{ limit }};
