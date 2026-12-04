SELECT `Period` AS period, `Forecast Month` AS forecast_month,
       ROUND(MEASURE(`Token Spend`), 0) AS token_spend_usd,
       ROUND(MEASURE(`Token Budget`), 0) AS token_budget_usd
FROM office_of_cfo.capmarkets_serving.mv_ai_roi
GROUP BY ALL
ORDER BY period
