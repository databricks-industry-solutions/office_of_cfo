"""The breakeven graph (spec "Headline metrics"): cumulative benefits vs cumulative AI spend.

Monthly, as incurred, undiscounted: actuals from the first spend or benefit in the selection,
then forecast to the plan horizon. AI spend = AI CapEx + AI OpEx, kept apart so the graph can
stack them. The breakeven month is the start of the last upward crossing: the first month from
which cumulative benefits stay at or above cumulative AI spend to the end of the series.

Seed months throughout; the service maps them to display months.
"""
from __future__ import annotations

from collections import defaultdict

from . import forecast, measures
from .basis import Basis
from .periods import months_between, shift_period, span


def breakeven_month(cum_benefits: list[float], cum_spend: list[float]) -> int | None:
    """Index where the final run of ``benefits >= spend`` starts, or None if the series ends below."""
    if not cum_benefits or cum_benefits[-1] < cum_spend[-1]:
        return None
    i = len(cum_benefits) - 1
    while i > 0 and cum_benefits[i - 1] >= cum_spend[i - 1]:
        i -= 1
    return i


def horizon(rows, after: str) -> str:
    plans = [r["period"] for r in rows if r["scenario"] in ("plan", "budget")]
    return max(plans + [after])


def build(rows, b: Basis) -> dict:
    """The lifetime series and breakeven for ``rows`` (one selection's facts, every period).

    Gated on project-cost coverage over the lifetime to date (the graph is lifetime); the value
    is returned so the UI can show it next to net AI return's own (window) coverage.
    """
    after = b.as_at
    actual_rows = [r for r in rows if r["period"] <= after]
    active = sorted({r["period"] for r in actual_rows
                     if (r["fact_kind"] in ("token", "project_cost") and r["scenario"] == "actual"
                         or measures.is_counted_realised(r)) and r["amount"]})
    cov = measures.coverage(actual_rows)
    base = {"project_cost_coverage": None if cov is None else round(cov, 4)}
    if not active:
        return {**base, "state": "no_data", "month": None, "series": []}
    end = horizon(rows, after)
    past = span(active[0], after)
    future = span(shift_period(after, 1), end) if end > after else []
    by_month: dict[str, list[dict]] = defaultdict(list)
    for r in actual_rows + forecast.rows_for(rows, b, future):
        by_month[r["period"]].append(r)

    series, cb, cc, co = [], 0.0, 0.0, 0.0
    for m in past + future:
        cut = by_month.get(m, [])
        ben, capex, opex = measures.realised(cut), measures.ai_capex(cut), measures.ai_opex(cut)
        cb, cc, co = cb + ben, cc + capex, co + opex
        series.append({"period": m, "actual": m <= after, "benefits": round(ben, 2), "capex": round(capex, 2),
                       "opex": round(opex, 2), "cum_benefits": round(cb, 2), "cum_capex": round(cc, 2),
                       "cum_opex": round(co, 2)})

    gate = measures.coverage_na(actual_rows, b)
    if gate and gate["na"] in ("no_data", "no_token_spend") and any(
            r["fact_kind"] == "project_cost" and r["scenario"] == "actual" for r in actual_rows):
        gate = None                     # in build: project cost but no token spend yet; the business case stands
    if gate:
        return {**base, "state": "na", "na": gate["na"], "month": None, "series": series}
    i = breakeven_month([p["cum_benefits"] for p in series], [p["cum_capex"] + p["cum_opex"] for p in series])
    if i is None:
        return {**base, "state": "not_within_forecast", "month": None, "series": series}
    month = series[i]["period"]
    # payback: months from the first month with AI spend or benefits to the breakeven month
    return {**base, "state": "actual" if month <= after else "forecast", "month": month,
            "payback_months": months_between(series[0]["period"], month), "series": series}
