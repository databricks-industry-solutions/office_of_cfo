"""AI ROI v2 forecasts on the local warehouse: token forecasts add up across scopes."""
from __future__ import annotations

import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine import forecast as F  # noqa: E402
from server.ai_roi_engine.basis import Basis  # noqa: E402
from server.ai_roi_engine.params import Params  # noqa: E402

AFTER = "2026-06"


@pytest.mark.parametrize("industry", ["software", "energy"])
def test_token_forecast_adds_up_across_scopes(monkeypatch, industry):
    pytest.importorskip("pandas")
    pytest.importorskip("duckdb")
    from server.ai_roi import reads, selection
    from server.tests.ai_roi_local import install
    install(monkeypatch, industry)
    months = [f"2026-{m:02d}" for m in range(7, 13)]

    def fc(**kw):
        sel = selection.parse(open_period=AFTER, **kw)
        return F.token_spend(reads.facts(selection.where(sel)), Basis(Params(), as_at=AFTER), months)
    total = fc()
    by_bu = [fc(scope_type="business_unit", scope_id=o["business_unit_id"]) for o in reads.org_units()]
    by_project = [fc(project=p["project_code"]) for p in reads.projects()] + [fc(project="none")]
    for parts in (by_bu, by_project):
        for m in months:
            assert sum(p[m] for p in parts) == pytest.approx(total[m], abs=0.01)
    assert all(v > 0 for v in total.values())
