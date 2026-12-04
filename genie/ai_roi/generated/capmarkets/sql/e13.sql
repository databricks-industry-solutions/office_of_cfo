SELECT vendor, account_code, business_unit_id,
       ROUND(SUM(CASE WHEN dr_cr = 'D' THEN amount ELSE -amount END), 0) AS net_debit_usd
FROM office_of_cfo.capmarkets_serving.ai_roi_proposed_journals
WHERE period = (SELECT value FROM office_of_cfo.capmarkets_serving.ai_roi_settings WHERE key = 'open_period') AND journal_kind = 'accrual'
GROUP BY ALL
ORDER BY net_debit_usd DESC
