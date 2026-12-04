"""AI ROI engine portfolio: status as at the close, the run rate, the last three months, diverging year to date
and forecast, the forward view and the buckets."""
from __future__ import annotations

import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine import portfolio as P  # noqa: E402
from server.ai_roi_engine.basis import Basis  # noqa: E402
from server.tests.test_ai_roi_engine_measures import BASE, B, benefit, cost, token  # noqa: E402


def _item(actual, forecast, phase="run"):
    return {"phase": phase, "ytd_return": {"rotu": {"value": actual}, "rotu_target": {"value": 1.0}},
            "forward": {"rotu": {"value": forecast}, "rotu_target": {"value": 1.0}}}


def test_a_run_project_whose_actuals_and_forecast_disagree_about_its_target_says_so():
    out = P.diverges(_item(2.0, 0.5))                 # 150% of target so far, 75% forecast
    assert [(f["kind"], f["severity"], f["label"]) for f in out] == [("diverges", "warn",
                                                                      "Year to date 150% of target, forecast 75%")]
    assert P.diverges(_item(0.2, 2.0))[0]["label"] == "Year to date 60% of target, forecast 150%"


def test_agreeing_or_ramping_projects_are_not_flagged_as_diverging():
    assert P.diverges(_item(2.0, 1.5)) == [] and P.diverges(_item(0.2, 0.4)) == []
    assert P.diverges(_item(2.0, 0.5, phase="ramp_up")) == []
    assert P.diverges({**_item(2.0, 0.5), "forward": None}) == []
    assert P.diverges({**_item(2.0, 0.5), "ytd_return": {"rotu": {"value": None}, "rotu_target": {"value": 1.0}}}) == []


def test_attainment_is_the_return_as_a_share_of_what_its_target_asks():
    assert P.attainment({"value": 2.0}, {"value": 2.0}) == 1.0              # on target
    assert P.attainment({"value": 0.5}, {"value": 2.0}) == 0.5              # $1.5 back of the $3 asked
    assert P.attainment({"value": 1.0}, None) == 2.0                        # no target: break-even is the bar
    assert P.attainment({"value": None, "na": "below_materiality"}, {"value": 1.0}) is None
    assert P.attainment({"value": 1.0}, {"value": -1.0}) is None            # a target that asks nothing back


def test_the_run_rate_is_read_over_the_closed_months_not_the_month_in_close():
    """Net AI return over the last 3 closed months: a cost spike in the month in close (2026-06) is not in it."""
    rows = [x for m in ("2026-03", "2026-04", "2026-05") for x in (benefit(100, period=m), cost(50, period=m))]
    rows += [cost(1000, period="2026-06"), benefit(10, period="2026-06"), cost(900, period="2026-02")]
    assert P.run_rate_net(rows, B, True) == 150.0                     # 3 x (100 - 50); not June, not February
    assert P.run_rate_net(rows, B, False) is None


def test_the_closed_year_to_date_leaves_out_the_month_in_close_unless_it_is_all_there_is():
    assert P.closed_ytd(["2026-01", "2026-02", "2026-03"], "2026-03") == ["2026-01", "2026-02"]
    assert P.closed_ytd(["2026-01"], "2026-01") == ["2026-01"]                  # January: the month in close


def test_build_cost_is_actual_and_plan_to_the_close():
    plan = {**BASE, "fact_kind": "project_cost", "scenario": "plan", "capex_opex": "capex"}
    rows = [cost(100, period="2026-05"), cost(50, period="2026-07"), {**plan, "period": "2026-06", "amount": 120},
            {**plan, "period": "2026-08", "amount": 999}]
    assert P.build_cost(rows, B) == (100, 120)


def test_the_last_three_months_are_the_closed_ones_before_the_close():
    rows = [token(1000, period=m) for m in ("2026-02", "2026-03", "2026-04", "2026-05", "2026-06")]
    rows += [benefit(3000, period="2026-05"), benefit(99_000, period="2026-06")]
    assert P.recent(rows, B)["rotu"] == {"value": 0.0}                      # $3,000 on $3,000, June left out


def test_the_forward_view_runs_to_the_plans_horizon_at_most_twelve_months():
    near = [{**BASE, "fact_kind": "budget", "scenario": "budget", "period": "2026-09", "amount": 1}]
    assert P.ahead(near, B) == ["2026-07", "2026-08", "2026-09"]
    far = [{**BASE, "fact_kind": "budget", "scenario": "budget", "period": "2028-12", "amount": 1}]
    assert len(P.ahead(far, B)) == B.params.forward_months and P.ahead(far, B)[-1] == "2027-06"


def test_the_forward_view_is_the_forecast_and_its_return():
    rows = [token(100, period=m) for m in ("2026-03", "2026-04", "2026-05")]
    plan = [{**benefit(400, period=m), "scenario": "plan", "validation_status": None} for m in ("2026-07", "2026-08")]
    out = P.forward(rows + plan, Basis(B.params, "2026-06"), ["2026-07", "2026-08"])
    assert out["token_spend"] == 200 and out["benefits"] == 800 and out["rotu"] == {"value": None,
                                                                                       "na": "below_materiality"}
    assert out["target_benefits"] is None                                    # no targets seeded


def test_status_as_at_the_close_carries_the_evidence_share():
    p = {"launch_period": "2025-01", "phase": None, "ramp_up_months": None, "has_project_cost": True}
    months = ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05"]
    plan = [{**benefit(1000, period=m), "scenario": "plan", "validation_status": None} for m in months]
    rows = [x for m in months for x in (token(200, period=m), cost(100, period=m),
                                        benefit(600, "metered", period=m), benefit(400, "modelled", period=m))]
    out = P.project_status(p, rows + plan, "actual", B, months)
    assert out["status"] == "on_track" and out["phase"] == "run" and out["flags"] == []
    assert out["reason"].endswith("; 60% metered or attested")
    assert out["ytd_benefits"] == 5000 and out["ytd_vs_plan"] == {"value": 1.0, "tone": "good"}
    assert out["ytd_return"]["rotu"] == {"value": 4.0}


def test_buckets_split_no_project_spend_by_whether_a_unit_is_known():
    none = [token(300, project_code=None), token(200, project_code=None, bu_assigned=False)]
    out = {x["key"]: x["token_spend"] for x in P.buckets(none)}
    assert out == {"NO_PROJECT": 300, "UNALLOCATED": 200}
    assert P.buckets([]) == []


@pytest.mark.parametrize("spend, programme, low", [(5, 1000, True), (10, 1000, False), (5, 0, False)])
def test_a_project_under_one_percent_of_the_programme_is_low_base(spend, programme, low):
    rows = [token(spend * 1000), benefit(spend * 3000)]
    got = P.project_figures(rows, B, lambda: programme * 1000)["rotu"]
    assert got.get("low_base", False) is low and got["value"] == 2.0


# --- the portfolio card: placement, quadrant and the spend split -------------------------------------------------
def _placed(code, att, spend, phase="run", flags=()):
    """A project whose forecast reaches ``att`` of a +100% target on ``spend``."""
    return {"project_code": code, "phase": phase, "flags": [{"kind": k} for k in flags],
            "rotu": {"value": 0.0}, "rotu_target": {"value": 1.0}, "ai_spend": spend,
            "forward": {"rotu": {"value": att * 2 - 1}, "rotu_target": {"value": 1.0}, "ai_spend": spend}}


def test_quadrants_and_the_median_split_as_the_card_draws_them():
    assert P.attainment({"value": 2}, {"value": 2}) == 1 and P.attainment({"value": 0.5}, {"value": 2}) == 0.5
    assert P.attainment({"value": 0.5}, None) == 1.5                         # no targets: token break-even
    assert [P.quadrant(1.2, 90_000, 50_000), P.quadrant(1.0, 10_000, 50_000), P.quadrant(0.6, 90_000, 50_000),
            P.quadrant(0.6, 10_000, 50_000)] == ["scale", "grow", "review", "watch"]   # on target is above
    assert P.median([1, 2, 3, 100]) == 2.5 and P.median([5, 1, 3]) == 3


def test_positions_place_live_projects_with_a_forecast_and_split_them_at_the_median_spend():
    items = [_placed("A", 1.2, 90_000), _placed("B", 0.6, 10_000), _placed("C", 0.6, 60_000, phase="ramp_up"),
             _placed("D", 1.0, 5_000, phase="build"), _placed("E", 1.0, 5_000, flags=("too_early",)),
             _placed("F", 1.0, 0)]
    pos, split = P.positions(items)
    assert split == {"rule": "median", "value": 60_000}                      # A, B and C are placed
    assert [(p["placement"], p["quadrant"]) for p in pos] == [
        ("placed", "scale"), ("placed", "watch"), ("placed", "watch"), ("build", None), ("too_early", None),
        ("no_forecast", None)]
    assert pos[0]["attainment"] == 1.2


def test_with_fewer_than_two_placed_there_is_no_card_and_so_no_quadrant():
    pos, split = P.positions([_placed("A", 1.2, 90_000), _placed("D", 1.0, 5_000, phase="build")])
    assert split["value"] is None and pos[0] == {"attainment": 1.2, "placement": "placed", "quadrant": None}


def test_attainments_for_the_pop_up_bars():
    item = {**_placed("A", 1.5, 1), "recent": {"rotu": {"value": 0.5}, "rotu_target": {"value": 1.0}}}
    assert P.attainments(item) == {"actual": {"value": 0.5, "tone": "bad"}, "recent": {"value": 0.75, "tone": "bad"},
                                   "forward": {"value": 1.5, "tone": "good"}}
