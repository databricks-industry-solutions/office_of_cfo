"""A project in build at the close: CapEx spent before go-live, no token spend, a business case from go-live."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_roi.demo.benefits import build_benefits  # noqa: E402
from ai_roi.demo.budget import build_token_budget  # noqa: E402
from ai_roi.demo.gl import gl_aggregates_from_parquet  # noqa: E402
from ai_roi.demo.profiles import PROFILES  # noqa: E402
from ai_roi.demo.registers import build_project_cost  # noqa: E402
from ai_roi.demo.system_tables import OPEN_PERIOD, build_system_tables  # noqa: E402
from industry_profiles import INDUSTRIES  # noqa: E402

GL = gl_aggregates_from_parquet()


@pytest.fixture(scope="module", params=["software", "capmarkets"])
def built(request):
    ind = request.param
    tl = build_system_tables(ind, GL)["ai_roi_truth_ledger"]
    return ind, tl, build_project_cost(ind, tl), build_token_budget(ind, tl), build_benefits(ind, GL, tl)


def _in_build(ind):
    return next(p for p in PROFILES[ind].projects if p.launch_period > OPEN_PERIOD)


def test_every_industry_has_one_project_in_build():
    for ind in INDUSTRIES:
        assert sum(p.launch_period > OPEN_PERIOD for p in PROFILES[ind].projects) == 1, ind


def test_build_spends_capex_before_go_live_and_no_tokens(built):
    ind, tl, cost, _, _ = built
    pr = _in_build(ind)
    assert not (tl.project_code == pr.code).any()
    actual = cost[(cost.project_code == pr.code) & (cost.scenario == "actual")]
    assert len(actual) and (actual.capex_opex == "capex").all() and (actual.period <= OPEN_PERIOD).all()
    plan = cost[(cost.project_code == pr.code) & (cost.scenario == "plan")]
    assert (plan.capex_opex == "opex").any()                        # the run cost is in the plan


def test_business_case_and_budget_start_at_go_live(built):
    ind, _, _, budget, benefits = built
    pr = _in_build(ind)
    b = budget[budget.project_code == pr.code]
    assert len(b) and b.period.min() == pr.launch_period and (b.budget_usd > 0).all()
    mine = benefits[benefits.project_code == pr.code]
    assert (mine.scenario == "plan").all() and mine.period.min() > pr.launch_period
    assert float(mine.benefit_amount.astype(float).sum()) > 0
