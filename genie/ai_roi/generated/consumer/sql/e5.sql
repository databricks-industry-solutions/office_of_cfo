WITH by_project AS (
  SELECT `Project` AS project, MEASURE(`Realised Benefits`) AS realised_benefits,
         MEASURE(`Planned Benefits To Date`) AS planned_benefits
  FROM office_of_cfo.consumer_serving.mv_ai_roi
  WHERE `Period` BETWEEN (SELECT concat(left((SELECT CASE WHEN right(value, 2) = '01' THEN concat(CAST(CAST(left(value, 4) AS INT) - 1 AS STRING), '-12') ELSE concat(left(value, 4), '-', lpad(CAST(CAST(right(value, 2) AS INT) - 1 AS STRING), 2, '0')) END FROM office_of_cfo.consumer_serving.ai_roi_settings WHERE key = 'open_period'), 4), '-01'))
    AND (SELECT CASE WHEN right(value, 2) = '01' THEN concat(CAST(CAST(left(value, 4) AS INT) - 1 AS STRING), '-12') ELSE concat(left(value, 4), '-', lpad(CAST(CAST(right(value, 2) AS INT) - 1 AS STRING), 2, '0')) END FROM office_of_cfo.consumer_serving.ai_roi_settings WHERE key = 'open_period')
  GROUP BY ALL
)
SELECT project, ROUND(realised_benefits, 0) AS realised_benefits_usd,
       ROUND(planned_benefits, 0) AS planned_benefits_usd,
       ROUND(realised_benefits / NULLIF(planned_benefits, 0), 3) AS share_of_plan
FROM by_project
WHERE planned_benefits > 0
ORDER BY share_of_plan
