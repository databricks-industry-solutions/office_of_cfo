SELECT `Month` AS month,
       ROUND(MEASURE(`Token Spend`), 0) AS token_spend_usd,
       ROUND(MEASURE(`AI OpEx`) - MEASURE(`Token Spend`), 0) AS other_opex_usd,
       ROUND(MEASURE(`AI CapEx`), 0) AS ai_capex_usd,
       ROUND(MEASURE(`Realised Benefits`), 0) AS realised_benefits_usd
FROM office_of_cfo.capmarkets_serving.mv_ai_roi
WHERE NOT `Forecast Month`
GROUP BY ALL
ORDER BY month
