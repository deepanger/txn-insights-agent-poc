WITH typed AS (
  SELECT
    DATE_TRUNC(
      'day',
      COALESCE(
        TRY_CAST(txn_dt AS TIMESTAMP),
        TRY_STRPTIME(CAST(txn_dt AS VARCHAR), '%Y/%m/%d %H:%M')
      )
    ) AS txn_day,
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
)
SELECT
  txn_day,
  COUNT(*) AS txn_count,
  SUM(amount_num) AS total_amount,
  MAX(amount_num) AS max_amount,
  SUM(CASE WHEN direction = 'in' THEN 1 ELSE 0 END) AS in_count,
  SUM(CASE WHEN direction = 'out' THEN 1 ELSE 0 END) AS out_count,
  SUM(CASE WHEN direction = 'in' THEN amount_num ELSE 0 END) AS in_volume,
  SUM(CASE WHEN direction = 'out' THEN amount_num ELSE 0 END) AS out_volume
FROM typed
WHERE txn_day IS NOT NULL
GROUP BY txn_day
ORDER BY txn_day DESC
LIMIT {{ limit }};
