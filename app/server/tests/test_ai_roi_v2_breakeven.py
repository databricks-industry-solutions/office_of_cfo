"""AI ROI v2 breakeven on the local warehouse: a project across entities, and the programme."""
from __future__ import annotations

import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine import breakeven as BE  # noqa: E402


@pytest.mark.parametrize("industry", ["software", "capmarkets"])
def test_scope_project_across_entities_and_the_programme(monkeypatch, industry):
    pytest.importorskip("pandas")
    pytest.importorskip("duckdb")
    from server.ai_roi import reads, selection, settings
    from server.ai_roi_engine import measures
    from server.tests.ai_roi_local import install
    install(monkeypatch, industry)
    s = settings.load()
    def run(**kw):
        sel = selection.parse(open_period=s.open_period, **kw)
        rows = reads.facts(selection.where(sel))
        return BE.build(rows, s.basis()), rows
    prog, prog_rows = run()
    actual = [p for p in prog["series"] if p["actual"]]
    want = measures.ai_capex(prog_rows) + measures.ai_opex([r for r in prog_rows if r["period"] <= s.open_period])
    assert actual[-1]["cum_capex"] + actual[-1]["cum_opex"] == pytest.approx(want, abs=1)   # buckets included
    assert prog["state"] in ("actual", "forecast", "not_within_forecast")
    code = reads.projects()[0]["project_code"]
    whole, _ = run(project=code)
    parts = [run(scope_type="business_unit", scope_id=o["business_unit_id"], project=code)[0]
             for o in reads.org_units()]
    last = {p["period"]: p for p in whole["series"]}
    tot = sum(p["series"][-1]["cum_benefits"] for p in parts if p["series"])
    assert tot == pytest.approx(whole["series"][-1]["cum_benefits"], rel=1e-6, abs=1)
    assert set(last) and whole["series"][0]["period"] <= min(p["series"][0]["period"] for p in parts if p["series"])
