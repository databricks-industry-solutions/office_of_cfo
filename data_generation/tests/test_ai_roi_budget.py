"""Token budget: range, row kinds, FY totals vs actual, planned leakage."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

DATA_GENERATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA_GENERATION))

from ai_roi.demo.budget import build_token_budget  # noqa: E402
from ai_roi.demo.gl import gl_aggregates_from_parquet  # noqa: E402
from ai_roi.demo.registers import FIRST_PERIOD, HORIZON, _periods  # noqa: E402
from ai_roi.demo.system_tables import OPEN_PERIOD, build_system_tables  # noqa: E402
from ai_roi.schemas import AI_ROI_TABLES  # noqa: E402
from industry_profiles import INDUSTRIES  # noqa: E402


@pytest.fixture(scope="module")
def built():
    gl = gl_aggregates_from_parquet()
    out = {}
    for ind in INDUSTRIES:
        tl = build_system_tables(ind, gl)["ai_roi_truth_ledger"]
        out[ind] = (build_token_budget(ind, tl), tl)
    return out


def test_contract_and_range(built):
    for ind, (b, _) in built.items():
        assert list(b.columns) == [c.name for c in AI_ROI_TABLES["ai_roi_token_budget"]]
        assert set(b.period) == set(_periods(FIRST_PERIOD, HORIZON)), ind
        assert (b.budget_usd >= 0).all()
        assert not b.duplicated(["period", "business_unit_id", "business_line", "project_code",
                                 "account_code", "row_kind"]).any()


def test_row_kinds(built):
    for ind, (b, _) in built.items():
        assert set(b.row_kind) == {"project", "no_project", "expected_unallocated"}, ind
        assert b[b.row_kind == "project"].project_code.notna().all()
        assert b[b.row_kind != "project"].project_code.isna().all()
        eu = b[b.row_kind == "expected_unallocated"]
        assert (eu.business_unit_id == "BU-900").all() and eu.groupby("period").size().eq(1).all()
        assert (b[b.row_kind == "no_project"].business_unit_id != "BU-900").all()


def test_fy_totals_near_actual(built):
    for ind, (b, tl) in built.items():
        for lo, hi in (("2025-01", "2025-12"), ("2026-01", OPEN_PERIOD)):
            bud = float(b[b.period.between(lo, hi)].budget_usd.sum())
            act = float(tl[tl.period.between(lo, hi)].amount_usd.astype(float).sum())
            assert abs(bud / act - 1) <= 0.10, (ind, lo, bud / act)


def test_expected_unallocated_shows_a_variance(built):
    for ind, (b, tl) in built.items():
        eu = b[(b.row_kind == "expected_unallocated") & (b.period <= OPEN_PERIOD)]
        assert (eu[eu.period >= "2025-01"].budget_usd > 0).all(), ind
        leak = tl[~tl.bu_assigned]                 # the metric view's Unallocated Spend
        q = lambda s: s.str[:4] + "Q" + ((s.str[5:7].astype(int) - 1) // 3 + 1).astype(str)  # noqa: E731
        act = leak.assign(a=leak.amount_usd.astype(float)).groupby(q(leak.period)).a.sum()
        exp = eu.groupby(q(eu.period)).budget_usd.sum()
        assert (act.reindex(exp.index, fill_value=0) > exp).any(), ind


def test_forward_months_extend_the_plan(built):
    b, _ = built["software"]
    by = b.groupby("period").budget_usd.sum()
    assert by[HORIZON] > by[OPEN_PERIOD] > 0


def test_the_forward_budget_does_not_step_down(built):
    for ind, (b, _) in built.items():
        tot = b.assign(v=b.budget_usd.astype(float)).groupby("period").v.sum()
        last, nxt = tot[OPEN_PERIOD], tot[_periods(OPEN_PERIOD, HORIZON)[1]]
        assert nxt >= last * 0.98, (ind, last, nxt)                     # planned growth, never a dip
