WITH typed AS (
  SELECT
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
  COUNT(*) AS txn_count,
  SUM(CASE WHEN direction = 'in' THEN 1 ELSE 0 END) AS in_count,
  SUM(CASE WHEN direction = 'out' THEN 1 ELSE 0 END) AS out_count,
  SUM(CASE WHEN direction = 'in' THEN amount_num ELSE 0 END) AS in_volume,
  SUM(CASE WHEN direction = 'out' THEN amount_num ELSE 0 END) AS out_volume,
  CASE
    WHEN SUM(CASE WHEN direction = 'in' THEN 1 ELSE 0 END) = 0 THEN NULL
    ELSE
      SUM(CASE WHEN direction = 'out' THEN 1 ELSE 0 END)::DOUBLE
      / NULLIF(SUM(CASE WHEN direction = 'in' THEN 1 ELSE 0 END), 0)
  END AS out_in_count_ratio,
  CASE
    WHEN SUM(CASE WHEN direction = 'in' THEN amount_num ELSE 0 END) = 0 THEN NULL
    ELSE
      SUM(CASE WHEN direction = 'out' THEN amount_num ELSE 0 END)
      / NULLIF(SUM(CASE WHEN direction = 'in' THEN amount_num ELSE 0 END), 0)
  END AS out_in_volume_ratio
FROM typed;
