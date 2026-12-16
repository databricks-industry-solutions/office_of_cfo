WITH by_bu AS (
  SELECT `Business Unit` AS business_unit, MEASURE(`Token Spend`) AS token_spend,
         MEASURE(`No-project Spend`) AS no_project_spend, MEASURE(`Unallocated Spend`) AS unallocated_spend
  FROM office_of_cfo.capmarkets_serving.mv_ai_roi
  WHERE `Period` BETWEEN (SELECT concat(left((SELECT CASE WHEN right(value, 2) = '01' THEN concat(CAST(CAST(left(value, 4) AS INT) - 1 AS STRING), '-12') ELSE concat(left(value, 4), '-', lpad(CAST(CAST(right(value, 2) AS INT) - 1 AS STRING), 2, '0')) END FROM office_of_cfo.capmarkets_serving.ai_roi_settings WHERE key = 'open_period'), 4), '-01'))
    AND (SELECT CASE WHEN right(value, 2) = '01' THEN concat(CAST(CAST(left(value, 4) AS INT) - 1 AS STRING), '-12') ELSE concat(left(value, 4), '-', lpad(CAST(CAST(right(value, 2) AS INT) - 1 AS STRING), 2, '0')) END FROM office_of_cfo.capmarkets_serving.ai_roi_settings WHERE key = 'open_period')
  GROUP BY ALL
)
SELECT business_unit, ROUND(token_spend, 0) AS token_spend_usd,
       ROUND(no_project_spend, 0) AS no_desk_code_usd,
       ROUND(no_project_spend / NULLIF(token_spend, 0), 3) AS no_desk_code_share,
       ROUND(unallocated_spend, 0) AS unallocated_usd
FROM by_bu
WHERE no_project_spend > 0 OR unallocated_spend > 0
ORDER BY no_project_spend + unallocated_spend DESC
