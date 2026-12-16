"""Cash-forecast tables for the Cash Flow Forecasting Genie space.

Genie can only answer from tables, and the 13-week and monthly cash forecasts are
computed by the app at request time. This module turns the same engine outputs the
pages show into plain tables, so Genie's answers match the app to the cent:

* ``cash_13w_weekly``        — one row per week: opening/closing cash, inflows,
  outflows, minimum cash, headroom and the backtest's likely range.
* ``cash_13w_lines``         — week × forecast line (receipts, suppliers, payroll…).
* ``cash_13w_invoices``      — every open customer / supplier invoice and when the
  forecast expects it to settle.
* ``cash_13w_drivers``       — each counterparty's payment habit behind those dates.
* ``cash_13w_accuracy``      — the backtest: error by week, confidence-chip hit
  rates, average days off, AI vs a "pays on the due date" baseline.
* ``cash_13w_stress_limits`` — how far each shock can go on its own before cash
  drops below minimum (the Cash stress panel's breaking points).
* ``cash_monthly_forecast``  — the FP&A baseline to fiscal year-end (actual months
  tied to posted cash), with the 13-week tie-out for months 1–3.

Pure: hand it the engine outputs, get back table specs + rows. `genie/cash_flow/
refresh_tables.py` does the warehouse reads and writes. Dates are on the seed
calendar, like every other table; the app shifts them for display.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from . import treasury_engine as te
from . import treasury_stress as ts

LEDGER = {"ar": "customer", "ap": "supplier"}
DIRECTION = {"in": "inflow", "out": "outflow"}
STRESS_TOP_CUSTOMERS = 5


@dataclass
class Table:
    name: str
    comment: str
    columns: list[tuple[str, str, str]]          # (name, SQL type, comment)
    rows: list[tuple] = field(default_factory=list)


def _r(x: float | None, nd: int = 2) -> float | None:
    return None if x is None else round(float(x), nd)


# --------------------------------------------------------------------------- #
# 13-week forecast
# --------------------------------------------------------------------------- #
def weekly(fc: dict, band: list[dict | None] | None = None) -> Table:
    s = fc["summary"]
    as_of = date.fromisoformat(fc["as_of"])
    min_cash = s.get("min_cash")
    t = Table("cash_13w_weekly",
              "13-week treasury cash forecast (direct method), one row per week. Week 1 starts the "
              "day after the close. Amounts in USD; inflows and outflows are positive.",
              [("as_of_close", "DATE", "Close date the forecast starts from (last day of actuals)."),
               ("week", "INT", "Forecast week, 1–13 (W1 = first week after the close)."),
               ("week_start", "DATE", "First day of the week."),
               ("week_end", "DATE", "Last day of the week."),
               ("opening_cash", "DOUBLE", "Cash at the start of the week (W1 = posted cash at the close)."),
               ("total_inflows", "DOUBLE", "All cash coming in during the week."),
               ("total_outflows", "DOUBLE", "All cash going out during the week."),
               ("net_flow", "DOUBLE", "Inflows minus outflows."),
               ("closing_cash", "DOUBLE", "Cash at the end of the week."),
               ("min_cash", "DOUBLE", "Minimum cash balance treasury wants to keep (default: one month of COGS + opex)."),
               ("headroom_vs_min", "DOUBLE", "Closing cash minus minimum cash; negative = below minimum."),
               ("below_min", "BOOLEAN", "True when closing cash is below minimum cash."),
               ("is_lowest_week", "BOOLEAN", "True for the week with the lowest closing cash."),
               ("likely_low", "DOUBLE", "Backtest likely range, low end (8 times in 10 the actual landed above this). Covers invoice timing only; NULL where unscored."),
               ("likely_high", "DOUBLE", "Backtest likely range, high end (8 times in 10 the actual landed below this). NULL where unscored.")])
    for k, w in enumerate(fc["weeks"]):
        closing = s["closing_cash"][k]
        b = band[k] if band and k < len(band) else None
        t.rows.append((as_of, k + 1, date.fromisoformat(w["start"]), date.fromisoformat(w["end"]),
                       s["opening_cash"][k], s["inflows"][k], s["outflows"][k], s["net_flow"][k], closing,
                       _r(min_cash), _r(closing - min_cash) if min_cash is not None else None,
                       closing < min_cash if min_cash is not None else None, k == s["lowest_week"],
                       _r(b["lo"]) if b else None, _r(b["hi"]) if b else None))
    return t


def lines(fc: dict) -> Table:
    as_of = date.fromisoformat(fc["as_of"])
    t = Table("cash_13w_lines",
              "13-week cash forecast by line and week. Sum cash_effect over lines to get a week's net flow.",
              [("as_of_close", "DATE", "Close date the forecast starts from."),
               ("week", "INT", "Forecast week, 1–13."),
               ("week_start", "DATE", "First day of the week."),
               ("line_id", "STRING", "Stable line id, e.g. receipts_open, suppliers_open, payroll."),
               ("line_label", "STRING", "Line name as shown in the app."),
               ("direction", "STRING", "'inflow' or 'outflow'."),
               ("method", "STRING", "How the line is forecast: 'ai' = each open invoice dated from the counterparty's payment habit; "
                                   "'forecast' = invoiced daily from the FP&A revenue forecast / run-rate, collected or paid after the average lag; "
                                   "'rule' = fixed calendar at the trailing 3-month run-rate (payroll, tax, rent, interest, capex); "
                                   "'rolling' = trailing 12-week average."),
               ("amount", "DOUBLE", "Cash amount for the week, always positive."),
               ("cash_effect", "DOUBLE", "Signed amount: + for inflows, − for outflows."),
               ("confidence", "STRING", "For 'ai' lines: high / medium / low confidence of the invoices landing that week. NULL otherwise.")])
    for r in fc["rows"]:
        sign = 1 if r["direction"] == "in" else -1
        conf = r.get("confidence") or [None] * te.WEEKS
        for k, w in enumerate(fc["weeks"]):
            v = r["values"][k]
            t.rows.append((as_of, k + 1, date.fromisoformat(w["start"]), r["id"], r["label"],
                           DIRECTION[r["direction"]], r["method"], v, _r(sign * v), conf[k]))
    return t


def invoices(fc: dict, inp: te.TreasuryInputs) -> Table:
    as_of = date.fromisoformat(fc["as_of"])
    by_id = {i.invoice_id: i for i in inp.invoices}
    t = Table("cash_13w_invoices",
              "Every open customer and supplier invoice at the close, with the date the forecast expects it to settle.",
              [("as_of_close", "DATE", "Close date."),
               ("ledger", "STRING", "'customer' (receivable, cash in) or 'supplier' (payable, cash out)."),
               ("invoice_id", "STRING", "Invoice id."),
               ("counterparty", "STRING", "Customer or supplier name."),
               ("region", "STRING", "Booking entity's region (AMER / EMEA / APAC)."),
               ("amount", "DOUBLE", "Open amount, positive."),
               ("terms_days", "INT", "Payment terms in days."),
               ("invoice_date", "DATE", "Invoice date."),
               ("due_date", "DATE", "Due date."),
               ("expected_date", "DATE", "Date the forecast expects it to settle: due date + the counterparty's average days late, rolled to a business day."),
               ("week", "INT", "Forecast week it lands in (1–13); NULL = expected after the 13 weeks."),
               ("confidence", "STRING", "high / medium / low: chance it settles within ±3.5 days of the expected date (high ≥ 60%, low < 35%)."),
               ("past_usual_date", "BOOLEAN", "True when the invoice is already later than this counterparty usually pays; the forecast then puts it just after the close at low confidence."),
               ("days_past_due", "INT", "Days past the due date at the close (0 if not yet due).")])
    for it in fc["items"]:
        inv = by_id.get(it["invoice_id"])
        due = date.fromisoformat(it["due_date"])
        week = it["week"]
        t.rows.append((as_of, LEDGER[it["ledger"]], it["invoice_id"], it["counterparty"],
                       inv.region if inv else None, it["amount"], inv.terms if inv else None,
                       inv.invoice_date if inv else None, due, date.fromisoformat(it["expected_date"]),
                       week + 1 if week is not None else None, it["confidence"], it["past_habit"],
                       max(0, (as_of - due).days)))
    return t


def drivers(fc: dict) -> Table:
    as_of = date.fromisoformat(fc["as_of"])
    t = Table("cash_13w_drivers",
              "Payment habit of each customer and supplier with open invoices: the driver behind every expected settlement date.",
              [("as_of_close", "DATE", "Close date."),
               ("ledger", "STRING", "'customer' or 'supplier'."),
               ("counterparty", "STRING", "Customer or supplier name."),
               ("open_amount", "DOUBLE", "Total open invoices at the close."),
               ("terms_days", "INT", "Typical payment terms in days."),
               ("invoices_settled", "INT", "Settled invoices the habit is learned from (before the close only)."),
               ("avg_days_vs_due", "DOUBLE", "Average days paid vs the due date (+ late, − early), shrunk toward the ledger average for thin histories."),
               ("spread_days", "DOUBLE", "Standard deviation of days vs due: how predictable the counterparty is."),
               ("confidence", "STRING", "high / medium / low confidence chip that follows from the spread (capped at medium for fewer than 6 settled invoices)."),
               ("explanation", "STRING", "One-line plain-English explanation shown in the app.")])
    for d in fc["drivers"]:
        t.rows.append((as_of, LEDGER[d["ledger"]], d["counterparty"], d["open_amount"], d["terms"],
                       d["invoices_settled"], d["avg_days_vs_due"], d["spread_days"], d["confidence"],
                       d["explanation"]))
    return t


# --------------------------------------------------------------------------- #
# Backtest
# --------------------------------------------------------------------------- #
def accuracy(bt: dict, as_of: date) -> Table:
    t = Table("cash_13w_accuracy",
              "Backtest of the 13-week forecast: past closes re-run week by week using only what was known that day, "
              "scored against what was actually paid. Each row is one metric; ai_value is the AI payment-habit forecast, "
              "due_date_value the 'everyone pays on the due date' baseline. Scores the AI lines (open invoices) only.",
              [("as_of_close", "DATE", "Close date of the current forecast."),
               ("metric", "STRING", "weekly_error (WAPE, ratio), timing_bias (ratio), share_of_flow (ratio), net_error_share (ratio), "
                                   "cash_error_p10 / cash_error_p50 / cash_error_p90 (USD, cumulative forecast − actual), "
                                   "confidence_hit_rate (ratio), confidence_invoices (count), avg_days_off (days), "
                                   "days_off_p10 / days_off_p50 / days_off_p90 (days), replays (count), invoices_scored (count)."),
               ("line", "STRING", "receipts_open (customer invoices), suppliers_open (supplier invoices), net (receipts − payments), or 'all'."),
               ("week", "INT", "Weeks ahead (1–13); NULL = all weeks."),
               ("confidence", "STRING", "high / medium / low for confidence_* metrics; NULL otherwise."),
               ("ai_value", "DOUBLE", "Value for the AI forecast."),
               ("due_date_value", "DOUBLE", "Value for the due-date baseline (NULL where not applicable)."),
               ("promised_min", "DOUBLE", "confidence_hit_rate only: lowest hit rate the chip promises."),
               ("promised_max", "DOUBLE", "confidence_hit_rate only: highest hit rate the chip promises."),
               ("verdict", "STRING", "confidence_hit_rate only: calibrated / over_confident (lands less often than promised) / under_confident."),
               ("unit", "STRING", "ratio (0.27 = 27%), usd, days or count."),
               ("note", "STRING", "Extra context, e.g. the replay window.")])

    def add(metric, line, week, ai, due=None, unit="ratio", conf=None, pmin=None, pmax=None, verdict=None, note=None):
        t.rows.append((as_of, metric, line, week, conf, ai, due, pmin, pmax, verdict, unit, note))

    rep = bt["replays"]
    window = (f"Weekly replays from {rep['first_as_of']} to {rep['last_as_of']}"
              if rep.get("first_as_of") else "No replays")
    add("replays", "all", None, rep["count"], unit="count", note=window)
    add("invoices_scored", "all", None, rep["invoices_scored"], unit="count", note=window)
    for row in bt["rows"]:
        add("weekly_error", row["id"], None, row["wape"], row["due_date_wape"])
        for w in row["by_week"]:
            add("weekly_error", row["id"], w["week"], w["wape"], w["due_date_wape"])
            add("timing_bias", row["id"], w["week"], w.get("bias"), w.get("due_date_bias"))
            add("share_of_flow", row["id"], w["week"], w["share_of_flow"])
    for w in bt["net"]:
        add("net_error_share", "net", w["week"], w["error_share"], w["due_date_error_share"])
        for q in ("p10", "p50", "p90"):
            add(f"cash_error_{q}", "net", w["week"], w["cash_error"][q], w["due_date_cash_error"][q], unit="usd")
    for c in bt["confidence"]:
        add("confidence_hit_rate", "all", None, c["hit_rate"], conf=c["confidence"],
            pmin=c["promised"]["min"], pmax=c["promised"]["max"], verdict=c["verdict"],
            note="Hit = settled within ±3 days of the expected date")
        add("confidence_invoices", "all", None, c["invoices"], unit="count", conf=c["confidence"])
    d = bt["days_error"]
    add("avg_days_off", "all", None, d["mae"], d["due_date_mae"], unit="days")
    for q in ("p10", "p50", "p90"):
        add(f"days_off_{q}", "all", None, d[q], unit="days", note="Actual − expected; + = paid later than forecast")
    return t


# --------------------------------------------------------------------------- #
# Stress limits
# --------------------------------------------------------------------------- #
def _limit_text(bp: dict, subject: str) -> str:
    if bp.get("parameter") == "default":
        return (f"Losing {subject} entirely {'breaches' if bp.get('breaches') else 'does not breach'} minimum cash "
                "within 13 weeks.")
    if bp.get("already_breached"):
        return "Cash is already below minimum without any shock."
    v = bp.get("value")
    if bp["kind"] == "one_off":
        return f"A one-off payment in {subject} above ${v:,.0f} takes cash below minimum."
    if v is None:
        if bp["parameter"] == "sales_cut_pct":
            return f"No breach even if {subject} sales stop entirely."
        return f"No breach even at {bp.get('max_tested')} days late."
    if bp["parameter"] == "sales_cut_pct":
        return f"A {v:.0f}% cut in {subject} sales breaches minimum cash."
    return f"{subject} paying {v:.0f} days later than usual breaches minimum cash."


def stress_limits(inp: te.TreasuryInputs, fc: dict, top_customers: int = STRESS_TOP_CUSTOMERS) -> Table:
    as_of = inp.as_of
    min_cash = inp.min_cash
    t = Table("cash_13w_stress_limits",
              "Breaking points from the Cash stress panel: for each shock ON ITS OWN, the smallest severity at which "
              "13-week closing cash first drops below minimum cash. Computed at the default minimum cash.",
              [("as_of_close", "DATE", "Close date."),
               ("shock", "STRING", "collections_slowdown (every customer pays later), customer_late, customer_default, "
                                  "regional_sales_cut (a region's new sales fall from week 1), one_off_payment."),
               ("subject", "STRING", "Customer, region or week the shock applies to ('all customers' for a slowdown)."),
               ("parameter", "STRING", "What is varied: days, sales_cut_pct, amount or default."),
               ("breaking_value", "DOUBLE", "Smallest days late / % cut / USD amount that breaches; NULL = no breach even at the maximum tested."),
               ("max_tested", "DOUBLE", "Largest severity tested (180 days, 100%)."),
               ("already_breached", "BOOLEAN", "True when cash is below minimum even without the shock."),
               ("breaches", "BOOLEAN", "customer_default only: whether losing the customer breaches."),
               ("subject_open_amount", "DOUBLE", "Customer: open receivables. Region: share of sales (ratio). Otherwise NULL."),
               ("min_cash", "DOUBLE", "Minimum cash the breaking point is measured against."),
               ("summary", "STRING", "Plain-English sentence for the answer.")])
    if min_cash is None:
        return t
    shares = ts.region_sales_share(inp.invoices, as_of)

    def add(shock: str, subject: str, shocks: list[dict], amount: float | None = None) -> None:
        bp = ts.breaking_point(inp, shocks, 0, min_cash, shares)
        t.rows.append((as_of, shock, subject, bp["parameter"], _r(bp.get("value")),
                       _r(bp.get("max_tested")), bp.get("already_breached"), bp.get("breaches"),
                       _r(amount, 4), _r(min_cash), _limit_text(bp, subject)))

    add("collections_slowdown", "all customers", [{"kind": "collections_slowdown", "days": 0}])
    open_ar: dict[str, float] = {}
    for i in inp.invoices:
        if i.ledger == "ar" and ts._open(i, as_of):
            open_ar[i.counterparty] = open_ar.get(i.counterparty, 0.0) + i.amount
    for cp, amt in sorted(open_ar.items(), key=lambda kv: -kv[1])[:top_customers]:
        add("customer_late", cp, [{"kind": "customer_delay", "counterparty": cp, "days": 0}], amt)
        add("customer_default", cp, [{"kind": "customer_delay", "counterparty": cp, "default": True}], amt)
    for region, share in shares.items():
        add("regional_sales_cut", region, [{"kind": "regional_disruption", "region": region,
                                            "sales_cut_pct": 0, "from_week": 1}], share)
    for k in range(te.WEEKS):
        add("one_off_payment", f"W{k + 1}", [{"kind": "one_off", "amount": 1.0, "week": k + 1}])
    return t


# --------------------------------------------------------------------------- #
# Monthly FP&A baseline
# --------------------------------------------------------------------------- #
_MONTHLY_LINES = [
    ("revenue", "Revenue."), ("cogs", "Cost of goods sold."), ("opex", "Operating expenses."),
    ("net_income", "Net income."), ("dna", "Depreciation & amortisation (added back to cash)."),
    ("delta_ar", "Increase in receivables (+ = cash tied up, reduces cash)."),
    ("delta_inventory", "Increase in inventory (+ = reduces cash)."),
    ("delta_ap", "Increase in payables (+ = adds cash)."),
    ("operating_cash", "Operating cash flow = net income + D&A − ΔAR − Δinventory + ΔAP."),
    ("capex", "Capital expenditure, positive = cash out."),
    ("investing_cash", "Investing cash flow = asset sales − capex − acquisitions (negative = outflow)."),
    ("dividends", "Dividends paid, positive = cash out."),
    ("financing_cash", "Financing cash flow = debt drawn − debt repaid − dividends."),
    ("other_cash", "Actual months only: posted cash movement the model does not explain (ties to the books). 0 in forecast months."),
    ("net_change_in_cash", "Net change in cash for the month."),
    ("beginning_cash", "Cash at the start of the month."),
    ("ending_cash", "Cash at the end of the month (actual months = posted cash)."),
    ("free_cash_flow", "Operating cash flow − capex."),
]


def monthly(baseline, ss, fc: dict | None) -> Table:
    as_of = date.fromisoformat(fc["as_of"]) if fc else None
    recon = {m["period"]: m for m in (fc or {}).get("reconciliation", [])}
    cols = [("as_of_close", "DATE", "Close date (last actual month end)."),
            ("period", "STRING", "Month, YYYY-MM (fiscal year of the close)."),
            ("is_actual", "BOOLEAN", "True for closed months (from the books); False for forecast months."),
            ("revenue_source", "STRING", "Forecast months: where revenue came from — 'ai' (seasonal AI forecast), 'budget' or 'run_rate'. NULL for actuals.")]
    cols += [(k, "DOUBLE", c) for k, c in _MONTHLY_LINES]
    cols += [("driver_dso_days", "DOUBLE", "Baseline days sales outstanding used for forecast receivables."),
             ("driver_dpo_days", "DOUBLE", "Baseline days payables outstanding."),
             ("driver_dio_days", "DOUBLE", "Baseline days inventory outstanding."),
             ("driver_tax_rate", "DOUBLE", "Baseline effective tax rate (ratio)."),
             ("driver_capex_pct", "DOUBLE", "Baseline capex as % of revenue."),
             ("driver_dividend_payout_pct", "DOUBLE", "Baseline dividend payout as % of net income."),
             ("treasury_receipts", "DOUBLE", "Months 1–3 only: receipts in the 13-week treasury forecast."),
             ("treasury_operating_payments", "DOUBLE", "Months 1–3 only: operating payments in the 13-week forecast."),
             ("treasury_net_change", "DOUBLE", "Months 1–3 only: 13-week forecast net change in cash."),
             ("treasury_ending_cash", "DOUBLE", "Months 1–3 only: 13-week forecast month-end cash."),
             ("tieout_ending_cash_diff", "DOUBLE", "Months 1–3 only: treasury month-end cash − FP&A month-end cash.")]
    t = Table("cash_monthly_forecast",
              "Monthly cash forecast to fiscal year-end (FP&A baseline, indirect method, no scenario levers applied). "
              "Actual months are tied to posted cash; forecast months start from the AI revenue baseline. Months 1–3 "
              "carry the 13-week treasury tie-out.", cols)
    for i, p in enumerate(ss.periods):
        actual = i <= ss.hinge_index
        rc = recon.get(p)
        tr = rc["treasury"] if rc else {}
        diff = (rc.get("difference") or {}).get("ending_cash") if rc else None
        t.rows.append((as_of, p, actual, None if actual else baseline.revenue_source,
                       *[_r(ss.lines[k][i]) for k, _ in _MONTHLY_LINES],
                       _r(baseline.dso), _r(baseline.dpo), _r(baseline.dio), _r(baseline.tax_rate, 4),
                       _r(baseline.capex_pct), _r(baseline.dividend_payout),
                       tr.get("receipts"), tr.get("operating_payments"), tr.get("net_change"),
                       tr.get("ending_cash"), diff))
    return t


def cash_band(closing: list[float], net: list[dict]) -> list[dict | None]:
    """Likely range per week, as the page draws it: error = forecast − actual, so the
    actual sits between closing − P90 and closing − P10 (frontend `cashBand`)."""
    out: list[dict | None] = []
    for k, c in enumerate(closing):
        e = net[k]["cash_error"] if k < len(net) else None
        out.append(None if not e or e["p10"] is None or e["p90"] is None
                   else {"lo": c - e["p90"], "hi": c - e["p10"]})
    return out


def build_all(inp: te.TreasuryInputs, fc: dict, bt: dict, baseline, ss) -> list[Table]:
    """Every table for one industry from the engine outputs."""
    band = cash_band(fc["summary"]["closing_cash"], bt["net"])
    return [weekly(fc, band), lines(fc), invoices(fc, inp), drivers(fc), accuracy(bt, inp.as_of),
            stress_limits(inp, fc), monthly(baseline, ss, fc)]
