"""AI ROI engine claim checks: the GL, business case, evidence and duplicate checks, and uplift margins."""
from __future__ import annotations

import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine import checks as CK  # noqa: E402
from server.ai_roi_engine.params import Params  # noqa: E402

BASE = {"benefit_id": "a", "scenario": "realised", "validation_status": "pending", "project_code": "P",
        "business_unit_id": "BU-100", "period": "2026-06", "benefit_type": "revenue_uplift",
        "benefit_subtype": None, "affected_account": None, "evidence_level": "metered", "measured_headroom": None}


def _state(check_id, claim=BASE, amount=10.0, evidence="metered", plans=None, rows=()):
    return next(c for c in CK.checks(claim, amount, evidence, plans or {}, list(rows), Params()) if c["id"] == check_id)


def test_a_duplicate_is_the_same_claim_twice_not_a_split_by_evidence():
    split = {**BASE, "benefit_id": "b", "evidence_level": "modelled"}
    twin = {**BASE, "benefit_id": "c"}
    assert _state("duplicate", rows=[BASE, split])["state"] == "pass"
    assert _state("duplicate", rows=[BASE, split, twin])["state"] == "fail"
    assert _state("duplicate", rows=[BASE, {**twin, "validation_status": "rejected"}])["state"] == "pass"


@pytest.mark.parametrize("room, amount, state", [(None, 10.0, "na"), (100.0, 100.9, "pass"), (100.0, 101.5, "fail")])
def test_the_gl_check_allows_a_dollar_of_rounding(room, amount, state):
    claim = {**BASE, "measured_headroom": room, "affected_account": "67000"}
    out = _state("gl", claim=claim, amount=amount)
    assert out["state"] == state
    if state == "fail":
        assert "Above the measured change in account 67000" in out["detail"]


@pytest.mark.parametrize("plan, amount, state, detail", [
    (0.0, 10.0, "warn", "No business-case plan"),
    (100.0, 150.0, "pass", "150% of the business case ($100)"),
    (100.0, 151.0, "warn", "151% of the business case"),
    (100.0, 400.0, "warn", "4x the business case"),
])
def test_the_business_case_check_questions_a_claim_over_150_percent(plan, amount, state, detail):
    out = _state("plan", amount=amount, plans={CK.key(BASE): plan})
    assert out["state"] == state and detail in out["detail"]


def test_a_model_estimate_is_a_warning_and_the_worst_check_wins():
    assert _state("evidence", evidence="modelled")["state"] == "warn"
    assert CK.worst([{"state": "pass"}, {"state": "warn"}, {"state": "na"}]) == "warn"
    assert CK.worst([]) == "na"


def test_plans_add_up_per_cell():
    rows = [{**BASE, "scenario": "plan", "benefit_amount": 60}, {**BASE, "scenario": "plan", "benefit_amount": "40"},
            {**BASE, "benefit_amount": 999}]
    assert CK.plans(rows) == {CK.key(BASE): 100.0}


def test_uplift_counts_at_the_units_latest_margin():
    rows = [{**BASE, "margin_rate": 0.4, "period": "2026-04"}, {**BASE, "margin_rate": 0.3, "period": "2026-05"},
            {**BASE, "business_unit_id": "BU-200", "margin_rate": None}]
    assert CK.margins(rows) == {"BU-100": 0.3}


def test_totals_count_open_as_pending_or_in_review_and_flagged_across_states():
    claims = [{"workflow": "pending", "amount": 10.004, "flagged": False}, {"workflow": "in_review", "amount": 5, "flagged": True},
              {"workflow": "approved", "amount": 7, "flagged": False}]
    out = CK.totals(claims)
    assert out["open"] == {"count": 2, "amount": 15.0} and out["flagged"] == {"count": 1, "amount": 5}
    assert out["approved"]["count"] == 1 and out["declined"] == {"count": 0, "amount": 0.0}


def test_uplift_is_counted_at_margin():
    assert CK.at_margin(10_000, 0.35) == pytest.approx(3_500)
