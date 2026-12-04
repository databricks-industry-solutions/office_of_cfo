"""AI ROI engine measures: the spec's rules (parity with the metric view: test_ai_roi_v2_measures)."""
from __future__ import annotations

import pathlib
import sys

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine import measures as M  # noqa: E402
from server.ai_roi_engine.basis import Basis  # noqa: E402
from server.ai_roi_engine.params import Params  # noqa: E402

# month in close 2026-06; ramp-up 9 months
B = Basis(Params(materiality_usd=1000, coverage_threshold=0.5, on_track_min_plan_ratio=0.8, at_risk_max_plan_ratio=0.5,
                 at_risk_net_return_months=3, min_months_live=3), as_at="2026-06")
BASE = dict(period="2026-06", scenario="actual", business_unit_id="BU-100", business_line="Products",
            project_code="P1", account_code="67000", source="hosted", bu_assigned=True, benefit_type=None,
            benefit_subtype=None, benefit_counts=None, evidence_level=None, validation_status=None,
            flagged=None, capex_opex=None, budget_row_kind=None, project_has_cost=True, tokens=None)


def token(amount, **kw):
    return {**BASE, "fact_kind": "token", "amount": amount, **kw}


def benefit(amount, evidence="metered", status="validated", flagged=False, counts=True, **kw):
    return {**BASE, "fact_kind": "benefit", "scenario": "realised", "amount": amount, "evidence_level": evidence,
            "validation_status": status, "flagged": flagged, "benefit_counts": counts,
            "benefit_type": "revenue_uplift", **kw}


def cost(amount, kind="opex", **kw):
    return {**BASE, "fact_kind": "project_cost", "amount": amount, "capex_opex": kind, **kw}


def test_rotu_and_its_na_rules():
    assert M.rotu([token(2000), benefit(5000)], B) == {"value": 1.5}
    assert M.rotu([token(2000), benefit(500)], B) == {"value": -0.75}              # negative returns
    assert M.rotu([token(999), benefit(5000)], B) == {"value": None, "na": "below_materiality"}
    assert M.rotu([token(-277), benefit(5000)], B) == {"value": None, "na": "negative_spend"}
    assert M.rotu([benefit(5000)], B) == {"value": None, "na": "no_token_spend"}   # benefits, no spend here
    assert M.rotu([], B) == {"value": None, "na": "no_data"}


def test_only_approved_claims_count():
    """Realised = approved (validated); pending is apart; flagged and rejected never count."""
    rows = [token(1000), benefit(1000, "metered"), benefit(2000, "modelled"), benefit(400, "attested", "pending"),
            benefit(900, flagged=True), benefit(300, status="rejected", counts=False),
            benefit(50, counts=False, benefit_type="losses_avoided")]
    assert M.realised(rows) == 3000 and M.realised_floor(rows) == 1000
    assert M.realised_pending(rows) == 400
    assert M.flagged_benefits(rows) == 900
    assert M.rotu(rows, B) == {"value": 2.0} and M.rotu_floor(rows, B) == {"value": 0.0}


def test_net_ai_return_needs_project_cost():
    rows = [token(1000), cost(500), cost(300, "capex"), benefit(4000)]
    assert M.net_ai_return(rows, B) == {"value": 2500.0} and M.ai_capex(rows) == 300
    assert M.net_ai_return([token(1000, project_has_cost=False), benefit(4000)], B)["na"] == "no_project_cost"
    mixed = [token(600, project_has_cost=False), token(400), benefit(4000)]
    assert M.net_ai_return(mixed, B)["na"] == "low_project_cost_coverage"
    # an empty project cost register still serves Return on Tokens Used
    assert M.rotu([token(1000, project_has_cost=False), benefit(4000)], B) == {"value": 3.0}
