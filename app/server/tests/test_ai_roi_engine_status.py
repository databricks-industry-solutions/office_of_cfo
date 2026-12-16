"""AI ROI v2 project status: the phase, then one test per rule in each phase, and the precedence."""
from __future__ import annotations

import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine.status import project_phase, project_status  # noqa: E402
from server.tests.test_ai_roi_engine_measures import B  # noqa: E402    month in close 2026-06, ramp-up 9 months

RUN = {"phase": "run", "phase_source": "derived", "months_live": 17, "ramp_up_months": 9}
OK = dict(phase=RUN, has_project_cost=True, breakeven_state="forecast", ytd_realised=90.0, ytd_plan=100.0,
          run_rate_net=10.0, build_spend=0.0, build_plan=0.0)


@pytest.mark.parametrize("launch, register, ramp, phase, source, live", [
    ("2026-08", None, None, "build", "derived", None),          # go-live after the close
    ("2026-01", None, None, "ramp_up", "derived", 5),           # month 6 of 9
    ("2025-09", None, None, "run", "derived", 9),               # ramp-up over
    ("2025-09", None, 12, "ramp_up", "derived", 9),             # the business case's own ramp-up
    ("2025-01", "Ramp_up", None, "ramp_up", "register", 17),    # the PMO's phase wins
    ("2025-01", "unknown", None, "run", "derived", 17),         # an unknown register value is ignored
])
def test_phase_from_the_register_or_the_dates(launch, register, ramp, phase, source, live):
    out = project_phase(launch_period=launch, register_phase=register, ramp_up_months=ramp, b=B)
    assert (out["phase"], out["phase_source"], out["months_live"]) == (phase, source, live)


@pytest.mark.parametrize("over, status, reason", [
    ({}, "on_track", "Breakeven forecast; YTD benefits 90% of plan"),
    ({"breakeven_state": "actual"}, "on_track", "Breakeven reached"),
    ({"ytd_realised": 70.0}, "watch", "YTD benefits 70% of plan"),
    ({"breakeven_state": "not_within_forecast"}, "watch", "Breakeven not within the forecast"),
    ({"ytd_plan": 0.0}, "watch", "n/a of plan"),
    ({"run_rate_net": -1.0}, "at_risk", "Net AI return negative over the last 3 months"),
    ({"ytd_realised": 40.0}, "at_risk", "YTD benefits 40% of plan (under 50%)"),
    ({"has_project_cost": False}, "insufficient_data", "No project cost recorded"),
    ({"phase": {**RUN, "months_live": 2}}, "insufficient_data", "Live 2 months since go-live (under 3)"),
    ({"has_project_cost": False, "run_rate_net": -5.0}, "insufficient_data", "No project cost"),   # precedence
    ({"run_rate_net": -5.0, "breakeven_state": "actual"}, "at_risk", "Net AI return negative"),
])
def test_run_rules(over, status, reason):
    out = project_status(**{**OK, **over}, b=B)
    assert out["status"] == status and reason in out["reason"]
    assert "stop" not in out["reason"].lower() and "kill" not in out["reason"].lower()


RAMP = {"phase": "ramp_up", "phase_source": "derived", "months_live": 5, "ramp_up_months": 9}


@pytest.mark.parametrize("over, status, reason", [
    # negative returns are expected while ramping up: on plan is on track
    ({"run_rate_net": -20.0, "breakeven_state": "not_within_forecast"}, "on_track",
     "Ramp-up, 5 of 9 months: YTD benefits 90% of plan; net return still negative, as expected"),
    ({"ytd_realised": 60.0, "run_rate_net": -20.0}, "watch", "YTD benefits 60% of plan"),
    ({"ytd_realised": 40.0}, "at_risk", "Ramp-up, 5 of 9 months: YTD benefits 40% of plan (under 50%)"),
    ({"phase": {**RAMP, "months_live": 1}, "ytd_realised": 10.0}, "insufficient_data", "too early to judge"),
    ({"has_project_cost": False}, "insufficient_data", "No project cost recorded"),
])
def test_ramp_up_judges_the_business_case_not_the_return(over, status, reason):
    out = project_status(**{**OK, "phase": RAMP, **over}, b=B)
    assert out["status"] == status and reason in out["reason"], out


BUILD = {"phase": "build", "phase_source": "register", "months_live": None, "ramp_up_months": 9}


@pytest.mark.parametrize("spend, plan, status, reason", [
    (98.0, 100.0, "on_track", "In build: spend to date 98% of plan"),
    (110.0, 100.0, "watch", "110% of plan (over by more than 5%)"),
    (130.0, 100.0, "at_risk", "130% of plan (over by more than 15%)"),
    (10.0, 0.0, "insufficient_data", "no project cost planned yet"),
    (30.0, 100.0, "watch", "well behind plan, check the schedule"),
])
def test_build_judges_spend_against_plan(spend, plan, status, reason):
    out = project_status(**{**OK, "phase": BUILD, "build_spend": spend, "build_plan": plan,
                            "run_rate_net": -50.0, "ytd_plan": 0.0}, b=B)
    assert out["status"] == status and reason in out["reason"], out


def test_on_track_needs_evidence():
    weak = project_status(**OK, b=B, evidence_share=0.10)
    assert weak["status"] == "watch" and "only 10% metered or attested (under 25%)" in weak["reason"]
    assert project_status(**OK, b=B, evidence_share=0.60)["status"] == "on_track"
    build = project_status(**{**OK, "phase": BUILD, "build_spend": 98.0, "build_plan": 100.0}, b=B, evidence_share=0.0)
    assert build["status"] == "on_track"                      # nothing to evidence before go-live


def test_register_phase_against_the_dates():
    ph = project_phase(launch_period="2025-01", register_phase="ramp_up", ramp_up_months=None, b=B)
    assert ph["phase_note"] == "register says ramp-up, dates say run"
    out = project_status(**{**OK, "phase": ph}, b=B)
    assert out["reason"].endswith("(register says ramp-up, dates say run)")
    future = project_phase(launch_period="2026-12", register_phase="run", ramp_up_months=None, b=B)
    assert project_status(**{**OK, "phase": future}, b=B)["reason"].startswith("Not live yet")
    assert project_phase(launch_period="2026-03", register_phase=None, ramp_up_months=0, b=B)["phase"] == "run"


def test_on_track_in_run_needs_the_return_target():
    under = project_status(**OK, b=B, rotu=1.5, rotu_target=2.0)
    assert under["status"] == "watch" and "return on token spend +150%, under its +200% target" in under["reason"]
    assert project_status(**OK, b=B, rotu=2.0, rotu_target=2.0)["status"] == "on_track"       # on target is on track
    assert project_status(**OK, b=B, rotu=1.5, rotu_target=None)["status"] == "on_track"      # no targets seeded
    risk = project_status(**{**OK, "run_rate_net": -1.0}, b=B, rotu=-0.5, rotu_target=2.0)
    assert risk["status"] == "at_risk" and "target" not in risk["reason"]                    # never more than Watch
    ramp = project_status(**{**OK, "phase": RAMP}, b=B, rotu=0.2, rotu_target=2.0)
    assert ramp["status"] == "on_track"                       # ramp-up is judged on its business case


# --- flags: what to know about a dot beyond its position ---
from server.ai_roi_engine.status import project_flags  # noqa: E402


def _flags(**over):
    base = dict(phase=RUN, has_project_cost=True, ytd_realised=100.0, ytd_plan=100.0, run_rate_net=10.0,
                evidence_share=0.8, b=B)
    return project_flags(**{**base, **over})


def test_a_healthy_run_project_has_no_flags():
    assert _flags() == []


def test_a_build_project_has_no_flags():
    assert _flags(phase=BUILD, has_project_cost=False) == []


@pytest.mark.parametrize("phase,label", [
    ({**RUN, "months_live": 2}, "Too early to judge: live 2 months"),
    ({**RUN, "months_live": 1}, "Too early to judge: live 1 month"),
    ({**RUN, "months_live": None}, "Not live yet"),
])
def test_a_project_without_history_is_too_early_and_nothing_else(phase, label):
    out = _flags(phase=phase, has_project_cost=False, evidence_share=0.0)
    assert [(f["kind"], f["label"]) for f in out] == [("too_early", label)]


def test_each_caveat_is_its_own_flag():
    kinds = lambda **o: [f["kind"] for f in _flags(**o)]                      # noqa: E731
    assert kinds(phase=RAMP) == ["ramp_up"]
    assert kinds(has_project_cost=False, run_rate_net=None) == ["no_cost"]
    assert kinds(evidence_share=0.1) == ["modelled"]
    assert kinds(ytd_realised=70.0) == ["behind_plan"]
    assert kinds(run_rate_net=-1.0) == ["net_negative"]


def test_severity_follows_the_record():
    sev = {f["kind"]: f["severity"] for f in _flags(ytd_realised=70.0, evidence_share=0.1, run_rate_net=-1.0)}
    assert sev == {"modelled": "warn", "behind_plan": "warn", "net_negative": "bad"}
    assert _flags(ytd_realised=40.0)[0]["severity"] == "bad"                  # under the at-risk line


def test_a_ramping_project_is_not_flagged_for_a_negative_net_return():
    assert [f["kind"] for f in _flags(phase=RAMP, run_rate_net=-5.0)] == ["ramp_up"]


def test_flag_labels_stay_short_enough_for_one_line_in_the_pop_up():
    every = _flags(phase=RAMP, has_project_cost=False, ytd_realised=10.0, evidence_share=0.0, run_rate_net=None) \
        + _flags(ytd_realised=10.0, run_rate_net=-1.0) + _flags(phase={**RUN, "months_live": 2})
    assert {f["kind"] for f in every} >= {"ramp_up", "no_cost", "modelled", "behind_plan", "net_negative", "too_early"}
    assert all(len(f["label"]) <= 40 for f in every), [f["label"] for f in every if len(f["label"]) > 40]
