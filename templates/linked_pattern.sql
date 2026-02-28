WITH typed AS (
  SELECT
    txn_id,
    customer_id,
    txn_dt,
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
grouped AS (
  SELECT
    counter_party,
    ROUND(amount_num * (1 / {{ tolerance_ratio }})) AS amount_bucket,
    COUNT(*) AS repeat_count
  FROM typed
  WHERE amount_num IS NOT NULL
  GROUP BY counter_party, amount_bucket
  HAVING COUNT(*) >= {{ min_repeat }}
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
  g.repeat_count
FROM typed t
JOIN grouped g
  ON t.counter_party = g.counter_party
 AND ROUND(t.amount_num * (1 / {{ tolerance_ratio }})) = g.amount_bucket
ORDER BY g.repeat_count DESC, t.amount_num DESC
LIMIT {{ limit }};
