"""The headline: return on token spend and net AI return with their floors, comparisons and caveats, the full
year, and the context shares (spec "Headline metrics").

``months`` are seed months: ``actual`` (the window, to the last closed month), ``forecast`` (``fy``'s remaining
months) and ``compare`` (the comparison's months).
"""
from __future__ import annotations

from . import forecast as F
from . import measures as M
from . import tones as T
from .basis import Basis
from .measures import low_base
from .spend import cost_coverage as _cost_coverage
from .spend import plan_cost as _plan_cost

def summary(rows: list[dict], months: dict[str, list[str]], b: Basis, *, compare_budget: bool, compare_ok: bool,
            programme_spend) -> dict:
    """The headline's figures for one window. Only approved claims count; the floor and "with pending" are
    measured to date (actual benefits against actual spend), never against forecast spend."""
    act = F.window_rows(rows, b, months["actual"], months["forecast"])
    cmp = M.in_months(rows, months["compare"])
    spend = M.token_spend(act)
    if not compare_ok:
        rotu_cmp, net_cmp = M.na("no_data"), M.na("no_data")
    elif compare_budget:
        rotu_cmp = M.rotu_plan(cmp, b)
        net_cmp = M.coverage_na(act, b) or M.val(M.planned(cmp) - M.token_budget(cmp) - _plan_cost(cmp, "opex"))
    else:
        rotu_cmp, net_cmp = M.rotu(cmp, b), M.net_ai_return(cmp, b)
    forecast = sum(r["amount"] or 0 for r in act if r.get("forecast") and M.is_counted_realised(r))
    done = M.in_months(rows, months["actual"])
    pending = M.realised_pending(done)
    rotu, net = low_base(M.rotu(act, b), spend, programme_spend, b), M.net_ai_return(act, b)
    if M.realised(act) == 0 and pending > 0:
        # only approved claims count; with none approved yet it is "not yet reviewed", not "no return"
        rotu, net = {**rotu, **M.na("pending_validation")}, M.na("pending_validation")
    with_pending = M.rotu_of(M.realised(done) + pending, M.token_spend(done), b,
                             any(M.is_token(r) for r in done)) if pending else None
    latest = M.in_months(rows, [b.as_at])
    r = M.money
    target = M.rotu_target(act, b)
    spend_cmp = r(M.token_budget(cmp) if compare_budget else M.token_spend(cmp)) if compare_ok else None
    real, planned = r(M.realised(act)), r(M.planned(M.in_months(rows, months["actual"] + months["forecast"])))
    ben_cmp = r(M.planned(cmp) if compare_budget else M.realised(cmp)) if compare_ok else None
    return {"rotu": {**rotu, "floor": M.rotu_floor(done, b), "with_pending": with_pending,
                     "compare": rotu_cmp, "floor_to_date": bool(months["forecast"]), "target": target,
                     "tone": T.target(rotu["value"], target["value"]),
                     "change_tone": T.change(rotu["value"], rotu_cmp["value"], "ratio", b)},
            "net_ai_return": {**net, "floor": M.net_ai_return_floor(done, b), "compare": net_cmp,
                              "change_tone": T.change(net["value"], net_cmp["value"], "money", b)},
            "token_spend": {"value": r(spend), "compare": spend_cmp,
                            "change_tone": T.overspend(r(spend), spend_cmp, b) if compare_budget else T.NEUTRAL,
                            "pt": r(M.pt_spend(act)), "pt_share": M.share(M.pt_spend(act), spend)},
            "benefits": {"realised": real, "pending": r(M.realised_pending(act)),
                         "tone": T.attainment((real or 0) / planned, b) if (planned or 0) > 0 else T.NEUTRAL,
                         "change_tone": T.change(real, ben_cmp, "money", b),
                         "forecast": r(forecast),
                         "pending_latest": r(M.realised_pending(M.in_months(latest, months["actual"]))),
                         "flagged": r(M.flagged_benefits(act)), "floor": r(M.realised_floor(act)),
                         "planned": planned,
                         "target": r(M.target_benefits(act)) if M.has_targets(act) else None,
                         "compare": ben_cmp,
                         "by_evidence": {e: r(sum(x["amount"] or 0 for x in act if M.is_counted_realised(x)
                                                  and x["evidence_level"] == e))
                                         for e in ("metered", "attested", "modelled", "forecast")}},
            "ai_opex": r(M.ai_opex(act)), "ai_capex": r(M.ai_capex(act)),
            "context": {"project_code_coverage": M.share(spend - M.no_project_spend(act), spend),
                        "project_cost_coverage": _cost_coverage(act)}}


def full_year(rows: list[dict], b: Basis, actual: list[str], forecast: list[str]) -> dict:
    """The full year: actuals to the last closed month plus the forecast to December, against the full-year
    budget and plan."""
    act = M.in_months(rows, actual) + F.rows_for(rows, b, forecast)
    plan = M.in_months(rows, actual + forecast)
    spend = M.token_spend(act)
    r = M.money
    out = {"token_spend": r(spend), "token_budget": r(M.token_budget(plan)),
           "benefits": r(M.realised(act)), "planned_benefits": r(M.planned(plan)),
           "rotu": M.rotu_of(M.realised(act), spend, b, any(M.is_token(x) for x in act)),
           "rotu_budget": M.rotu_plan(plan, b),
           "project_spend": {"capex": r(M.ai_capex(act)), "capex_plan": r(_plan_cost(plan, "capex")),
                             "opex": r(M.ai_opex(act) - spend), "opex_plan": r(_plan_cost(plan, "opex"))}}
    ps = out["project_spend"]
    actual, planned = M.added([out["token_spend"], ps["opex"], ps["capex"]]), \
        M.added([out["token_budget"], ps["opex_plan"], ps["capex_plan"]])
    out["all_in"] = {"actual": actual, "plan": planned}
    out["tones"] = {"all_in": T.overspend(actual, planned, b),
                    "token_spend": T.overspend(out["token_spend"], out["token_budget"], b),
                    "opex": T.overspend(ps["opex"], ps["opex_plan"], b),
                    "capex": T.overspend(ps["capex"], ps["capex_plan"], b)}
    return out


def pct_of_revenue(act: list[dict], revenue: float, project_selected: bool) -> dict:
    """Token spend (actual months) as a share of the same entity's revenue; n/a for a project, which has none."""
    if project_selected:
        return M.na("not_applicable")
    if revenue <= 0:
        return M.na("no_revenue")
    return M.val(M.token_spend([r for r in act if not r.get("forecast")]) / revenue, 6)


def month_point(rows: list[dict]) -> dict:
    """One month of the evolution chart: all-in AI spend split three ways, approved and pending benefits."""
    spend = M.token_spend(rows)
    r = M.money
    return {"token_spend": r(spend), "other_opex": r(M.ai_opex(rows) - spend), "capex": r(M.ai_capex(rows)),
            "benefits": r(M.realised(rows)), "pending": r(M.realised_pending(rows))}


def data_quality(act: list[dict], flagged_claims: int) -> dict:
    """How solid the window's figures are: coverage, unallocated and pending shares, and what return on token spend
    leaves out (the rest of the all-in AI spend)."""
    spend, realised = M.token_spend(act), M.realised(act)
    return {"project_code_coverage": M.share(spend - M.no_project_spend(act), spend),
            "project_cost_coverage": _cost_coverage(act),
            "unallocated_share": M.share(M.unallocated_spend(act), spend),
            "pending_share": M.share(M.realised_pending(act), realised),
            "modelled_share": M.share(realised - M.realised_floor(act), realised),
            "flagged_claims": flagged_claims,
            "token_share_of_ai_spend": M.share(spend, M.ai_opex(act) + M.ai_capex(act))}
