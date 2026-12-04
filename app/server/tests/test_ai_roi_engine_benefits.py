"""AI ROI engine benefits: against plan by group, approved-only uplift and context, and the month in close."""
from __future__ import annotations

import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine import benefits as BN  # noqa: E402
from server.tests.test_ai_roi_engine_measures import B, benefit  # noqa: E402


def _plan(amount, **kw):
    return {**benefit(amount, **kw), "scenario": "plan", "validation_status": None}


def _claim(amount, status="validated", flagged=False, **kw):
    return {"benefit_type": "revenue_uplift", "benefit_subtype": None, "validation_status": status, "flagged": flagged,
            "benefit_amount": amount, "revenue_amount": amount * 4, "hours": None, **kw}


def test_by_group_is_approved_against_plan():
    act = [benefit(300), benefit(100, status="pending"), _plan(500), benefit(50, benefit_type="productivity",
                                                                         benefit_subtype="hiring_savings")]
    rows = {r["key"]: r for r in BN.by(act, BN.benefit_kind, B)}
    assert rows["revenue_uplift"] == {"key": "revenue_uplift", "realised": 300, "planned": 500, "tone": "warn"}
    assert rows["productivity:hiring_savings"]["realised"] == 50


def test_uplift_and_context_count_approved_claims_only():
    claims = [_claim(100), _claim(900, status="pending"), _claim(500, flagged=True),
              _claim(40, benefit_type="losses_avoided"), _claim(0, benefit_type="productivity",
                                                                benefit_subtype="time_saved", hours=12),
              _claim(70, status="rejected")]
    out = BN.figures([], claims, B)
    assert out["revenue_uplift"] == {"revenue": 400, "margin": 100}
    assert out["context"] == {"losses_avoided": 40, "hours_saved": 12} and out["validation"]["rejected"] == 70


def test_the_month_in_close_follows_a_window_that_ends_at_the_last_closed_month():
    rows = [benefit(100, period="2026-05"), benefit(30, status="pending", period="2026-06")]
    act = [rows[0]]
    out = BN.by_month(rows, act, B, ["2026-04", "2026-05"])
    assert [m["period"] for m in out] == ["2026-04", "2026-05", "2026-06"] and out[-1]["pending"] == 30
    assert out[-1]["tone"] is None and out[0]["tone"] == "neutral"       # the month in close is not judged; no plan
    assert [m["period"] for m in BN.by_month(rows, act, B, ["2026-03", "2026-04"])] == ["2026-03", "2026-04"]
