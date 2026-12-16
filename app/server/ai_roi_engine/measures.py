"""The headline measures in Python, one per ``mv_ai_roi`` measure (same names in ``MEASURES``).

They run over ``reads.facts`` rows already cut to the selection and months. A parity test
keeps each one equal to the metric view's, so the app, Genie and the dashboards agree.

Ratios and net AI return come back as ``{"value": x}`` or ``{"value": None, "na": reason}``.
"""
from __future__ import annotations

from typing import Callable, Iterable

from .basis import Basis
from .facts import Row, is_actual_cost, is_claimed, is_counted_plan, is_counted_realised, is_token  # noqa: F401


def na(reason: str) -> dict:
    return {"value": None, "na": reason}


def val(x: float, digits: int = 2) -> dict:
    return {"value": round(x, digits)}


def money(x: float | None) -> float | None:
    """USD to the cent (None stays None: nothing to compare with)."""
    return None if x is None else round(x, 2)


def added(xs: Iterable[float | None]) -> float:
    """Left to right, None as 0, as the browser adds served figures (``sum`` compensates and can differ in the
    last bit)."""
    out = 0.0
    for x in xs:
        out += x or 0
    return out


def share(part: float, whole: float, digits: int = 4) -> dict:
    return val(part / whole, digits) if whole else na("no_data")


def in_months(rows: Iterable[Row], months: Iterable[str]) -> list[Row]:
    ms = set(months)
    return [r for r in rows if r["period"] in ms]


def _sum(rows: Iterable[Row], keep: Callable[[Row], bool], col: str = "amount") -> float:
    return float(sum((r[col] or 0) for r in rows if keep(r)))


# --- money --------------------------------------------------------------------------------------
def token_spend(rows) -> float:
    return _sum(rows, is_token)


def pt_spend(rows) -> float:
    return _sum(rows, lambda r: is_token(r) and r["source"] == "pt")


def ppt_spend(rows) -> float:
    return _sum(rows, lambda r: is_token(r) and r["source"] in ("hosted", "external"))


def unallocated_spend(rows) -> float:
    return _sum(rows, lambda r: is_token(r) and not r["bu_assigned"])


def no_project_spend(rows) -> float:
    return _sum(rows, lambda r: is_token(r) and r["project_code"] is None)


def token_budget(rows) -> float:
    return _sum(rows, lambda r: r["fact_kind"] == "budget")


def token_budget_to_date(rows, b: Basis) -> float:
    """Budget up to the open period: the facts view marks later months as forecast."""
    return _sum(rows, lambda r: r["fact_kind"] == "budget" and r["period"] <= b.as_at)


def realised(rows) -> float:
    return _sum(rows, is_counted_realised)


def realised_floor(rows) -> float:
    return _sum(rows, lambda r: is_counted_realised(r) and r["evidence_level"] in ("metered", "attested"))


def realised_pending(rows) -> float:
    """Claims waiting for finance: not counted until approved."""
    return _sum(rows, lambda r: is_claimed(r) and r["validation_status"] == "pending")


def flagged_benefits(rows) -> float:
    return _sum(rows, lambda r: r["fact_kind"] == "benefit" and r["scenario"] == "realised"
                and bool(r["benefit_counts"]) and bool(r["flagged"]))


def planned(rows) -> float:
    return _sum(rows, is_counted_plan)


def planned_to_date(rows, b: Basis) -> float:
    return _sum(rows, lambda r: is_counted_plan(r) and r["period"] <= b.as_at)


def ai_opex(rows) -> float:
    return _sum(rows, lambda r: is_token(r) or is_actual_cost(r, "opex"))


def ai_capex(rows) -> float:
    return _sum(rows, lambda r: is_actual_cost(r, "capex"))


def target_benefits(rows) -> float:
    """The benefits the return targets ask of this token spend: each dollar at its project's, unit's or the
    default target, so any scope rolls its units' targets up, weighted by spend."""
    return float(sum((r["amount"] or 0) * (r.get("target_ratio") or 0) for r in rows if is_token(r)))


def has_targets(rows) -> bool:
    """Targets are seeded (a facts view built before them has none)."""
    return any(r.get("target_ratio") is not None for r in rows if is_token(r))


def total_tokens(rows) -> float:
    return _sum(rows, is_token, "tokens")


def coverage(rows) -> float | None:
    """Share of token spend whose project has project cost recorded (None without token spend)."""
    spend = token_spend(rows)
    return None if spend == 0 else _sum(rows, lambda r: is_token(r) and r["project_has_cost"]) / spend


def has_actuals(rows, upto: str) -> bool:
    """Actual activity up to ``upto``: token spend, actual project cost or a counted realised benefit (not plan or
    budget alone)."""
    return any(r["period"] <= upto and (r["fact_kind"] == "token" or is_counted_realised(r)
                                        or (r["fact_kind"] == "project_cost" and r["scenario"] == "actual"))
               for r in rows)


# --- ratios and net AI return (with the spec's n/a rules) -------------------------------------
def rotu_of(benefits: float, spend: float, b: Basis, has_rows: bool) -> dict:
    if spend >= b.params.materiality_usd:
        return val((benefits - spend) / spend, 4)
    if spend < 0:
        return na("negative_spend")
    if not has_rows:
        # benefits claimed where no token spend sits (e.g. a benefit booked to another line): no return here
        return na("no_token_spend" if benefits else "no_data")
    return na("below_materiality")


def rotu(rows, b: Basis) -> dict:
    return rotu_of(realised(rows), token_spend(rows), b, any(is_token(r) for r in rows))


def rotu_floor(rows, b: Basis) -> dict:
    return rotu_of(realised_floor(rows), token_spend(rows), b, any(is_token(r) for r in rows))


def rotu_plan(rows, b: Basis) -> dict:
    """The budget comparison: (planned benefits - token budget) / token budget."""
    if not any(r["fact_kind"] == "budget" for r in rows):
        return na("no_budget")
    return rotu_of(planned(rows), token_budget(rows), b, True)


def rotu_target(rows, b: Basis) -> dict:
    """The target return on this token spend: (target benefits - spend) / spend, with ROTU's n/a rules."""
    if not has_targets(rows):
        return na("no_target")
    return rotu_of(target_benefits(rows), token_spend(rows), b, any(is_token(r) for r in rows))


def low_base(ratio: dict, spend: float, programme_spend, b: Basis) -> dict:
    """Mark a return whose token spend is under ``low_base_share`` of the whole programme's: it can swing on a
    small base. ``programme_spend``: a callable, so the programme is only read when a ratio has a value."""
    if ratio.get("value") is not None and spend < b.params.low_base_share * programme_spend():
        return {**ratio, "low_base": True}
    return ratio


def coverage_na(rows, b: Basis) -> dict | None:
    c = coverage(rows)
    if c is None:
        return na("no_token_spend" if realised(rows) else "no_data")
    if c < b.params.coverage_threshold:
        # most of the token spend carries no project code: tagging is the fix, not the cost register
        if no_project_spend(rows) > b.params.untagged_share * token_spend(rows):
            return na("untagged_spend")
        return na("no_project_cost" if c == 0 else "low_project_cost_coverage")
    return None


def net_ai_return(rows, b: Basis) -> dict:
    return coverage_na(rows, b) or val(realised(rows) - ai_opex(rows))


def net_ai_return_floor(rows, b: Basis) -> dict:
    return coverage_na(rows, b) or val(realised_floor(rows) - ai_opex(rows))


# metric-view name -> Python measure (the parity test walks this)
MEASURES: dict[str, Callable] = {
    "Token Spend": token_spend, "PT Spend": pt_spend, "Pay-per-token Spend": ppt_spend,
    "Unallocated Spend": unallocated_spend, "No-project Spend": no_project_spend,
    "Token Budget": token_budget, "Token Budget To Date": token_budget_to_date,
    "Realised Benefits": realised, "Realised Benefits Floor": realised_floor,
    "Realised Benefits Pending": realised_pending,
    "Flagged Benefits": flagged_benefits, "Planned Benefits": planned,
    "Planned Benefits To Date": planned_to_date, "AI OpEx": ai_opex,
    "AI CapEx": ai_capex, "Project Cost Coverage": coverage, "Return on Tokens Used": rotu,
    "Return on Tokens Used Floor": rotu_floor,
    "Net AI Return": net_ai_return, "Net AI Return Floor": net_ai_return_floor, "Total Tokens": total_tokens,
    "Target Benefits": target_benefits, "Target Return on Tokens Used": rotu_target,
}
NEEDS_SETTINGS = {"Token Budget To Date", "Planned Benefits To Date", "Return on Tokens Used",
                  "Return on Tokens Used Floor", "Net AI Return",
                  "Net AI Return Floor", "Target Return on Tokens Used"}


def evaluate(name: str, rows, b: Basis):
    """A measure's plain value (None for n/a), for comparing with the metric view."""
    out = MEASURES[name](rows, b) if name in NEEDS_SETTINGS else MEASURES[name](rows)
    return out["value"] if isinstance(out, dict) else out
