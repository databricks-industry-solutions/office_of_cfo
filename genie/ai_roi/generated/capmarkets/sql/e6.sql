SELECT ROUND(MEASURE(`Realised Benefits`), 0) AS approved_benefits_usd,
       ROUND(MEASURE(`Realised Benefits Floor`), 0) AS approved_metered_or_attested_usd,
       ROUND(MEASURE(`Realised Benefits Pending`), 0) AS pending_review_usd,
       ROUND(MEASURE(`Flagged Benefits`), 0) AS flagged_usd
FROM office_of_cfo.capmarkets_serving.mv_ai_roi
WHERE `Period` BETWEEN (SELECT concat(left((SELECT CASE WHEN right(value, 2) = '01' THEN concat(CAST(CAST(left(value, 4) AS INT) - 1 AS STRING), '-12') ELSE concat(left(value, 4), '-', lpad(CAST(CAST(right(value, 2) AS INT) - 1 AS STRING), 2, '0')) END FROM office_of_cfo.capmarkets_serving.ai_roi_settings WHERE key = 'open_period'), 4), '-01'))
  AND (SELECT CASE WHEN right(value, 2) = '01' THEN concat(CAST(CAST(left(value, 4) AS INT) - 1 AS STRING), '-12') ELSE concat(left(value, 4), '-', lpad(CAST(CAST(right(value, 2) AS INT) - 1 AS STRING), 2, '0')) END FROM office_of_cfo.capmarkets_serving.ai_roi_settings WHERE key = 'open_period')
