"""AI ROI engine spend: buckets, spend vs plan, coverage, contribution and the target mix."""
from __future__ import annotations

import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine import spend as SP  # noqa: E402
from server.tests.test_ai_roi_engine_measures import BASE, B, benefit, cost, token  # noqa: E402


def _budget(amount, **kw):
    return {**BASE, "fact_kind": "budget", "scenario": "budget", "amount": amount, **kw}


def _plan(amount, kind="opex", **kw):
    return {**BASE, "fact_kind": "project_cost", "scenario": "plan", "capex_opex": kind, "amount": amount, **kw}


def test_unallocated_is_spend_with_no_unit_or_its_budgeted_leakage():
    assert SP.is_unallocated(token(1, bu_assigned=False)) and SP.is_unallocated(_budget(1, budget_row_kind="expected_unallocated"))
    assert not SP.is_unallocated(token(1)) and not SP.is_unallocated(token(1, project_code=None))


def test_spend_vs_plan_adds_the_three_parts():
    act = [token(100), cost(30), cost(20, "capex")]
    plan = [_budget(90), _plan(25), _plan(10, "capex"), {**_plan(99), "forecast": True}]
    assert SP.spend_vs_plan(act, plan) == {"token_spend": 100, "token_budget": 90, "other_opex": 30, "opex_plan": 25,
                                           "capex": 20, "capex_plan": 10, "total": 150, "plan": 125}


def test_by_project_holds_unallocated_spend_in_one_bucket_whatever_its_tag():
    act = [token(100), token(50, bu_assigned=False), token(70, project_code="P2", bu_assigned=False),
           token(40, project_code=None)]
    plan = [_budget(80), _budget(100, budget_row_kind="expected_unallocated", project_code=None)]
    rows = {r["project_code"]: r for r in SP.spend_by_project(act, plan, B)}
    assert set(rows) == {"P1", "UNALLOCATED", "NO_PROJECT"}
    assert rows["UNALLOCATED"]["total"] == 120 and rows["UNALLOCATED"]["plan"] == 100 and rows["UNALLOCATED"]["bucket"]
    assert [r["project_code"] for r in SP.spend_by_project(act, plan, B)][0] == "NO_PROJECT"   # biggest overspend first


def test_no_project_spend_by_unit_and_its_share():
    act = [token(300), token(100, project_code=None), token(50, bu_assigned=False, project_code=None)]
    assert SP.no_project_by_bu(act, B) == [{"business_unit_id": "BU-100", "token_spend": 100,
                                            "share_of_bu": {"value": 0.25}, "tone": "warn"}]   # 75% coded


def test_unallocated_against_what_the_budget_allows_only_for_the_whole_programme():
    act = [token(150, bu_assigned=False)]
    plan = [_budget(100, budget_row_kind="expected_unallocated")]
    assert SP.unallocated(act, plan, True) == {"value": 150, "expected": 100, "excess": 50}
    assert SP.unallocated(act, plan, False) == {"value": 150, "expected": None, "excess": None}


def test_coverage_shares():
    rows = [token(600), token(400, project_code=None), cost(100), cost(100, project_code=None)]
    assert SP.code_coverage_tokens(rows) == {"value": 0.6} and SP.code_coverage_other(rows) == {"value": 0.5}
    assert SP.cost_coverage([]) == {"value": None, "na": "no_data"}


def test_contribution_rows_add_up_and_buckets_come_last():
    act = [token(1000), benefit(5000), token(400, business_unit_id="BU-200", project_code="P2"),
           benefit(600, business_unit_id="BU-200", project_code="P2"), token(300, bu_assigned=False, project_code=None),
           {**BASE, "fact_kind": "budget", "scenario": "budget", "business_unit_id": "BU-300", "amount": 50}]
    out = SP.contribution(act, "entity", B, lambda: 0.0)
    assert [r["business_unit_id"] for r in out["rows"]] == ["BU-100", "BU-200", "UNALLOCATED"]   # BU-300: budget only
    assert out["rows"][-1]["bucket"] and sum(r["net_token_return"] for r in out["rows"]) == out["total"]["net_token_return"]
    matrix = SP.contribution(act, "matrix", B, lambda: 0.0)
    assert {(r["business_unit_id"], r["project_code"]) for r in matrix["rows"]} == {
        ("BU-100", "P1"), ("BU-200", "P2"), ("UNALLOCATED", "NO_PROJECT")}


def test_a_target_as_set_is_a_return():
    assert SP.target_return(3.0) == 2.0 and SP.target_return(1.25) == 0.25


def test_the_target_mix_follows_what_sets_each_dollars_target():
    act = [token(500, target_ratio=3.0), token(300, project_code="OWN", target_ratio=2.0),
           token(100, project_code=None, target_ratio=3.0), token(100, bu_assigned=False, target_ratio=1.0)]
    mix = {m["kind"]: (m["token_spend"], m["share"]["value"]) for m in SP.target_mix(act, {"OWN"}, B)}
    assert mix == {"unit": (500, 0.5), "project": (300, 0.3), "untagged": (100, 0.1), "unallocated": (100, 0.1)}
