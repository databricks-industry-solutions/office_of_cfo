"""Build reproducible per-industry Cash Flow Forecasting Genie space payloads.

Reads nothing and provisions nothing: writes ``generated/<industry>.serialized_space.json``
over the tables `refresh_tables.py` maintains. `validate.py` runs every example SQL
against the warehouse; `deploy.py` creates or updates the spaces.

    python genie/cash_flow/build.py [--catalog CATALOG] [all|industry ...]

Environment: CFO_CATALOG (default: office_of_cfo); CFO_GENERATED_DIR (default: generated/).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "data_generation"))
from industry_profiles import INDUSTRIES  # noqa: E402  (the one industry list)

CATALOG = os.environ.get("CFO_CATALOG", "office_of_cfo")
# Where the built artifacts go. Defaults to the committed generated/ folder (built
# for the default catalog); scripts/setup.py points CFO_GENERATED_DIR at the bundle
# target's state directory so an install never rewrites committed files.
GENERATED = Path(os.environ["CFO_GENERATED_DIR"]) / "cash" if os.environ.get("CFO_GENERATED_DIR") \
    else HERE / "generated"

TABLES = {
    "cash_13w_weekly": "13-week treasury cash forecast, one row per week: opening/closing cash, inflows, outflows, "
                       "minimum cash, headroom, lowest week and the backtest's likely range. Start here for cash-position questions.",
    "cash_13w_lines": "13-week forecast by line (customer receipts, suppliers, payroll, tax, rent, interest, capex…) and week, "
                      "with how each line is forecast. Use for 'what drives week N' and biggest inflows/outflows.",
    "cash_13w_invoices": "Every open customer and supplier invoice with its expected settlement date, forecast week and confidence. "
                         "Use for who pays when, overdue items and timing risk.",
    "cash_13w_drivers": "Each customer's and supplier's payment habit (average days late vs due, spread, confidence) — the driver "
                        "behind every expected settlement date.",
    "cash_13w_accuracy": "Backtest of the 13-week forecast vs what was actually paid, AI vs a 'pays on the due date' baseline. "
                         "One row per metric; filter on metric first.",
    "cash_13w_stress_limits": "Breaking points: how far each shock can go on its own (days late, % sales cut, one-off amount) "
                              "before 13-week cash drops below minimum.",
    "cash_monthly_forecast": "Monthly FP&A cash forecast to fiscal year-end (indirect method: P&L, working capital, capex, "
                             "dividends), actual months tied to posted cash, plus the 13-week tie-out for months 1–3.",
}


def stable_id(industry: str, kind: str, name: str) -> str:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"office-of-cfo/cash-flow/{industry}/{kind}/{name}").hex


def sql_lines(sql: str) -> list[str]:
    lines = sql.strip().splitlines()
    return [line + "\n" for line in lines[:-1]] + [lines[-1]]


def example_sql(industry: str) -> list[tuple[str, str, str]]:
    s = f"{CATALOG}.{industry}_serving"
    return [
        ("What is our lowest cash week in the next 13 weeks, and do we stay above minimum cash?",
         f"""SELECT week, week_start, week_end,
       ROUND(closing_cash, 0) AS closing_cash,
       ROUND(min_cash, 0) AS min_cash,
       ROUND(headroom_vs_min, 0) AS headroom_vs_min,
       below_min
FROM {s}.cash_13w_weekly
WHERE is_lowest_week""",
         "Lowest closing cash and its headroom to minimum cash. Also say whether any week is below minimum."),
        ("Show weekly closing cash against minimum cash for the next 13 weeks.",
         f"""SELECT week, week_start,
       ROUND(opening_cash, 0) AS opening_cash,
       ROUND(total_inflows, 0) AS inflows,
       ROUND(total_outflows, 0) AS outflows,
       ROUND(closing_cash, 0) AS closing_cash,
       ROUND(min_cash, 0) AS min_cash,
       ROUND(likely_low, 0) AS likely_low,
       ROUND(likely_high, 0) AS likely_high
FROM {s}.cash_13w_weekly
ORDER BY week""",
         "The likely range is the backtest's 8-in-10 band and covers invoice timing only."),
        ("What are the biggest cash inflows and outflows in week 1?",
         f"""SELECT line_label, direction, method,
       ROUND(amount, 0) AS amount,
       ROUND(cash_effect, 0) AS cash_effect
FROM {s}.cash_13w_lines
WHERE week = 1 AND amount <> 0
ORDER BY ABS(cash_effect) DESC""",
         "Change the week filter for other weeks. cash_effect is signed (+ in, − out)."),
        ("What drives the change in cash over the 13 weeks, by line?",
         f"""SELECT line_label, direction, method,
       ROUND(SUM(cash_effect), 0) AS cash_effect_13_weeks
FROM {s}.cash_13w_lines
GROUP BY line_label, direction, method
HAVING SUM(amount) <> 0
ORDER BY ABS(SUM(cash_effect)) DESC""",
         "Sum of signed cash effect per line over all 13 weeks; explain each line's forecast method."),
        ("Which customers are expected to pay us the most in the next 4 weeks?",
         f"""SELECT counterparty,
       COUNT(*) AS invoices,
       ROUND(SUM(amount), 0) AS expected_receipts,
       MIN(expected_date) AS first_expected,
       MAX(expected_date) AS last_expected
FROM {s}.cash_13w_invoices
WHERE ledger = 'customer' AND week BETWEEN 1 AND 4
GROUP BY counterparty
ORDER BY expected_receipts DESC
LIMIT 10""",
         "Open customer invoices expected to settle in W1–W4."),
        ("Which customers pay latest compared with their due date, and how predictable are they?",
         f"""SELECT counterparty,
       ROUND(open_amount, 0) AS open_amount,
       terms_days,
       avg_days_vs_due,
       spread_days,
       invoices_settled,
       confidence
FROM {s}.cash_13w_drivers
WHERE ledger = 'customer'
ORDER BY avg_days_vs_due DESC
LIMIT 10""",
         "avg_days_vs_due: + late, − early. spread_days drives the confidence level."),
        ("Which open customer invoices are already overdue, and how sure are we about when they will be paid?",
         f"""SELECT i.counterparty, i.invoice_id,
       ROUND(i.amount, 0) AS amount,
       i.due_date, i.days_past_due,
       i.expected_date, i.week, i.confidence,
       d.avg_days_vs_due
FROM {s}.cash_13w_invoices i
JOIN {s}.cash_13w_drivers d
  ON i.ledger = d.ledger AND i.counterparty = d.counterparty
WHERE i.ledger = 'customer' AND i.days_past_due > 0
ORDER BY i.amount DESC
LIMIT 20""",
         "past_usual_date = already later than the customer usually pays; those are placed just after the close at low confidence."),
        ("How accurate is the 13-week forecast compared with assuming everyone pays on the due date?",
         f"""SELECT metric, line,
       ai_value AS ai_forecast,
       due_date_value AS due_date_baseline,
       unit, note
FROM {s}.cash_13w_accuracy
WHERE (metric = 'weekly_error' AND week IS NULL)
   OR metric IN ('avg_days_off', 'replays')
ORDER BY metric, line""",
         "weekly_error is WAPE (ratio; show as %). Lower is better. Mention the replay window and that only open-invoice lines are scored."),
        ("Do the forecast confidence levels hold up?",
         f"""SELECT confidence,
       ROUND(ai_value * 100, 1) AS landed_within_3_days_pct,
       ROUND(promised_min * 100, 0) AS promised_min_pct,
       ROUND(promised_max * 100, 0) AS promised_max_pct,
       verdict
FROM {s}.cash_13w_accuracy
WHERE metric = 'confidence_hit_rate'
ORDER BY promised_min DESC""",
         "Hit = settled within ±3 days of the expected date. over_confident = lands less often than promised."),
        ("How late can customers pay before we breach minimum cash?",
         f"""SELECT shock, subject, parameter, breaking_value,
       already_breached, breaches,
       ROUND(min_cash, 0) AS min_cash,
       summary
FROM {s}.cash_13w_stress_limits
WHERE shock IN ('collections_slowdown', 'customer_late', 'customer_default')
ORDER BY shock, subject""",
         "Each shock on its own at the default minimum cash. NULL breaking_value = no breach even at the maximum tested."),
        ("What is the largest one-off payment we could make in each week without going below minimum cash?",
         f"""SELECT subject AS week,
       ROUND(breaking_value, 0) AS max_one_off_payment,
       already_breached,
       ROUND(min_cash, 0) AS min_cash
FROM {s}.cash_13w_stress_limits
WHERE shock = 'one_off_payment'
ORDER BY CAST(SUBSTRING(subject, 2) AS INT)""",
         "Headroom to minimum cash from that week to the end of the 13 weeks."),
        ("What is the monthly cash forecast to year-end, and how much cash do we end the year with?",
         f"""SELECT period, is_actual, revenue_source,
       ROUND(operating_cash, 0) AS operating_cash,
       ROUND(investing_cash, 0) AS investing_cash,
       ROUND(financing_cash, 0) AS financing_cash,
       ROUND(net_change_in_cash, 0) AS net_change_in_cash,
       ROUND(ending_cash, 0) AS ending_cash
FROM {s}.cash_monthly_forecast
ORDER BY period""",
         "Actual months come from posted cash; forecast months are the FP&A baseline with no scenario levers."),
        ("What drives the monthly cash forecast?",
         f"""SELECT period,
       ROUND(net_income, 0) AS net_income,
       ROUND(dna, 0) AS dna,
       ROUND(-delta_ar, 0) AS cash_from_receivables,
       ROUND(-delta_inventory, 0) AS cash_from_inventory,
       ROUND(delta_ap, 0) AS cash_from_payables,
       ROUND(-capex, 0) AS capex,
       ROUND(-dividends, 0) AS dividends,
       ROUND(net_change_in_cash, 0) AS net_change_in_cash,
       driver_dso_days, driver_dpo_days, driver_dio_days, driver_capex_pct
FROM {s}.cash_monthly_forecast
WHERE NOT is_actual
ORDER BY period""",
         "Bridge from net income to cash, with the working-capital day drivers behind the forecast months."),
        ("Does the 13-week treasury forecast tie out to the FP&A forecast?",
         f"""SELECT period,
       ROUND(ending_cash, 0) AS fpa_ending_cash,
       ROUND(treasury_ending_cash, 0) AS treasury_ending_cash,
       ROUND(tieout_ending_cash_diff, 0) AS difference,
       ROUND(treasury_receipts, 0) AS treasury_receipts,
       ROUND(treasury_operating_payments, 0) AS treasury_operating_payments
FROM {s}.cash_monthly_forecast
WHERE treasury_ending_cash IS NOT NULL
ORDER BY period""",
         "Months 1–3 only. Treasury is direct method (invoice timing); FP&A is indirect (P&L + working capital)."),
    ]


TEXT = [
    "## PURPOSE\n",
    "- Answer treasury and FP&A questions about the cash forecast: where cash lands over the next 13 weeks, the monthly "
    "outlook to fiscal year-end, what drives it, how accurate it is and how much stress it can take.\n",
    "- The tables are snapshots of the app's own forecasts (13-Week Cash and Cash Flow pages), refreshed from the same engine, "
    "so numbers match the app.\n",
    "\n## WHICH TABLE\n",
    "- Cash position by week, lowest week, headroom to minimum: cash_13w_weekly.\n",
    "- What drives a week or the 13 weeks (receipts, suppliers, payroll, tax, rent, interest, capex): cash_13w_lines.\n",
    "- Who pays or gets paid when, overdue items: cash_13w_invoices (join cash_13w_drivers on ledger + counterparty for the habit).\n",
    "- Payment habits / why an invoice is expected on a date: cash_13w_drivers.\n",
    "- Forecast accuracy and whether confidence levels hold up: cash_13w_accuracy (always filter on metric).\n",
    "- How late customers can pay, losing a customer, regional sales cuts, one-off payments: cash_13w_stress_limits.\n",
    "- Monthly cash to year-end, operating/investing/financing, working-capital drivers, tie-out to treasury: cash_monthly_forecast.\n",
    "\n## SEMANTICS\n",
    "- Week 1 (W1) starts the day after the close (as_of_close). Refer to weeks as W1–W13.\n",
    "- Amounts are USD. In the 13-week tables amounts are positive and direction says inflow/outflow; cash_effect is signed.\n",
    "- Minimum cash is the balance treasury wants to keep (default one month of COGS + opex). below_min / headroom_vs_min compare closing cash with it.\n",
    "- Expected settlement date = due date + the counterparty's average days late, rolled to a business day. If an invoice is "
    "already later than the counterparty usually pays, it is placed just after the close at low confidence.\n",
    "- Confidence (high / medium / low) = chance the invoice settles within ±3.5 days of the expected date: high ≥ 60%, medium 35–60%, low < 35%.\n",
    "- Forecast methods: ai = invoice-by-invoice payment habits; forecast = new sales/purchases at the FP&A revenue forecast or run-rate; "
    "rule = fixed calendar at the trailing 3-month run-rate; rolling = trailing 12-week average.\n",
    "- Backtest ratios (weekly_error, hit rates, shares) are fractions: show 0.27 as 27%. Lower weekly_error is better. "
    "Always compare the AI forecast with the due-date baseline. The backtest scores open-invoice lines only.\n",
    "- Stress limits are for each shock ON ITS OWN at the default minimum cash. A NULL breaking_value means no breach even at the maximum tested.\n",
    "- cash_monthly_forecast is the FP&A baseline with no scenario levers. Actual months tie to posted cash (other_cash is the unexplained posted movement). "
    "In the cash bridge, an increase in receivables or inventory reduces cash and an increase in payables adds cash.\n",
    "\n## LIMITS\n",
    "- You cannot run new what-ifs. For a custom shock (a customer N days late, a different minimum cash), first answer from "
    "cash_13w_stress_limits when it covers that customer, region or week (e.g. 'Loblaw would have to pay more than X days late "
    "before cash breaches minimum'), then point the user to the Cash stress panel on the 13-Week Cash page for the exact figure. "
    "For lever changes, point to Scenario Planning.\n",
    "- Saved scenarios are not in these tables. Do not invent scenario numbers.\n",
    "\n## ANSWER STYLE\n",
    "- Lead with the number, then the drivers. Round USD to the nearest thousand in prose ($16.1M, $457K).\n",
    "- Name the week (W1–W13) and the as-of close. Say when a figure is an estimate or a range.\n",
    "- Always write dates as YYYY-MM-DD (e.g. 2026-07-03) and months as YYYY-MM, never as month names like 'Jul 3' or 'July'.\n",
]


def build_space(industry: str) -> dict:
    if industry not in INDUSTRIES:
        raise ValueError(f"Unsupported industry: {industry}")
    schema = f"{CATALOG}.{industry}_serving"
    examples = example_sql(industry)
    tables = [{"identifier": f"{schema}.{name}", "description": [desc]}
              for name, desc in sorted(TABLES.items())]
    joins = [
        {"id": stable_id(industry, "join", "invoices-drivers"),
         "left": {"identifier": f"{schema}.cash_13w_invoices", "alias": "cash_13w_invoices"},
         "right": {"identifier": f"{schema}.cash_13w_drivers", "alias": "cash_13w_drivers"},
         "sql": ["`cash_13w_invoices`.`ledger` = `cash_13w_drivers`.`ledger` AND "
                 "`cash_13w_invoices`.`counterparty` = `cash_13w_drivers`.`counterparty`",
                 "--rt=FROM_RELATIONSHIP_TYPE_MANY_TO_ONE--"]},
        {"id": stable_id(industry, "join", "lines-weekly"),
         "left": {"identifier": f"{schema}.cash_13w_lines", "alias": "cash_13w_lines"},
         "right": {"identifier": f"{schema}.cash_13w_weekly", "alias": "cash_13w_weekly"},
         "sql": ["`cash_13w_lines`.`week` = `cash_13w_weekly`.`week`",
                 "--rt=FROM_RELATIONSHIP_TYPE_MANY_TO_ONE--"]},
    ]
    example_items = [{
        "id": stable_id(industry, "example", q), "question": [q], "sql": sql_lines(sql), "usage_guidance": [g],
    } for q, sql, g in examples]
    benchmarks = [{
        "id": stable_id(industry, "benchmark", q), "question": [q],
        "answer": [{"format": "SQL", "content": sql_lines(sql)}],
    } for q, sql, _ in examples]
    return {
        "version": 2,
        "config": {"sample_questions": [{"id": stable_id(industry, "sample", q), "question": [q]}
                                        for q in sample_questions()]},
        "data_sources": {"tables": tables},
        "instructions": {
            "text_instructions": [{"id": stable_id(industry, "instruction", "semantic"), "content": TEXT}],
            "example_question_sqls": sorted(example_items, key=lambda i: i["id"]),
            "join_specs": sorted(joins, key=lambda i: i["id"]),
        },
        "benchmarks": {"questions": sorted(benchmarks, key=lambda i: i["id"])},
    }


def sample_questions() -> list[str]:
    """The questions the app suggests on the cash pages (same for every industry)."""
    return [
        "What is our lowest cash week in the next 13 weeks, and do we stay above minimum cash?",
        "What are the biggest cash inflows and outflows in week 1?",
        "Which customers pay latest compared with their due date, and how predictable are they?",
        "How accurate is the 13-week forecast compared with assuming everyone pays on the due date?",
        "How late can customers pay before we breach minimum cash?",
        "What drives the monthly cash forecast?",
        "Does the 13-week treasury forecast tie out to the FP&A forecast?",
    ]


def write_space(industry: str) -> Path:
    out = GENERATED / f"{industry}.serialized_space.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(build_space(industry), indent=2) + "\n")
    return out


def main() -> None:
    global CATALOG
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", default=CATALOG, help=f"Catalog name (default: {CATALOG})")
    parser.add_argument("industry", nargs="*", choices=(*INDUSTRIES, "all"),
                        help="industries to process (default: all)")
    args = parser.parse_args()
    CATALOG = args.catalog
    for industry in (INDUSTRIES if not args.industry or "all" in args.industry else args.industry):
        print(write_space(industry))


if __name__ == "__main__":
    main()
