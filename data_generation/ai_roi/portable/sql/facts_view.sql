-- ai_roi_facts: one conformed fact view over the module's tables; the API, the metric view and
-- Genie read it. Columns that don't apply to a fact are NULL. Region and legal entity come from
-- the org dimension (read only). Rendered by render.py: the braced names are table names.
-- forecast: a month after the latest month in the token ledger (the open period), so only budget
-- and plan rows can be forecast; "to date" measures leave them out.
-- target_ratio: the return target on the row's spend ($ of benefits per $1 of token spend): its project's,
-- else its business unit's, else the default (ai_roi_targets). Every row carries it; the target measures
-- weight it by token spend, so any scope above a unit rolls its units' targets up.
CREATE OR REPLACE VIEW {target} AS
WITH facts AS (
  SELECT 'token' AS fact_kind, l.period, l.business_unit_id, l.business_line, l.project_code,
         l.source, l.method, l.bu_assigned, l.account_code,
         CAST(NULL AS STRING) AS benefit_type, CAST(NULL AS STRING) AS benefit_subtype,
         CAST(NULL AS BOOLEAN) AS benefit_counts, CAST(NULL AS STRING) AS evidence_level,
         CAST(NULL AS STRING) AS validation_status, 'actual' AS scenario,
         CAST(NULL AS STRING) AS capex_opex, CAST(NULL AS STRING) AS cost_category,
         CAST(NULL AS STRING) AS budget_row_kind, CAST(NULL AS BOOLEAN) AS flagged,
         l.usage_period <> l.period AS prior_period_correction,       -- recognised after its usage month
         CAST(NULL AS BOOLEAN) AS shared_project_cost,
         l.model, l.provider, l.tokens, l.amount_usd
  FROM {token_ledger} l
  UNION ALL
  SELECT 'budget', b.period, b.business_unit_id, b.business_line, b.project_code,
         NULL, NULL, NULL, b.account_code,
         NULL, NULL, NULL, NULL, NULL, 'budget', NULL, NULL, b.row_kind, NULL, NULL, NULL,
         NULL, NULL, NULL, b.budget_usd
  FROM {token_budget} b
  UNION ALL
  SELECT 'benefit', e.counted_period, e.business_unit_id, e.business_line, e.project_code,
         NULL, NULL, NULL, e.affected_account,
         e.benefit_type, e.benefit_subtype,
         coalesce((e.benefit_type IN ('revenue_uplift', 'cost_reduction')
                   OR e.benefit_subtype IN ('headcount_reduction', 'hiring_savings'))
                  AND coalesce(e.validation_status, '') <> 'rejected', false),     -- never NULL
         e.evidence_level, e.validation_status, e.scenario, NULL, NULL, NULL, e.flagged, NULL, NULL,
         NULL, NULL, NULL, e.benefit_amount
  FROM {benefits} e
  UNION ALL
  SELECT 'project_cost', c.period, c.business_unit_id, c.business_line, c.project_code,
         NULL, NULL, NULL, c.gl_account,                 -- bu_assigned is a token-spend notion only
         NULL, NULL, NULL, NULL, NULL, c.scenario, c.capex_opex, c.cost_category, NULL, NULL,
         NULL, c.is_shared,
         NULL, NULL, NULL, c.amount_usd
  FROM {project_cost} c
)
SELECT f.fact_kind, f.period, f.business_unit_id, o.business_unit_name, o.region,
       o.legal_entity_id, o.legal_entity_name, f.business_line, f.project_code, p.project_name,
       f.source, f.method, f.bu_assigned, f.account_code,
       f.benefit_type, f.benefit_subtype, f.benefit_counts, f.evidence_level, f.validation_status,
       f.scenario, f.capex_opex, f.cost_category, f.budget_row_kind, f.flagged,
       f.prior_period_correction, f.shared_project_cost,
       coalesce(p.has_project_cost, false) AS project_has_cost,
       f.period > (SELECT max(period) FROM {token_ledger}) AS forecast,
       coalesce(tp.target_ratio, tb.target_ratio,
                (SELECT max(target_ratio) FROM {targets} WHERE target_level = 'default')) AS target_ratio,
       f.model, f.provider, f.tokens, f.amount_usd
FROM facts f
LEFT JOIN {project_table} p ON p.project_code = f.project_code
LEFT JOIN {dim_org} o ON o.business_unit_id = f.business_unit_id
LEFT JOIN {targets} tp ON tp.target_level = 'project' AND tp.target_key = f.project_code
LEFT JOIN {targets} tb ON tb.target_level = 'business_unit' AND tb.target_key = f.business_unit_id
