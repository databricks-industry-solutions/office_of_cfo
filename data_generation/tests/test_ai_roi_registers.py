"""Project register and project cost register: contract, overlap rule, CapEx timing, lifetime band."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

DATA_GENERATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA_GENERATION))

from ai_roi.demo.gl import gl_aggregates_from_parquet  # noqa: E402
from ai_roi.demo.profiles import PROFILES  # noqa: E402
from ai_roi.demo.registers import (HORIZON, build_project_cost, build_project_register, planned_run_rate,  # noqa: E402
                                   run_rate_by_project)
from ai_roi.demo.system_tables import OPEN_PERIOD, build_system_tables  # noqa: E402
from ai_roi.schemas import AI_ROI_TABLES  # noqa: E402
from industry_profiles import INDUSTRIES  # noqa: E402

CATEGORIES = {"people": "60000", "contractors_vendors": "66000", "licences": "67000", "platform": "67000"}


@pytest.fixture(scope="module")
def built():
    gl = gl_aggregates_from_parquet()
    out = {}
    for ind in INDUSTRIES:
        tl = build_system_tables(ind, gl)["ai_roi_truth_ledger"]
        out[ind] = (build_project_register(ind), build_project_cost(ind, tl), tl)
    return out


def test_contracts(built):
    reg, cost, _ = built["software"]
    assert list(reg.columns) == [c.name for c in AI_ROI_TABLES["ai_roi_project"]]
    assert list(cost.columns) == [c.name for c in AI_ROI_TABLES["ai_roi_project_cost"]]


def test_register_matches_profiles(built):
    for ind, (reg, _, _) in built.items():
        assert list(reg.project_code) == [p.code for p in PROFILES[ind].projects]
        assert reg.business_line.notna().all()
        live = reg.launch_period <= OPEN_PERIOD
        assert reg[live].expected_services.map(len).gt(0).all(), ind      # not live yet: no services
        assert (~live).sum() == 1 and reg[~live].phase.eq("build").all(), ind   # one in build, set by the PMO
        assert reg[live].phase.isna().all(), ind                            # the rest derived from the dates


def test_categories_classes_and_accounts(built):
    for ind, (_, cost, _) in built.items():
        assert set(cost.cost_category) <= set(CATEGORIES), ind
        assert (cost.gl_account == cost.cost_category.map(CATEGORIES)).all()
        assert set(cost.capex_opex) == {"capex", "opex"}
        assert not cost.cost_category.str.contains("token|model_serving").any()   # the overlap rule
        assert (cost.amount_usd > 0).all()


def test_capex_is_front_loaded(built):
    for ind, (_, cost, _) in built.items():
        launch = {p.code: pd.Period(p.launch_period, "M") for p in PROFILES[ind].projects}
        capex = cost[(cost.capex_opex == "capex") & (cost.scenario == "plan")]
        offset = capex.apply(lambda r: (pd.Period(r.period, "M") - launch[r.project_code]).n, axis=1)
        near = capex[offset.abs() <= 3].groupby("project_code").amount_usd.sum()
        assert (near / capex.groupby("project_code").amount_usd.sum() >= 0.7).all(), ind


def test_plan_and_actual_at_the_same_grain(built):
    grain = ["period", "project_code", "business_unit_id", "business_line", "is_shared",
             "cost_category", "capex_opex", "gl_account"]
    for ind, (_, cost, _) in built.items():
        plan = cost[cost.scenario == "plan"]
        actual = cost[cost.scenario == "actual"]
        assert plan.period.max() == HORIZON and actual.period.max() == OPEN_PERIOD
        keys = lambda df: set(map(tuple, df[grain].itertuples(index=False)))  # noqa: E731
        assert keys(actual) == keys(plan[plan.period <= OPEN_PERIOD]), ind
        assert not cost.duplicated(grain + ["scenario"]).any()


def test_projects_without_cost_have_no_rows(built):
    for ind, (reg, cost, _) in built.items():
        has = set(reg[reg.has_project_cost].project_code)
        assert set(cost.project_code) == has, ind
        assert len(set(reg.project_code) - has) == 1


def test_shared_rows_only_at_bu_900(built):
    for ind, (_, cost, _) in built.items():
        assert (cost[cost.is_shared].business_unit_id == "BU-900").all()
        assert cost.is_shared.any(), ind


def test_lifetime_ratio_in_band(built):
    for ind, (_, cost, tl) in built.items():
        plan = cost[cost.scenario == "plan"].groupby("project_code").amount_usd.sum()
        ratio = plan / planned_run_rate(ind, tl).reindex(plan.index)    # not live yet: its planned run rate
        assert ratio.between(1.0, 2.0).all(), (ind, ratio.to_dict())


def test_a_go_live_near_the_horizon_does_not_crash(monkeypatch, built):
    import dataclasses
    from ai_roi.demo import registers as R
    ind, (_, _, tl) = next(iter(built.items()))
    p = PROFILES[ind]
    late = [dataclasses.replace(pr, launch_period="2027-04") if pr.launch_period > OPEN_PERIOD else pr
            for pr in p.projects]
    monkeypatch.setitem(R.PROFILES, ind, dataclasses.replace(p, projects=late))
    cost = R.build_project_cost(ind, tl)
    assert (cost.period <= HORIZON).all()
