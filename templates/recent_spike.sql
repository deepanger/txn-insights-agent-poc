WITH typed AS (
  SELECT
    txn_id,
    customer_id,
    txn_dt,
    TRY_CAST(amount AS DOUBLE) AS amount_num,
    counter_party,
    txn_type,
    direction,
    is_laundering,
    DATE_TRUNC(
      'day',
      COALESCE(
        TRY_CAST(txn_dt AS TIMESTAMP),
        TRY_STRPTIME(CAST(txn_dt AS VARCHAR), '%Y/%m/%d %H:%M')
      )
    ) AS txn_day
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
daily AS (
  SELECT
    txn_day,
    SUM(amount_num) AS day_total
  FROM typed
  WHERE txn_day IS NOT NULL
  GROUP BY txn_day
),
stats AS (
  SELECT AVG(day_total) AS avg_day_total
  FROM daily
)
SELECT
  t.txn_id,
  t.customer_id,
  t.txn_dt,
  t.amount_num AS amount,
  t.counter_party,
  t.txn_type,
  t.direction,
  t.is_laundering,
  d.day_total,
  s.avg_day_total
FROM typed t
JOIN daily d USING (txn_day)
JOIN stats s ON TRUE
WHERE s.avg_day_total IS NOT NULL
  AND d.day_total >= s.avg_day_total * {{ spike_multiplier }}
ORDER BY d.day_total DESC, t.amount_num DESC
LIMIT {{ limit }};
