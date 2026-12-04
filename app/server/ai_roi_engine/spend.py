"""AI spend against budget and plan, the buckets that are not a project, coverage, contribution and the target mix.

Rows are fact rows already cut to a window (``forecast.window_rows``); keys come back as ids (business unit,
project code or a bucket key): the API adds the names.
"""
from __future__ import annotations

from collections import defaultdict

from . import measures as M
from . import tones as T
from .basis import Basis

UNALLOCATED, NO_PROJECT, SHARED = "UNALLOCATED", "NO_PROJECT", "SHARED_PROJECT_COST"
BUCKETS = (UNALLOCATED, SHARED, NO_PROJECT)


def is_unallocated(r: dict) -> bool:
    """Token spend with no BU resolved, or the budget's expected leakage for it."""
    return (r["fact_kind"] == "token" and not r["bu_assigned"]) or r.get("budget_row_kind") == "expected_unallocated"


def plan_cost(rows: list[dict], kind: str) -> float:
    """The project cost register's plan for ``kind`` (capex / opex), actual-month plan rows only."""
    return sum(r["amount"] or 0 for r in rows if r["fact_kind"] == "project_cost" and r["scenario"] == "plan"
               and r["capex_opex"] == kind and not r.get("forecast"))


def code_coverage_other(rows: list[dict]) -> dict:
    """Share of other project spend (the cost register's actuals) booked to a project code."""
    cost = [r for r in rows if M.is_actual_cost(r, "capex") or M.is_actual_cost(r, "opex")]
    total = sum(r["amount"] or 0 for r in cost)
    return M.share(sum(r["amount"] or 0 for r in cost if r["project_code"] is not None), total)


def cost_coverage(rows: list[dict]) -> dict:
    cov = M.coverage(rows)
    return M.na("no_data") if cov is None else M.val(cov, 4)


def toned_coverage(v: dict, b: Basis) -> dict:
    """A coverage share with its tone."""
    return {**v, "tone": T.coverage(v["value"], b)}


def code_coverage_tokens(rows: list[dict]) -> dict:
    spend = M.token_spend(rows)
    return M.share(spend - M.no_project_spend(rows), spend)


def spend_vs_plan(act: list[dict], plan: list[dict]) -> dict:
    """All-in AI spend against budget and plan: token spend vs token budget, other OpEx and CapEx vs plan."""
    t, o, k = M.token_spend(act), M.ai_opex(act) - M.token_spend(act), M.ai_capex(act)
    tb, op, kp = M.token_budget(plan), plan_cost(plan, "opex"), plan_cost(plan, "capex")
    r = M.money
    return {"token_spend": r(t), "token_budget": r(tb), "other_opex": r(o), "opex_plan": r(op),
            "capex": r(k), "capex_plan": r(kp), "total": r(t + o + k), "plan": r(tb + op + kp)}


def spend_by_month(act: list[dict], plan_rows: list[dict], months: list[str], b: Basis) -> list[dict]:
    """``months`` one by one, each against its budget and plan (``act`` holds the forecast rows of later months).
    The tone is the stack's (its three parts as shown) against the month's budget and plan."""
    out = []
    for m in months:
        x = spend_vs_plan(M.in_months(act, [m]), M.in_months(plan_rows, [m]))
        stack = M.added([x["token_spend"], x["other_opex"], x["capex"]])
        out.append({"period": m, **x, "tone": T.overspend(stack, x["plan"] or 0, b)})
    return out


def spend_by_project(act: list[dict], plan: list[dict], b: Basis) -> list[dict]:
    """The window's spend vs plan per project, with the no-project and unallocated buckets, biggest overspend first.

    No business unit: one bucket whatever project it is tagged with, as the Corporate unallocated card holds it and
    as the budget plans it (the expected level covers all of it). Otherwise no project code at a BU is a bucket of
    its own."""
    def key(r):
        if is_unallocated(r):
            return UNALLOCATED
        return r["project_code"] or NO_PROJECT
    keys = {key(r) for r in act + plan if r["fact_kind"] in ("token", "budget", "project_cost")}
    out = []
    for k in keys:
        mine = (lambda rows: [r for r in rows if key(r) == k])
        row = spend_vs_plan(mine(act), mine(plan))
        if not (row["total"] or row["plan"]):
            continue
        out.append({"project_code": k, "bucket": k in (NO_PROJECT, UNALLOCATED), **row,
                    "variance": M.money((row["total"] or 0) - (row["plan"] or 0)),
                    "tone": T.overspend(row["total"], row["plan"], b)})
    return sorted(out, key=lambda x: -(x["variance"] or 0))


def no_project_by_bu(act: list[dict], b: Basis) -> list[dict]:
    """Token spend a business unit used without a project code, and its share of the unit's token spend, the
    largest first (unallocated spend has no unit and is shown apart). The tone is the unit's code coverage's."""
    no_project, bu_spend = defaultdict(float), defaultdict(float)
    for r in act:
        if M.is_token(r) and r["bu_assigned"]:
            bu_spend[r["business_unit_id"]] += r["amount"] or 0
            if r["project_code"] is None:
                no_project[r["business_unit_id"]] += r["amount"] or 0
    def row(k, v):
        sh = M.share(v, bu_spend[k])
        return {"business_unit_id": k, "token_spend": M.money(v), "share_of_bu": sh,
                "tone": T.coverage(None if sh["value"] is None else 1 - sh["value"], b)}
    return sorted((row(k, v) for k, v in no_project.items()), key=lambda x: -(x["token_spend"] or 0))


def unallocated(act: list[dict], plan: list[dict], project_all: bool) -> dict:
    """Corporate unallocated spend, and against what the budget allows for it (budgeted without a project code,
    so only for the whole programme)."""
    value = M.unallocated_spend(act)
    out = {"value": M.money(value), "expected": None, "excess": None}
    if project_all:
        expected = sum(r["amount"] or 0 for r in plan if r["fact_kind"] == "budget"
                       and r["budget_row_kind"] == "expected_unallocated")
        out.update(expected=M.money(expected), excess=M.money(value - expected))
    return out


def ai_spend(act: list[dict], plan: list[dict], b: Basis) -> dict:
    """The AI spend tab's figures for one window (``plan``: the same months' budget and plan rows)."""
    spend, budget = M.token_spend(act), M.token_budget(plan)
    r = M.money

    def vs(value, plan_):
        return {"value": value, "plan": plan_, "tone": T.overspend(value, plan_, b)}
    return {"token_spend": {"value": r(spend), "budget": r(budget), "variance": r(spend - budget),
                            "tone": T.overspend(r(spend), r(budget), b),
                            "pt": r(M.pt_spend(act)), "pay_per_token": r(M.ppt_spend(act)),
                            "pt_share": M.share(M.pt_spend(act), spend)},
            "project_spend": {"capex": vs(r(M.ai_capex(act)), r(plan_cost(plan, "capex"))),
                              "opex": vs(r(M.ai_opex(act) - spend), r(plan_cost(plan, "opex")))},
            "ai_capex": r(M.ai_capex(act)), "ai_opex": r(M.ai_opex(act)),
            "coverage": {"project_code": {"token_spend": toned_coverage(code_coverage_tokens(act), b),
                                          "other_project_spend": toned_coverage(code_coverage_other(act), b)},
                         "project_cost": toned_coverage(cost_coverage(act), b)}}


# --- contribution -----------------------------------------------------------------------------------------
def _entity_key(r: dict) -> str:
    if r["fact_kind"] == "token" and not r["bu_assigned"]:
        return UNALLOCATED
    if r["fact_kind"] == "project_cost" and r["shared_project_cost"]:
        return SHARED
    return r["business_unit_id"]


def _project_key(r: dict) -> str:
    return r["project_code"] or NO_PROJECT


def contribution_row(rows: list[dict], b: Basis, programme_spend) -> dict:
    """One row of the contribution table: spend, benefits and the returns, recomputed at the row."""
    ben, t = M.realised(rows), M.token_spend(rows)
    rotu, tgt = M.low_base(M.rotu(rows, b), t, programme_spend, b), M.rotu_target(rows, b)
    r = M.money
    return {"token_spend": r(t), "ai_opex": r(M.ai_opex(rows)), "ai_capex": r(M.ai_capex(rows)),
            "benefits": r(ben), "net_token_return": r(ben - t), "net_ai_return": M.net_ai_return(rows, b),
            "project_cost_coverage": cost_coverage(rows), "rotu": {**rotu, "tone": T.target(rotu["value"], tgt["value"])},
            "rotu_target": tgt}


def contribution(act: list[dict], by: str, b: Basis, programme_spend) -> dict:
    """Where the return comes from, by entity, project or both: rows that add up to the total, buckets last.

    A group with only budget or plan has nothing to show. Rows whose net AI return is
    n/a still hold dollars: ``net_ai_return_not_covered`` is the reconciling figure that makes the rows add up."""
    key = {"entity": lambda r: (_entity_key(r),), "project": lambda r: (_project_key(r),),
           "matrix": lambda r: (_entity_key(r), _project_key(r))}[by]
    groups: dict[tuple, list] = defaultdict(list)
    for r in act:
        groups[key(r)].append(r)
    rows = []
    for k, g in groups.items():
        if not M.has_actuals(g, b.as_at) and not any(r.get("forecast") for r in g):
            continue
        item: dict = {}
        if by in ("entity", "matrix"):
            item["business_unit_id"] = k[0]
        if by in ("project", "matrix"):
            item["project_code"] = k[-1]
        item["bucket"] = any(x in BUCKETS for x in k)
        row = contribution_row(g, b, programme_spend)
        if item["bucket"]:                  # a bucket is not judged against a target
            row["rotu"] = {**row["rotu"], "tone": T.NEUTRAL}
        rows.append({**item, **row})
    rows.sort(key=lambda x: (x["bucket"], -(x["net_token_return"] or 0)))
    not_covered = sum((r["benefits"] or 0) - (r["ai_opex"] or 0) for r in rows if r["net_ai_return"]["value"] is None)
    return {"rows": rows, "total": {**contribution_row(act, b, programme_spend),
                                    "net_ai_return_not_covered": M.money(not_covered)}}


# --- targets ----------------------------------------------------------------------------------------------
def target_return(ratio: float) -> float:
    """A target as set ($ of approved benefits per $1 of token spend) as a return on token spend (3.0 -> +200%)."""
    return round(ratio - 1, 4)


def target_mix(act: list[dict], own_project_targets: set[str], b: Basis) -> list[dict]:
    """Where the window's target comes from: the token spend by what sets its target, with the target that spend
    carries. The consolidated target is their spend-weighted roll-up, so it moves with this mix: more untagged spend,
    or a project spread over other units, shifts it without any target changing."""
    def kind(r: dict) -> str:
        if not r["bu_assigned"]:
            return "unallocated"
        if r["project_code"] is None:
            return "untagged"
        return "project" if r["project_code"] in own_project_targets else "unit"
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in act:
        if M.is_token(r):
            groups[kind(r)].append(r)
    total = sum(M.token_spend(g) for g in groups.values())
    order = ("unit", "project", "untagged", "unallocated")
    return [{"kind": k, "token_spend": M.money(M.token_spend(groups[k])), "share": M.share(M.token_spend(groups[k]), total),
             "target": M.rotu_target(groups[k], b)} for k in order if k in groups]
