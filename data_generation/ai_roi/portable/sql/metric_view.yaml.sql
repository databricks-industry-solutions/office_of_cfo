-- mv_ai_roi: the metric view over ai_roi_facts, for Genie and the dashboards (spec "Headline metrics").
-- Rendered by render.py: the braced names are the facts view and the n/a thresholds.
-- Headline benefits are the claims finance has approved (validated); pending ones are shown apart, and
-- flagged claims wait for finance to resolve them.
-- Ratios are n/a (NULL) below the materiality threshold and for negative spend; net AI return is
-- n/a below the project-cost coverage threshold (no token-only fallback), and n/a "not yet reviewed" (not -100%) when
-- nothing is approved but claims are pending, as in the app.
-- "To Date" budget and plan leave out forecast months, so they compare with actuals over any window.
-- Targets: each dollar of token spend carries its return target (target_ratio), so Target Benefits and
-- Target Return on Tokens Used roll the units' targets up to any scope, weighted by token spend.
CREATE OR REPLACE VIEW {target}
WITH METRICS
LANGUAGE YAML
AS $$
version: 1.1
source: {facts}
dimensions:
  - name: Period
    expr: period
  - name: Month
    expr: to_date(concat(period, '-01'))
  - name: Forecast Month
    expr: forecast
  - name: Business Unit
    expr: business_unit_name
  - name: Business Unit Id
    expr: business_unit_id
  - name: Region
    expr: region
  - name: Legal Entity
    expr: legal_entity_name
  - name: Business Line
    expr: business_line
  - name: Project Code
    expr: project_code
  - name: Project
    expr: project_name
  - name: Source
    expr: source
  - name: Attribution Method
    expr: method
  - name: Benefit Type
    expr: benefit_type
  - name: Benefit Subtype
    expr: benefit_subtype
  - name: Evidence Level
    expr: evidence_level
  - name: Validation Status
    expr: validation_status
  - name: Cost Category
    expr: cost_category
measures:
  - name: Token Spend
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'token'), 0)
  - name: PT Spend
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'token' AND source = 'pt'), 0)
  - name: Pay-per-token Spend
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'token' AND source IN ('hosted', 'external')), 0)
  - name: Unallocated Spend
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'token' AND NOT bu_assigned), 0)
  - name: No-project Spend
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'token' AND project_code IS NULL), 0)
  - name: Token Budget
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'budget'), 0)
  - name: Token Budget To Date
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'budget' AND NOT forecast), 0)
  - name: Realised Benefits
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'benefit' AND scenario = 'realised' AND benefit_counts
      AND validation_status = 'validated' AND NOT flagged), 0)
  - name: Realised Benefits Floor
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'benefit' AND scenario = 'realised' AND benefit_counts
      AND validation_status = 'validated' AND evidence_level IN ('metered', 'attested') AND NOT flagged), 0)
  - name: Realised Benefits Pending
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'benefit' AND scenario = 'realised' AND benefit_counts
      AND validation_status = 'pending' AND NOT flagged), 0)
  - name: Flagged Benefits
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'benefit' AND scenario = 'realised' AND benefit_counts
      AND flagged), 0)
  - name: Planned Benefits
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'benefit' AND scenario = 'plan' AND benefit_counts), 0)
  - name: Planned Benefits To Date
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'benefit' AND scenario = 'plan' AND benefit_counts
      AND NOT forecast), 0)
  - name: AI OpEx
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'token'
      OR (fact_kind = 'project_cost' AND scenario = 'actual' AND capex_opex = 'opex')), 0)
  - name: AI CapEx
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'project_cost' AND scenario = 'actual' AND capex_opex = 'capex'), 0)
  - name: Project Cost Coverage
    expr: COALESCE(SUM(amount_usd) FILTER (WHERE fact_kind = 'token' AND project_has_cost), 0)
      / NULLIF(SUM(amount_usd) FILTER (WHERE fact_kind = 'token'), 0)
  - name: Return on Tokens Used
    expr: CASE WHEN MEASURE(`Token Spend`) >= {materiality_usd}
        AND NOT (MEASURE(`Realised Benefits`) = 0 AND MEASURE(`Realised Benefits Pending`) > 0)
      THEN (MEASURE(`Realised Benefits`) - MEASURE(`Token Spend`)) / MEASURE(`Token Spend`) END
  - name: Return on Tokens Used Floor
    expr: CASE WHEN MEASURE(`Token Spend`) >= {materiality_usd}
      THEN (MEASURE(`Realised Benefits Floor`) - MEASURE(`Token Spend`)) / MEASURE(`Token Spend`) END
  - name: Net AI Return
    expr: CASE WHEN MEASURE(`Project Cost Coverage`) >= {coverage_threshold}
        AND NOT (MEASURE(`Realised Benefits`) = 0 AND MEASURE(`Realised Benefits Pending`) > 0)
      THEN MEASURE(`Realised Benefits`) - MEASURE(`AI OpEx`) END
  - name: Net AI Return Floor
    expr: CASE WHEN MEASURE(`Project Cost Coverage`) >= {coverage_threshold}
      THEN MEASURE(`Realised Benefits Floor`) - MEASURE(`AI OpEx`) END
  - name: Target Benefits
    expr: COALESCE(SUM(amount_usd * target_ratio) FILTER (WHERE fact_kind = 'token'), 0)
  - name: Target Return on Tokens Used
    expr: CASE WHEN MEASURE(`Token Spend`) >= {materiality_usd}
      THEN (MEASURE(`Target Benefits`) - MEASURE(`Token Spend`)) / MEASURE(`Token Spend`) END
  - name: Total Tokens
    expr: COALESCE(SUM(tokens) FILTER (WHERE fact_kind = 'token'), 0)
$$
