"""Demo registers: the project register (master data) and the project cost register (plan + actual)."""
from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd

from ..schemas import AI_ROI_TABLES
from .profiles import PROFILES
from .system_tables import OPEN_PERIOD

HORIZON = "2027-05"              # last forecast month the displayed calendar needs (seed calendar)
FIRST_PERIOD = "2024-07"
CAPEX_SHARE = 0.6                # of lifetime other spend
CAPEX_MONTHS = range(-3, 3)      # launch - 3 .. launch + 2: setup and development
ACTUAL_NOISE = 0.08
# (category, gl account, share) within CapEx and within OpEx
CAPEX_MIX = (("people", "60000", 0.6), ("contractors_vendors", "66000", 0.4))
OPEX_MIX = (("people", "60000", 0.4), ("licences", "67000", 0.3), ("platform", "67000", 0.3))
SHARED = ("BU-900", "Shared Services")


def _bl_map(industry: str, business_line_map: dict[str, str] | None) -> dict[str, str]:
    if business_line_map is None:
        from industry_profiles import profile
        business_line_map = profile(industry)["business_line"]
    return business_line_map or {}


def _rng(industry: str, what: str) -> np.random.Generator:
    return np.random.default_rng(int(hashlib.sha256(f"ai-roi-v2:{industry}:{what}".encode()).hexdigest()[:8], 16))


def _periods(start: str, end: str) -> list[str]:
    return [p.strftime("%Y-%m") for p in pd.period_range(start, end, freq="M")]


def _shift(period: str, months: int) -> str:
    return (pd.Period(period, "M") + months).strftime("%Y-%m")


def run_rate_by_project(truth_ledger: pd.DataFrame) -> pd.Series:
    """Annualised token spend per project: the last three closed months x 4."""
    last3 = _periods(_shift(OPEN_PERIOD, -2), OPEN_PERIOD)
    tl = truth_ledger[truth_ledger.period.isin(last3) & truth_ledger.project_code.notna()]
    return tl.groupby("project_code").amount_usd.sum().astype(float) * 4


def planned_run_rate(industry: str, truth_ledger: pd.DataFrame) -> pd.Series:
    """Annualised token spend per project: the actual run rate, or, for a project not live at the close,
    its planned share of the programme's (the business case's sizing)."""
    rr = run_rate_by_project(truth_ledger)
    last3 = _periods(_shift(OPEN_PERIOD, -2), OPEN_PERIOD)
    programme = float(truth_ledger[truth_ledger.period.isin(last3)].amount_usd.astype(float).sum()) * 4
    for pr in PROFILES[industry].projects:
        if pr.launch_period > OPEN_PERIOD and pr.code not in rr.index:
            rr[pr.code] = pr.planned_token_share * programme
    return rr


def build_project_register(industry: str, business_line_map: dict[str, str] | None = None) -> pd.DataFrame:
    """``ai_roi_project``: one row per project; business lines relabelled for the industry."""
    bl_map = _bl_map(industry, business_line_map)
    p = PROFILES[industry]
    expected: dict[str, list[str]] = {}
    for svc in p.services:
        codes = [svc.tag_project, *(k[2] for k in (svc.request_tag_mix or {}))]
        for code in sorted({c for c in codes if c}):
            expected.setdefault(code, []).append(svc.name)
    for ep in p.pt_endpoints:
        if ep.tag_project:
            expected.setdefault(ep.tag_project, []).append(ep.endpoint_id)
    rows = [{
        "project_code": pr.code, "project_name": pr.name, "launch_period": pr.launch_period,
        "customer_facing": pr.customer_facing,
        "business_line": bl_map.get(pr.business_line, pr.business_line),
        "has_project_cost": pr.has_project_cost, "owner": pr.owner,
        "expected_services": sorted(expected.get(pr.code, [])),
        "phase": pr.phase, "ramp_up_months": pr.ramp_up_months,
    } for pr in p.projects]
    return pd.DataFrame(rows, columns=[c.name for c in AI_ROI_TABLES["ai_roi_project"]])


def build_project_cost(industry: str, truth_ledger: pd.DataFrame,
                       business_line_map: dict[str, str] | None = None) -> pd.DataFrame:
    """``ai_roi_project_cost``: plan through the horizon, actual through the open period.

    Lifetime other spend = ``scale.other_spend_multiple`` x the project's annual token spend;
    CapEx front-loaded around launch, OpEx flat afterwards. Never contains token cost.
    """
    bl_map = _bl_map(industry, business_line_map)
    p = PROFILES[industry]
    rng = _rng(industry, "project_cost")
    run_rate = planned_run_rate(industry, truth_ledger)
    rows = []
    for pr in p.projects:
        if not pr.has_project_cost:
            continue
        lifetime = p.scale.other_spend_multiple * float(run_rate.get(pr.code, 0.0))
        capex_periods = [q for q in (_shift(pr.launch_period, k) for k in CAPEX_MONTHS)
                         if FIRST_PERIOD <= q <= HORIZON]
        opex_periods = _periods(_shift(pr.launch_period, max(CAPEX_MONTHS) + 1), HORIZON)
        # a go-live near the horizon leaves no CapEx or OpEx months to plan in: plan what fits
        monthly = {"capex": CAPEX_SHARE * lifetime / len(capex_periods) if capex_periods else 0.0,
                   "opex": (1 - CAPEX_SHARE) * lifetime / len(opex_periods) if opex_periods else 0.0}
        splits = [(bu, bl_map.get(pr.business_line, pr.business_line), False, share * (1 - pr.shared_cost_share))
                  for bu, share in pr.bu_shares.items()]
        if pr.shared_cost_share:
            splits.append((SHARED[0], bl_map.get(SHARED[1], SHARED[1]), True, pr.shared_cost_share))
        for kind, periods, mix in (("capex", capex_periods, CAPEX_MIX), ("opex", opex_periods, OPEX_MIX)):
            for period in periods:
                for bu, line, shared, share in splits:
                    for category, account, cat_share in mix:
                        plan = monthly[kind] * share * cat_share
                        base = dict(period=period, project_code=pr.code, business_unit_id=bu, business_line=line,
                                    is_shared=shared, cost_category=category, capex_opex=kind, gl_account=account)
                        rows.append({**base, "scenario": "plan", "amount_usd": round(plan, 2)})
                        if period <= OPEN_PERIOD:
                            actual = plan * float(rng.normal(1.0, ACTUAL_NOISE))
                            rows.append({**base, "scenario": "actual", "amount_usd": round(actual, 2)})
    return pd.DataFrame(rows, columns=[c.name for c in AI_ROI_TABLES["ai_roi_project_cost"]])
