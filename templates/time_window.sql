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
  AND TRY_STRPTIME(t.txn_dt, '%Y/%m/%d %H:%M') >= NOW() - INTERVAL '{{ window_days }} days'
ORDER BY TRY_STRPTIME(t.txn_dt, '%Y/%m/%d %H:%M') DESC
LIMIT {{ limit }};
