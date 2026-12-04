-- AI ROI proposed accrual journals, built from the token spend ledger (spec "Token spend and the GL").
-- One balanced accrual per period x BU x business line x account x vendor (Dr expense, Cr 21000),
-- dated at the month end, and its auto-reversal on the first day of M+1. A prior-period correction
-- (recognised after its usage month) gets its own journal. Never posted.
-- Rendered by render.py: the braced names are table names and literals.
WITH
cells AS (
  SELECT period, business_unit_id, business_line, account_code,
         CASE WHEN source = 'external' THEN 'X' ELSE 'D' END AS vendor_code,
         CASE WHEN usage_period <> period THEN usage_period END AS prior_period,
         sum(amount_usd) AS amount
  FROM {ledger_table}
  WHERE period <= '{open_period}'
  GROUP BY ALL
  HAVING sum(amount_usd) <> 0
),
headers AS (
  SELECT period AS ledger_period, period, 'accrual' AS journal_kind,
         business_unit_id, business_line, account_code, vendor_code, prior_period,
         amount AS expense_amount,                                   -- signed: + debits the expense
         last_day(to_date(concat(period, '-01'))) AS entry_date
  FROM cells
  UNION ALL
  SELECT period AS ledger_period,
         date_format(add_months(to_date(concat(period, '-01')), 1), 'yyyy-MM') AS period,
         'reversal' AS journal_kind,
         business_unit_id, business_line, account_code, vendor_code, prior_period,
         -amount AS expense_amount,
         add_months(to_date(concat(period, '-01')), 1) AS entry_date
  FROM cells
),
numbered AS (
  -- the id is the journal's natural key, so a rerun or a later period never renumbers a journal
  SELECT h.*,
         concat('JE-AI-', period, '-', CASE journal_kind WHEN 'accrual' THEN 'A' ELSE 'R' END, '-',
                business_unit_id, '-', account_code, '-', vendor_code, '-',
                upper(substr(md5(concat(business_line, '|', coalesce(prior_period, ''))), 1, 8))) AS je_id
  FROM headers h
),
journals AS (
  SELECT n.*, a.je_id AS reverses_je_id
  FROM numbered n
  LEFT JOIN numbered a
    ON n.journal_kind = 'reversal' AND a.journal_kind = 'accrual'
   AND a.ledger_period = n.ledger_period AND a.business_unit_id = n.business_unit_id
   AND a.business_line = n.business_line AND a.account_code = n.account_code
   AND a.vendor_code = n.vendor_code AND a.prior_period <=> n.prior_period
),
lines AS (
  -- a negative cell (retraction-dominated) is written positive with debit and credit flipped
  SELECT je_id, 1 AS je_line, period, entry_date, account_code, business_unit_id, business_line,
         CASE WHEN expense_amount > 0 THEN 'D' ELSE 'C' END AS dr_cr, abs(expense_amount) AS amount,
         journal_kind, reverses_je_id, ledger_period, vendor_code, prior_period
  FROM journals
  UNION ALL
  SELECT je_id, 2 AS je_line, period, entry_date, '{accrual_account}' AS account_code, business_unit_id, business_line,
         CASE WHEN expense_amount > 0 THEN 'C' ELSE 'D' END AS dr_cr, abs(expense_amount) AS amount,
         journal_kind, reverses_je_id, ledger_period, vendor_code, prior_period
  FROM journals
)
SELECT l.je_id, l.je_line, l.period, l.entry_date, l.account_code, CAST(c.account_id AS BIGINT) AS account_id,
       l.business_unit_id, l.business_line, l.dr_cr, CAST(l.amount AS DECIMAL(18,2)) AS amount,
       '{source_system}' AS source_system,
       concat(CASE WHEN l.journal_kind = 'reversal' AND l.prior_period IS NULL THEN 'Reversal of AI usage accrual'
                   WHEN l.journal_kind = 'reversal' THEN concat('Reversal of prior-period AI usage correction (usage ',
                                                                 l.prior_period, ')')
                   WHEN l.prior_period IS NULL THEN 'AI usage accrual'
                   ELSE concat('Prior-period AI usage correction (usage ', l.prior_period, ')') END,
              ' — ', CASE l.vendor_code WHEN 'X' THEN '{vendor_external}' ELSE '{vendor_databricks}' END)
         AS description,
       CASE l.vendor_code WHEN 'X' THEN '{vendor_external}' ELSE '{vendor_databricks}' END AS vendor,
       l.prior_period, l.journal_kind, l.reverses_je_id, l.ledger_period
FROM lines l
LEFT JOIN {coa_table} c ON c.account_code = l.account_code
