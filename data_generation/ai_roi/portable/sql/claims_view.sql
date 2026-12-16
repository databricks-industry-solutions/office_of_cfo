-- ai_roi_claims: every benefit claim as finance has decided it, with its measured-change check.
-- - Claims: ai_roi_benefits (loaded or seeded) and ai_roi_submitted_benefits (entered in the app).
-- - Decisions: the app's sign-off appends them to ai_roi_benefit_decisions (approve / decline, with any
--   change to the amount or evidence); the latest per claim wins.
-- - Check (spec "No double counting"), from the GL only, for every claim however it arrived:
--   cost claims (an account): the account x BU baseline (mean of the three months before the earliest
--   first spend, in that BU, of the projects claiming on it) less the month's actual, floored at zero;
--   revenue uplift: the BU's revenue over its baseline (the three months before its first project
--   spend, never before the GL's fourth month), at the claim's margin. Headroom: that measured change
--   less the other approved claims on the same cell. An undecided claim above its headroom is flagged
--   (so is one its source flagged); a decided claim is not: finance has resolved it.
-- - Counted period: a claim decided after its month's close deadline (close_day of the next month) counts in the
--   month it was decided in (at the latest the open period, the month in close), as late billing does for cost, so
--   a closed month's reported benefits stop moving. Decisions made in the app are late for any month before the
--   open period. The check above stays on the claim's own month. Undecided claims stay in their own.
-- The facts view reads this view. Rendered by render.py: braced names are table names; {gl_where} is
-- the AI cost GL filter (or nothing).
CREATE OR REPLACE VIEW {target} AS
WITH claimed AS (
  SELECT benefit_id, period, project_code, business_unit_id, business_line, benefit_type, benefit_subtype,
         scenario, evidence_level, revenue_amount, margin_rate, benefit_amount, fte, hours, affected_account,
         baseline_amount, flagged, flag_reason, validation_status, validated_by, validated_at, validation_note,
         CAST(NULL AS STRING) AS submitted_by, CAST(NULL AS TIMESTAMP) AS submitted_at
  FROM {benefits}
  UNION ALL
  SELECT benefit_id, period, project_code, business_unit_id, business_line, benefit_type, benefit_subtype,
         scenario, evidence_level, revenue_amount, margin_rate, benefit_amount, fte, hours, affected_account,
         baseline_amount, flagged, flag_reason, validation_status, validated_by, validated_at, validation_note,
         submitted_by, submitted_at
  FROM {submitted}
),
latest AS (
  SELECT benefit_id, decision, benefit_amount, evidence_level, note, decided_by, decided_at,
         row_number() OVER (PARTITION BY benefit_id ORDER BY decided_at DESC, decision_id DESC) AS rn
  FROM {decisions}
),
decided AS (
  SELECT b.*, d.benefit_id IS NOT NULL AS decided_in_app,
         coalesce(d.decision, b.validation_status) AS status,
         coalesce(d.benefit_amount, b.benefit_amount) AS amount,
         coalesce(d.evidence_level, b.evidence_level) AS evidence,
         d.decision AS app_decision, d.benefit_amount AS app_amount, d.note AS app_note,
         d.decided_by AS app_by, d.decided_at AS app_at,
         b.scenario = 'realised' AND coalesce(coalesce(d.decision, b.validation_status), '') <> 'rejected'
           AND (b.benefit_type IN ('revenue_uplift', 'cost_reduction')
                OR b.benefit_subtype IN ('headcount_reduction', 'hiring_savings')) AS counts,
         CASE WHEN b.affected_account IS NOT NULL THEN 'account'
              WHEN b.benefit_type = 'revenue_uplift' THEN 'uplift' END AS cell_kind
  FROM claimed b
  LEFT JOIN latest d ON d.benefit_id = b.benefit_id AND d.rn = 1 AND b.scenario = 'realised'
),
gl AS (
  SELECT period, business_unit_id, account_code,
         SUM(CASE WHEN dr_cr = 'D' THEN amount ELSE -amount END) AS amount
  FROM {gl}{gl_where}
  GROUP BY period, business_unit_id, account_code
),
first_spend AS (
  SELECT project_code, business_unit_id, min(period) AS first_period
  FROM {token_ledger} WHERE project_code IS NOT NULL GROUP BY project_code, business_unit_id
),
account_start AS (                            -- per account x BU: the earliest first spend of its claimants
  SELECT c.affected_account, c.business_unit_id, min(coalesce(f.first_period, p.launch_period)) AS start_period
  FROM decided c
  LEFT JOIN first_spend f ON f.project_code = c.project_code AND f.business_unit_id = c.business_unit_id
  LEFT JOIN {project_table} p ON p.project_code = c.project_code
  WHERE c.counts AND c.cell_kind = 'account'
  GROUP BY c.affected_account, c.business_unit_id
),
gl_floor AS (
  SELECT date_format(add_months(to_date(concat(min(period), '-01')), 3), 'yyyy-MM') AS floor_period FROM gl
),
uplift_start AS (                             -- per BU: its first project spend, never before the GL's 4th month
  SELECT f.business_unit_id, greatest(min(f.first_period), max(g.floor_period)) AS start_period
  FROM first_spend f CROSS JOIN gl_floor g GROUP BY f.business_unit_id
),
account_base AS (
  SELECT s.affected_account, s.business_unit_id,
         coalesce(SUM(g.amount), 0) / 3 AS baseline
  FROM account_start s
  LEFT JOIN gl g ON g.account_code = s.affected_account AND g.business_unit_id = s.business_unit_id
   AND g.period IN (date_format(add_months(to_date(concat(s.start_period, '-01')), -3), 'yyyy-MM'),
                    date_format(add_months(to_date(concat(s.start_period, '-01')), -2), 'yyyy-MM'),
                    date_format(add_months(to_date(concat(s.start_period, '-01')), -1), 'yyyy-MM'))
  GROUP BY s.affected_account, s.business_unit_id
),
revenue AS (
  SELECT period, business_unit_id, -SUM(amount) AS revenue FROM gl
  WHERE account_code IN ('40000', '41000') GROUP BY period, business_unit_id
),
uplift_base AS (
  SELECT s.business_unit_id, coalesce(SUM(r.revenue), 0) / 3 AS baseline
  FROM uplift_start s
  LEFT JOIN revenue r ON r.business_unit_id = s.business_unit_id
   AND r.period IN (date_format(add_months(to_date(concat(s.start_period, '-01')), -3), 'yyyy-MM'),
                    date_format(add_months(to_date(concat(s.start_period, '-01')), -2), 'yyyy-MM'),
                    date_format(add_months(to_date(concat(s.start_period, '-01')), -1), 'yyyy-MM'))
  GROUP BY s.business_unit_id
),
measured AS (                                 -- the measured change per check cell, in claim terms
  SELECT c.benefit_id,
         CASE WHEN c.cell_kind = 'account'
              THEN greatest(ab.baseline - coalesce(ga.amount, 0), 0)
              ELSE greatest(coalesce(rv.revenue, 0) - ub.baseline, 0)
                   * max(c.margin_rate) OVER (PARTITION BY c.business_unit_id, c.period, c.cell_kind) END
           AS measured_change
  FROM decided c
  LEFT JOIN account_base ab ON ab.affected_account = c.affected_account AND ab.business_unit_id = c.business_unit_id
  LEFT JOIN gl ga ON ga.account_code = c.affected_account AND ga.business_unit_id = c.business_unit_id
   AND ga.period = c.period
  LEFT JOIN uplift_base ub ON ub.business_unit_id = c.business_unit_id
  LEFT JOIN revenue rv ON rv.business_unit_id = c.business_unit_id AND rv.period = c.period
  WHERE c.counts AND c.cell_kind IS NOT NULL
),
checked AS (                                  -- headroom: what the GL shows less the other approved claims
  SELECT c.benefit_id, m.measured_change,
         greatest(m.measured_change
                  - coalesce(SUM(CASE WHEN c.status = 'validated' THEN c.amount END)
                               OVER (PARTITION BY c.cell_kind, c.affected_account, c.business_unit_id, c.period), 0)
                  + CASE WHEN c.status = 'validated' THEN c.amount ELSE 0 END, 0) AS headroom
  FROM decided c JOIN measured m ON m.benefit_id = c.benefit_id
)
SELECT c.benefit_id, c.period, c.project_code, c.business_unit_id, c.business_line, c.benefit_type,
       c.benefit_subtype, c.scenario, c.evidence AS evidence_level,
       CASE WHEN c.app_amount IS NOT NULL AND c.margin_rate > 0
            THEN CAST(c.app_amount / c.margin_rate AS DECIMAL(18,2)) ELSE c.revenue_amount END AS revenue_amount,
       c.margin_rate,
       CAST(c.amount AS DECIMAL(18,2)) AS benefit_amount,
       CASE WHEN c.app_amount IS NOT NULL AND c.fte IS NOT NULL AND c.benefit_amount <> 0
            THEN CAST(c.fte * c.app_amount / c.benefit_amount AS DECIMAL(9,2)) ELSE c.fte END AS fte,
       c.hours, c.affected_account, c.baseline_amount,
       CAST(k.measured_change AS DECIMAL(18,2)) AS measured_change,
       CAST(k.headroom AS DECIMAL(18,2)) AS measured_headroom,
       c.scenario = 'realised' AND NOT c.decided_in_app AND c.status = 'pending'
         AND (c.flagged OR coalesce(c.amount > k.headroom + 1, false)) AS flagged,
       CASE WHEN c.scenario = 'realised' AND NOT c.decided_in_app AND c.status = 'pending'
                 AND (c.flagged OR coalesce(c.amount > k.headroom + 1, false))
            THEN coalesce(c.flag_reason, 'exceeds measured change') END AS flag_reason,
       c.status AS validation_status,
       coalesce(c.app_by, c.validated_by) AS validated_by,
       coalesce(c.app_at, c.validated_at) AS validated_at,
       CASE WHEN c.decided_in_app THEN c.app_note ELSE c.validation_note END AS validation_note,
       c.benefit_amount AS submitted_amount, c.evidence_level AS submitted_evidence_level,
       c.decided_in_app, c.submitted_by, c.submitted_at,
       CASE WHEN c.scenario = 'realised' AND c.status = 'validated' AND c.period < {open_period}
                 AND (c.decided_in_app
                      OR coalesce(c.app_at, c.validated_at)
                         >= CAST(date_add(add_months(CAST(concat(c.period, '-01') AS DATE), 1), {close_day}) AS TIMESTAMP))
            THEN CASE WHEN c.decided_in_app THEN {open_period}
                      ELSE least({open_period}, left(CAST(CAST(c.validated_at AS DATE) AS STRING), 7)) END
            ELSE c.period END AS counted_period
FROM decided c
LEFT JOIN checked k ON k.benefit_id = c.benefit_id
