SELECT ROUND(MEASURE(`AI OpEx`) + MEASURE(`AI CapEx`), 0) AS ai_spend_all_in_usd,
       ROUND(MEASURE(`Token Spend`), 0) AS token_spend_usd,
       ROUND(MEASURE(`Realised Benefits`), 0) AS realised_benefits_usd,
       ROUND(MEASURE(`Realised Benefits Floor`) / NULLIF(MEASURE(`Realised Benefits`), 0), 3)
         AS measured_or_signed_off_share,
       ROUND(MEASURE(`Net AI Return`), 0) AS net_ai_return_usd,
       ROUND(MEASURE(`Return on Tokens Used`), 3) AS return_on_token_spend
FROM office_of_cfo.capmarkets_serving.mv_ai_roi
WHERE `Period` BETWEEN (SELECT concat(left((SELECT CASE WHEN right(value, 2) = '01' THEN concat(CAST(CAST(left(value, 4) AS INT) - 1 AS STRING), '-12') ELSE concat(left(value, 4), '-', lpad(CAST(CAST(right(value, 2) AS INT) - 1 AS STRING), 2, '0')) END FROM office_of_cfo.capmarkets_serving.ai_roi_settings WHERE key = 'open_period'), 4), '-01'))
  AND (SELECT CASE WHEN right(value, 2) = '01' THEN concat(CAST(CAST(left(value, 4) AS INT) - 1 AS STRING), '-12') ELSE concat(left(value, 4), '-', lpad(CAST(CAST(right(value, 2) AS INT) - 1 AS STRING), 2, '0')) END FROM office_of_cfo.capmarkets_serving.ai_roi_settings WHERE key = 'open_period')
