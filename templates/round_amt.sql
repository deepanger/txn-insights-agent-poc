SELECT
  txn_id,
  customer_id,
  txn_dt,
  amount,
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
)
AS t
WHERE t.customer_id = '{{ customer_id }}'
  AND TRY_CAST(t.amount AS DOUBLE) >= {{ min_amount }}
  AND TRY_CAST(t.amount AS DOUBLE) = FLOOR(TRY_CAST(t.amount AS DOUBLE))
  {% if target_month %}
  AND STRFTIME(
    COALESCE(
      TRY_CAST(t.txn_dt AS TIMESTAMP),
      TRY_STRPTIME(CAST(t.txn_dt AS VARCHAR), '%Y/%m/%d %H:%M')
    ),
    '%Y-%m'
  ) = '{{ target_month }}'
  {% endif %}
ORDER BY COALESCE(
  TRY_CAST(t.txn_dt AS TIMESTAMP),
  TRY_STRPTIME(CAST(t.txn_dt AS VARCHAR), '%Y/%m/%d %H:%M')
) DESC
LIMIT {{ limit }};
