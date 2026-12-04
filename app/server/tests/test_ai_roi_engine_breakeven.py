"""AI ROI engine breakeven: last upward crossing, forecast crossings, n/a (scope: test_ai_roi_v2_breakeven)."""
from __future__ import annotations

import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine import breakeven as BE  # noqa: E402
from server.tests.test_ai_roi_engine_measures import BASE, B, benefit, cost, token  # noqa: E402


@pytest.mark.parametrize("b, s, want", [
    ([0, 5, 20, 30], [10, 15, 18, 20], 2),          # crosses once
    ([0, 20, 21, 40], [10, 15, 25, 30], 3),         # crosses, falls back, crosses again: the last one counts
    ([5, 10, 15], [1, 2, 3], 0),                    # ahead from the start
    ([0, 5, 9], [10, 15, 18], None),                # never
    ([], [], None),
])
def test_breakeven_month_is_the_last_upward_crossing(b, s, want):
    assert BE.breakeven_month(b, s) == want


def _plan(amount, period):
    return {**benefit(amount, period=period), "scenario": "plan", "evidence_level": "plan",
            "validation_status": None}


def _cost_plan(amount, period, kind="opex"):
    return {**cost(amount, kind, period=period), "scenario": "plan"}


def test_a_crossing_in_the_forecast():
    rows = [cost(1000, "capex", period="2026-03", scenario="actual"), token(100, period="2026-03"),
            token(100, period="2026-04"), token(100, period="2026-05"), token(100, period="2026-06"),
            benefit(200, period="2026-05"), benefit(300, period="2026-06")]
    rows += [_plan(300, m) for m in ("2026-05", "2026-06")]
    rows += [_plan(600, m) for m in ("2026-07", "2026-08", "2026-09")]
    rows += [_cost_plan(0, "2026-09")]
    out = BE.build(rows, B)
    # rate 200 / 300 over the closed months before the month in close -> forecast benefits 400 a month;
    # spend 100 a month: cumulative benefits 1,700 pass spend 1,600 in September
    assert out["state"] == "forecast" and out["month"] == "2026-09"
    assert [p["actual"] for p in out["series"]] == [True, True, True, True, False, False, False]
    assert out["series"][0]["cum_capex"] == 1000 and out["series"][-1]["period"] == "2026-09"


def test_already_reached_and_not_within_forecast():
    rows = [token(100, period="2026-06"), cost(50, period="2026-06", scenario="actual"),
            benefit(1000, period="2026-06")]
    assert BE.build(rows, B)["state"] == "actual"
    rows = [token(100, period="2026-06"), cost(5000, "capex", period="2026-06", scenario="actual"),
            benefit(10, period="2026-06"), _plan(10, "2026-07")]
    assert BE.build(rows, B)["state"] == "not_within_forecast"


def test_na_without_project_cost():
    rows = [token(2000, period="2026-06", project_has_cost=False), benefit(9000, period="2026-06")]
    out = BE.build(rows, B)
    assert out["state"] == "na" and out["na"] == "no_project_cost" and out["series"]
    assert BE.build([{**BASE, "fact_kind": "budget", "scenario": "budget", "period": "2026-07", "amount": 5}],
                    B)["state"] == "no_data"
