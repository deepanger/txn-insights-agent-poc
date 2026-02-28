WITH base AS (
  SELECT
    txn_id,
    customer_id,
    COALESCE(
      TRY_CAST(txn_dt AS TIMESTAMP),
      TRY_STRPTIME(CAST(txn_dt AS VARCHAR), '%Y/%m/%d %H:%M')
    ) AS txn_ts,
    TRY_CAST(amount AS DOUBLE) AS amount_num,
    counter_party,
    txn_type,
    direction,
    is_laundering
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
    {% if target_month %}
    AND STRFTIME(
      COALESCE(
        TRY_CAST(txn_dt AS TIMESTAMP),
        TRY_STRPTIME(CAST(txn_dt AS VARCHAR), '%Y/%m/%d %H:%M')
      ),
      '%Y-%m'
    ) = '{{ target_month }}'
    {% endif %}
),
bucketed AS (
  SELECT
    DATE_TRUNC('minute', txn_ts) AS txn_minute,
    FLOOR(EXTRACT(epoch FROM txn_ts) / ({{ window_minutes }} * 60)) AS bucket_id,
    txn_id,
    amount_num,
    counter_party,
    txn_type,
    direction,
    is_laundering
  FROM base
),
agg AS (
  SELECT
    bucket_id,
    MIN(txn_minute) AS window_start,
    MAX(txn_minute) AS window_end,
    COUNT(*) AS txn_count,
    SUM(amount_num) AS total_amount,
    MAX(amount_num) AS max_single_amount,
    COUNT(DISTINCT counter_party) AS counterparty_count
  FROM bucketed
  GROUP BY bucket_id
)
SELECT
  b.txn_id,
  '{{ customer_id }}' AS customer_id,
  a.window_start AS txn_dt,
  b.amount_num AS amount,
  b.counter_party,
  b.txn_type,
  b.direction,
  b.is_laundering,
  a.window_start,
  a.window_end,
  a.txn_count,
  a.total_amount,
  a.max_single_amount,
  a.counterparty_count
FROM bucketed b
JOIN agg a USING (bucket_id)
WHERE a.txn_count >= {{ min_txn_count }}
  AND a.total_amount >= {{ min_total_amount }}
  AND a.max_single_amount <= {{ single_txn_cap }}
ORDER BY a.total_amount DESC, a.txn_count DESC, a.window_start DESC
LIMIT {{ limit }};
