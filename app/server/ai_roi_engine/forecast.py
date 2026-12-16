"""Forecasts after the last closed month (spec "Budget and forecast"), over ``reads.facts`` rows.

Each forecast comes back as fact-like rows (``forecast: True``), so the measures, the
full-year window and the breakeven graph treat forecast and actual months alike:

- Token spend: exit rate plus trend. The least-squares slope per cell over the last ``trend_base_months``
  (3) *closed* months
  (BU x line x project x account, PT apart), floored at zero; PT stays at its last closed month. The month
  in close is left out of the base: it carries billing rows ingested late, so one catch-up month would set
  half the slope. The trend runs for ``trend_months`` (3) after the close and spend then holds at that level: a
  few months of slope say little about the next eleven, and benefits are forecast at plan, not at usage.
  Prior-period corrections are left out of the base (they belong to an older month), and the
  forecast is per cell then summed, so forecasts add up across scopes. A project with no token
  spend yet (in build) is forecast at its token budget from go-live.
- Other project spend: the remaining plan rows, as forecast actuals.
- Benefits: realisation rate x remaining plan per project x BU. The rate is realised / plan over
  the trailing ``rate_months`` (12) closed months (approved claims; the month in close is left out, as its
  claims are still being approved), capped to 0-``rate_cap`` (150%); with no plan in those months, 1.0. Forecast benefits carry
  evidence ``forecast``, so they never reach the floor or the pending split.

Defaults in brackets: the values are ``Params``. All months are seed months; ``b.as_at`` is the month in close, the last month with actuals.
"""
from __future__ import annotations

from collections import defaultdict

from .basis import Basis
from .facts import is_counted_plan, is_counted_realised
from .periods import months_between, shift_period


def rate_months(after: str, n: int) -> list[str]:
    """The ``n`` closed months before ``after`` (the month in close): its claims are still being approved."""
    return [shift_period(after, -k) for k in range(n, 0, -1)]


def _cell(r: dict) -> tuple:
    return (r["business_unit_id"], r["business_line"], r["project_code"], r["account_code"], r["source"],
            r["bu_assigned"], r["project_has_cost"], r.get("target_ratio"))


def _token_fact(bu, line, project, account, source, assigned, has_cost, target, period: str, amount: float) -> dict:
    return {"fact_kind": "token", "period": period, "scenario": "actual", "forecast": True,
            "business_unit_id": bu, "business_line": line, "project_code": project,
            "account_code": account, "source": source, "bu_assigned": assigned,
            "project_has_cost": has_cost, "prior_period_correction": False,
            "shared_project_cost": None, "benefit_type": None, "benefit_subtype": None,
            "benefit_counts": None, "evidence_level": None, "validation_status": None,
            "flagged": None, "capex_opex": None, "budget_row_kind": None, "target_ratio": target,
            "amount": amount, "tokens": None}


def token_rows(rows, b: Basis, months: list[str]) -> list[dict]:
    """Projects not live at the close (``b.not_live``, from the register) are forecast at their budget, so the
    forecast does not depend on the selected scope; with None, they are judged from the rows themselves."""
    after = b.as_at
    closed = shift_period(after, -1)                                  # the last closed month: the base ends here
    n = b.params.trend_base_months
    base = [shift_period(closed, -(n - 1 - i)) for i in range(n)]
    not_live = b.not_live
    if not_live is None:
        not_live = (frozenset(r["project_code"] for r in rows if r["fact_kind"] == "budget" and r["project_code"])
                    - {r["project_code"] for r in rows if r["fact_kind"] == "token" and r["period"] <= after})
    cells: dict[tuple, list[float]] = defaultdict(lambda: [0.0] * n)
    for r in rows:
        if (r["fact_kind"] == "token" and r["period"] in base and not r.get("prior_period_correction")
                and r["project_code"] not in not_live):              # pre-go-live dev tokens set no trend
            cells[_cell(r)][base.index(r["period"])] += r["amount"] or 0.0
    out = []
    # least squares over the base months, centred: the slope per month, from the base's mean
    centre = (n - 1) / 2
    spread = sum((i - centre) ** 2 for i in range(n))
    trend = b.params.trend_months
    for cell, a in cells.items():
        mean = _added(a) / n
        slope = _added((i - centre) * x for i, x in enumerate(a)) / spread if spread else 0.0
        for m in months:
            k = min(months_between(after, m), trend) + 1          # the trend stops after ``trend_months``
            amount = max(0.0, a[-1] if cell[4] == "pt" else mean + slope * (k + centre))
            if amount:
                out.append(_token_fact(*cell, period=m, amount=amount))
    # a project not live at the close (in build): its budget from go-live is its forecast, whatever the scope
    ms = set(months)
    for r in rows:
        if (r["fact_kind"] == "budget" and r.get("budget_row_kind") == "project" and r["period"] in ms
                and r["project_code"] in not_live and r["amount"]):
            out.append(_token_fact(r["business_unit_id"], r["business_line"], r["project_code"], r["account_code"],
                                   "hosted", True, r.get("project_has_cost"), r.get("target_ratio"),
                                   period=r["period"],
                                   amount=float(r["amount"])))
    return out


def _added(xs) -> float:
    """Left to right, as written by hand: ``sum`` compensates float rounding (Python 3.12), which moves the
    forecast by a cent here and there against the plain sum."""
    total = 0.0
    for x in xs:
        total += x
    return total


def token_spend(rows, b: Basis, months: list[str]) -> dict[str, float]:
    out = {m: 0.0 for m in months}
    for r in token_rows(rows, b, months):
        out[r["period"]] += r["amount"]
    return out


def project_cost_rows(rows, months: list[str]) -> list[dict]:
    ms = set(months)
    return [{**r, "scenario": "actual", "forecast": True} for r in rows
            if r["fact_kind"] == "project_cost" and r["scenario"] == "plan" and r["period"] in ms]


def project_cost(rows, months: list[str]) -> dict[str, dict[str, float]]:
    """``{"capex": {month: plan}, "opex": {month: plan}}`` from the register's plan rows."""
    out = {"capex": {m: 0.0 for m in months}, "opex": {m: 0.0 for m in months}}
    for r in project_cost_rows(rows, months):
        out[r["capex_opex"]][r["period"]] += r["amount"] or 0.0
    return out


def realisation_rates(rows, months: list[str], b: Basis) -> dict[tuple, float]:
    """Per (project, BU): realised / plan over ``months``, capped to [0, ``rate_cap``]; 1.0 without plan."""
    real: dict[tuple, float] = defaultdict(float)
    plan: dict[tuple, float] = defaultdict(float)
    ms = set(months)
    for r in rows:
        if r["period"] in ms:
            key = (r["project_code"], r["business_unit_id"])
            if is_counted_realised(r):
                real[key] += r["amount"] or 0.0
            elif is_counted_plan(r):
                plan[key] += r["amount"] or 0.0
    keys = set(real) | set(plan)
    return {k: (min(max(real[k] / plan[k], 0.0), b.params.rate_cap) if plan[k] > 0 else 1.0) for k in keys}


def benefit_rows(rows, rate_window: list[str], months: list[str], b: Basis) -> list[dict]:
    rates = realisation_rates(rows, rate_window, b)
    ms = set(months)
    return [{**r, "scenario": "realised", "forecast": True, "evidence_level": "forecast",
             "validation_status": "forecast", "flagged": False,
             "amount": rates.get((r["project_code"], r["business_unit_id"]), 1.0) * (r["amount"] or 0.0)}
            for r in rows if is_counted_plan(r) and r["period"] in ms]


def benefits(rows, rate_window: list[str], months: list[str], b: Basis) -> dict[str, float]:
    out = {m: 0.0 for m in months}
    for r in benefit_rows(rows, rate_window, months, b):
        out[r["period"]] += r["amount"]
    return out


def rows_for(rows, b: Basis, months: list[str]) -> list[dict]:
    """Every forecast row for ``months``: token spend, project cost, benefits."""
    return (token_rows(rows, b, months) + project_cost_rows(rows, months)
            + benefit_rows(rows, rate_months(b.as_at, b.params.rate_months), months, b))


def window_rows(rows, b: Basis, actual: list[str], forecast: list[str]) -> list[dict]:
    """A window's rows: its actual months, plus forecast rows for its remaining (``fy``) months."""
    ms = set(actual)
    out = [r for r in rows if r["period"] in ms]
    if forecast:
        out += rows_for(rows, b, forecast)
    return out
