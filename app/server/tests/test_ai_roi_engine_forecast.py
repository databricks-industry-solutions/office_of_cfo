"""AI ROI engine forecasts: exit rate + trend, project cost plan, realisation rate (additivity across scopes:
test_ai_roi_v2_forecast)."""
from __future__ import annotations

import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine import forecast as F  # noqa: E402
from server.ai_roi_engine import measures as M  # noqa: E402
from server.ai_roi_engine.basis import Basis  # noqa: E402
from server.ai_roi_engine.params import Params  # noqa: E402
from server.tests.test_ai_roi_engine_measures import BASE, benefit, token  # noqa: E402

AFTER, NEXT = "2026-06", ["2026-07", "2026-08", "2026-09"]
B = Basis(Params(), as_at=AFTER)               # not-live projects judged from the rows


def test_exit_rate_plus_trend_floored_at_zero_and_pt_flat():
    # the base is the three closed months (Mar-May): the month in close (Jun) is left out of it
    rows = [token(100, period="2026-03"), token(130, period="2026-04"), token(160, period="2026-05"),
            token(300, period="2026-03", project_code="P2"), token(150, period="2026-04", project_code="P2"),
            token(0, period="2026-05", project_code="P2"),
            token(50, period="2026-04", source="pt"), token(80, period="2026-05", source="pt")]
    out = F.token_spend(rows, B, NEXT)
    # P1: mean 130, slope 30 -> 220, 250, 280; P2: mean 150, slope -150 -> floored at 0; PT: 80 flat
    assert out == {"2026-07": 300.0, "2026-08": 330.0, "2026-09": 360.0}


def test_the_month_in_close_does_not_set_the_trend():
    """Late-ingested billing rows land in the month in close: a catch-up spike there must not tilt the forecast."""
    closed = [token(100, period="2026-03"), token(100, period="2026-04"), token(100, period="2026-05")]
    spike = token(900, period="2026-06")
    assert F.token_spend(closed + [spike], B, NEXT) == F.token_spend(closed, B, NEXT) \
        == {"2026-07": 100.0, "2026-08": 100.0, "2026-09": 100.0}


def test_project_cost_forecast_is_the_remaining_plan():
    rows = [{**BASE, "fact_kind": "project_cost", "scenario": "plan", "capex_opex": k, "period": m, "amount": a}
            for k, m, a in (("opex", "2026-07", 10), ("capex", "2026-07", 5), ("opex", "2026-06", 99))]
    rows.append({**BASE, "fact_kind": "project_cost", "scenario": "actual", "capex_opex": "opex",
                 "period": "2026-07", "amount": 1})
    assert F.project_cost(rows, NEXT) == {"capex": {"2026-07": 5.0, "2026-08": 0.0, "2026-09": 0.0},
                                          "opex": {"2026-07": 10.0, "2026-08": 0.0, "2026-09": 0.0}}


def _plan(amount, period, **kw):
    return {**benefit(amount, **kw), "scenario": "plan", "evidence_level": "plan", "validation_status": None,
            "period": period}


@pytest.mark.parametrize("realised, rate", [(50, 0.5), (300, 1.5), (-10, 0.0)])
def test_realisation_rate_is_capped(realised, rate):
    ytd = ["2026-05", "2026-06"]
    rows = [_plan(100, "2026-06"), benefit(realised, period="2026-06"), _plan(40, "2026-07")]
    assert F.realisation_rates(rows, ytd, B) == {("P1", "BU-100"): rate}
    assert F.benefits(rows, ytd, NEXT, B)["2026-07"] == pytest.approx(40 * rate)


def test_no_ytd_plan_falls_back_to_the_remaining_plan_and_flagged_never_counts():
    rows = [_plan(40, "2026-07"), benefit(999, period="2026-06", flagged=True)]
    assert F.benefits(rows, ["2026-06"], NEXT, B)["2026-07"] == 40


def test_prior_period_corrections_stay_out_of_the_trend():
    base = [token(100, period="2026-03"), token(130, period="2026-04"), token(160, period="2026-05")]
    corr = token(-3735, period="2026-05", prior_period_correction=True)
    assert F.token_spend(base + [corr], B, NEXT) == F.token_spend(base, B, NEXT)


def test_forecast_benefits_never_reach_the_floor_or_the_pending_split():
    rows = F.benefit_rows([_plan(100, "2026-07")], ["2026-06"], NEXT, B)
    assert M.realised(rows) == 100 and M.realised_floor(rows) == 0
    assert M.realised_pending(rows) == 0


def test_realisation_uses_the_trailing_twelve_closed_months():
    # the twelve closed months before the month in close (its claims are still being approved)
    assert F.rate_months(AFTER, B.params.rate_months) == [f"2025-{m:02d}" for m in range(6, 13)] + [f"2026-{m:02d}" for m in range(1, 6)]


def test_the_trend_runs_three_months_then_spend_holds():
    rows = [token(100, period="2026-03"), token(130, period="2026-04"), token(160, period="2026-05")]
    out = F.token_spend(rows, B, ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11"])
    # mean 130, slope 30: 220, 250, 280 for the three months of trend, then 280 held
    assert list(out.values()) == [220.0, 250.0, 280.0, 280.0, 280.0]
