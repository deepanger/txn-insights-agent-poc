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
) AS t
WHERE t.customer_id = '{{ customer_id }}'
QUALIFY
  COALESCE(
    TRY_CAST(t.txn_dt AS TIMESTAMP),
    TRY_STRPTIME(CAST(t.txn_dt AS VARCHAR), '%Y/%m/%d %H:%M')
  ) >= (
    MAX(
      COALESCE(
        TRY_CAST(t.txn_dt AS TIMESTAMP),
        TRY_STRPTIME(CAST(t.txn_dt AS VARCHAR), '%Y/%m/%d %H:%M')
      )
    ) OVER (PARTITION BY t.customer_id)
    - INTERVAL '{{ window_days }} days'
  )
ORDER BY COALESCE(
  TRY_CAST(t.txn_dt AS TIMESTAMP),
  TRY_STRPTIME(CAST(t.txn_dt AS VARCHAR), '%Y/%m/%d %H:%M')
) DESC
LIMIT {{ limit }};
