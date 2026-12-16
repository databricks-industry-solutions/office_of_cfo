WITH by_project AS (
  SELECT `Project` AS project, MEASURE(`Realised Benefits`) AS realised_benefits,
         MEASURE(`AI OpEx`) AS ai_opex, MEASURE(`AI CapEx`) AS ai_capex,
         MEASURE(`Net AI Return`) AS net_ai_return
  FROM office_of_cfo.software_serving.mv_ai_roi
  WHERE `Period` BETWEEN (SELECT concat(left((SELECT CASE WHEN right(value, 2) = '01' THEN concat(CAST(CAST(left(value, 4) AS INT) - 1 AS STRING), '-12') ELSE concat(left(value, 4), '-', lpad(CAST(CAST(right(value, 2) AS INT) - 1 AS STRING), 2, '0')) END FROM office_of_cfo.software_serving.ai_roi_settings WHERE key = 'open_period'), 4), '-01'))
    AND (SELECT CASE WHEN right(value, 2) = '01' THEN concat(CAST(CAST(left(value, 4) AS INT) - 1 AS STRING), '-12') ELSE concat(left(value, 4), '-', lpad(CAST(CAST(right(value, 2) AS INT) - 1 AS STRING), 2, '0')) END FROM office_of_cfo.software_serving.ai_roi_settings WHERE key = 'open_period')
  GROUP BY ALL
)
SELECT coalesce(project, 'No project code') AS project, ROUND(realised_benefits, 0) AS realised_benefits_usd,
       ROUND(ai_opex, 0) AS ai_opex_usd, ROUND(ai_capex, 0) AS ai_capex_usd,
       ROUND(net_ai_return, 0) AS net_ai_return_usd
FROM by_project
WHERE net_ai_return < 0
ORDER BY net_ai_return
