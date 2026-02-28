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
  AND TRY_CAST(t.amount AS DOUBLE) >= {{ min_amount }}
ORDER BY TRY_CAST(t.amount AS DOUBLE) DESC
LIMIT {{ limit }};
