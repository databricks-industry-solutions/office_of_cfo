"""AI ROI engine headline: the "not yet reviewed" n/a, "with pending", the comparisons, the full year and the
context shares."""
from __future__ import annotations

import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine import headline as H  # noqa: E402
from server.tests.test_ai_roi_engine_measures import BASE, B, benefit, cost, token  # noqa: E402

MONTHS = {"actual": ["2026-04", "2026-05"], "forecast": [], "compare": ["2025-04", "2025-05"]}
NO_PROGRAMME = lambda: 0.0                                       # noqa: E731


def _summary(rows, months=MONTHS, budget=False, ok=True):
    return H.summary(rows, months, B, compare_budget=budget, compare_ok=ok, programme_spend=NO_PROGRAMME)


def test_nothing_approved_but_claims_waiting_is_not_yet_reviewed():
    rows = [token(2000, period="2026-05"), cost(500, period="2026-05"), benefit(9000, status="pending", period="2026-05")]
    out = _summary(rows)
    assert out["rotu"]["na"] == "pending_validation" and out["net_ai_return"]["na"] == "pending_validation"
    assert out["net_ai_return"]["floor"] == {"value": -2500.0}           # the floor is not overridden (nothing approved counts in it either)
    assert out["rotu"]["with_pending"] == {"value": 3.5}              # upside if approved as submitted


def test_with_pending_only_when_claims_wait():
    rows = [token(2000, period="2026-05"), benefit(6000, period="2026-05")]
    out = _summary(rows)
    assert out["rotu"]["value"] == 2.0 and out["rotu"]["with_pending"] is None


def test_the_comparison_against_budget_and_when_it_is_missing():
    rows = [token(2000, period="2026-05"), benefit(6000, period="2026-05"),
            {**BASE, "fact_kind": "budget", "scenario": "budget", "period": "2026-05", "amount": 1000},
            {**benefit(4000, period="2026-05"), "scenario": "plan", "validation_status": None}]
    budget = _summary(rows, {**MONTHS, "compare": ["2026-04", "2026-05"]}, budget=True)
    assert budget["rotu"]["compare"] == {"value": 3.0} and budget["token_spend"]["compare"] == 1000
    missing = _summary(rows, ok=False)
    assert missing["rotu"]["compare"]["na"] == "no_data" and missing["token_spend"]["compare"] is None


def test_the_floor_is_measured_to_date_in_a_full_year_window():
    rows = [token(1000, period=m) for m in ("2026-03", "2026-04", "2026-05")] + [benefit(4000, period="2026-05")]
    out = _summary(rows, {"actual": ["2026-05"], "forecast": ["2026-07"], "compare": []})
    assert out["rotu"]["floor_to_date"] is True and out["rotu"]["floor"] == {"value": 3.0}


def test_the_full_year_is_actuals_plus_the_forecast():
    rows = [token(100, period=m) for m in ("2026-03", "2026-04", "2026-05")]
    out = H.full_year(rows, B, ["2026-03", "2026-04", "2026-05"], ["2026-07", "2026-08"])
    assert out["token_spend"] == 500 and out["project_spend"] == {"capex": 0, "capex_plan": 0, "opex": 0, "opex_plan": 0}


@pytest.mark.parametrize("selected, revenue, want", [(True, 1e6, {"value": None, "na": "not_applicable"}),
                                                     (False, 0.0, {"value": None, "na": "no_revenue"}),
                                                     (False, 100_000.0, {"value": 0.02})])
def test_token_spend_as_a_share_of_revenue(selected, revenue, want):
    act = [token(2000), {**token(9999), "forecast": True}]               # forecast spend never counts
    assert H.pct_of_revenue(act, revenue, project_selected=selected) == want


def test_a_month_point_splits_spend_three_ways():
    rows = [token(100), cost(40), cost(10, "capex"), benefit(300), benefit(20, status="pending")]
    assert H.month_point(rows) == {"token_spend": 100, "other_opex": 40, "capex": 10, "benefits": 300, "pending": 20}


def test_data_quality_says_what_return_on_token_spend_leaves_out():
    act = [token(600), token(400, project_code=None, bu_assigned=False), cost(1000), benefit(800, "modelled"),
           benefit(200), benefit(250, status="pending")]
    out = H.data_quality(act, flagged_claims=2)
    assert out["token_share_of_ai_spend"] == {"value": 0.5} and out["unallocated_share"] == {"value": 0.4}
    assert out["modelled_share"] == {"value": 0.8} and out["pending_share"] == {"value": 0.25}
    assert out["flagged_claims"] == 2
