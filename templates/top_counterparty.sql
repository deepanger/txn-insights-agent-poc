SELECT
  counter_party,
  COUNT(*) AS txn_count,
  SUM(TRY_CAST(amount AS DOUBLE)) AS total_amount,
  AVG(TRY_CAST(amount AS DOUBLE)) AS avg_amount,
  SUM(CASE WHEN direction = 'out' THEN 1 ELSE 0 END) AS out_count
FROM read_csv(
  '{{ transactions_path }}',
  header=true,
  delim=',',
  strict_mode=false,
  ignore_errors=true,
  null_padding=true
) t
WHERE t.customer_id = '{{ customer_id }}'
GROUP BY counter_party
ORDER BY txn_count DESC, total_amount DESC
LIMIT {{ top_n }};
