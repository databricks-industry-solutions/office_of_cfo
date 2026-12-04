WITH by_bu AS (
  SELECT `Business Unit` AS business_unit, MEASURE(`Token Spend`) AS token_spend,
         MEASURE(`Return on Tokens Used`) AS return_all,
         MEASURE(`Return on Tokens Used Floor`) AS return_floor
  FROM office_of_cfo.capmarkets_serving.mv_ai_roi
  WHERE `Period` BETWEEN (SELECT concat(left((SELECT CASE WHEN right(value, 2) = '01' THEN concat(CAST(CAST(left(value, 4) AS INT) - 1 AS STRING), '-12') ELSE concat(left(value, 4), '-', lpad(CAST(CAST(right(value, 2) AS INT) - 1 AS STRING), 2, '0')) END FROM office_of_cfo.capmarkets_serving.ai_roi_settings WHERE key = 'open_period'), 4), '-01'))
    AND (SELECT CASE WHEN right(value, 2) = '01' THEN concat(CAST(CAST(left(value, 4) AS INT) - 1 AS STRING), '-12') ELSE concat(left(value, 4), '-', lpad(CAST(CAST(right(value, 2) AS INT) - 1 AS STRING), 2, '0')) END FROM office_of_cfo.capmarkets_serving.ai_roi_settings WHERE key = 'open_period')
  GROUP BY ALL
)
SELECT business_unit, ROUND(token_spend, 0) AS token_spend_usd,
       ROUND(return_all, 3) AS return_on_token_spend, ROUND(return_floor, 3) AS return_measured_only
FROM by_bu
ORDER BY return_floor
