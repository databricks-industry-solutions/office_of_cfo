WITH by_bu AS (
  SELECT `Business Unit` AS business_unit, MEASURE(`Token Spend`) AS token_spend,
         MEASURE(`Token Budget To Date`) AS token_budget
  FROM office_of_cfo.capmarkets_serving.mv_ai_roi
  WHERE `Period` BETWEEN (SELECT concat(left((SELECT CASE WHEN right(value, 2) = '01' THEN concat(CAST(CAST(left(value, 4) AS INT) - 1 AS STRING), '-12') ELSE concat(left(value, 4), '-', lpad(CAST(CAST(right(value, 2) AS INT) - 1 AS STRING), 2, '0')) END FROM office_of_cfo.capmarkets_serving.ai_roi_settings WHERE key = 'open_period'), 4), '-01'))
    AND (SELECT CASE WHEN right(value, 2) = '01' THEN concat(CAST(CAST(left(value, 4) AS INT) - 1 AS STRING), '-12') ELSE concat(left(value, 4), '-', lpad(CAST(CAST(right(value, 2) AS INT) - 1 AS STRING), 2, '0')) END FROM office_of_cfo.capmarkets_serving.ai_roi_settings WHERE key = 'open_period')
  GROUP BY ALL
)
SELECT business_unit, ROUND(token_spend, 0) AS token_spend_usd, ROUND(token_budget, 0) AS token_budget_usd,
       ROUND(token_spend - token_budget, 0) AS variance_usd,
       ROUND((token_spend - token_budget) / NULLIF(token_budget, 0), 3) AS variance_share
FROM by_bu
ORDER BY variance_usd DESC
