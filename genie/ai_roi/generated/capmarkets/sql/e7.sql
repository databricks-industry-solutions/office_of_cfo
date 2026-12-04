SELECT b.benefit_id, b.period, p.project_name AS desk, b.business_unit_id, b.benefit_type,
       b.evidence_level, ROUND(b.benefit_amount, 0) AS benefit_usd, b.affected_account,
       ROUND(b.baseline_amount, 0) AS baseline_usd, b.flag_reason, b.validation_status
FROM office_of_cfo.capmarkets_serving.ai_roi_benefits b
LEFT JOIN office_of_cfo.capmarkets_serving.ai_roi_project p ON p.project_code = b.project_code
WHERE b.scenario = 'realised' AND b.flagged
ORDER BY b.benefit_amount DESC
