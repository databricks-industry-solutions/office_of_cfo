"""AI ROI v2 on the local warehouse: phases in the portfolio, all-in spend by month, payback."""
from __future__ import annotations

import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

pytest.importorskip("pandas")
pytest.importorskip("duckdb")

from server.ai_roi import service  # noqa: E402
from server.tests.ai_roi_local import install  # noqa: E402

INDUSTRIES = ["software", "capmarkets"]


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_portfolio_carries_the_phase(monkeypatch, industry):
    install(monkeypatch, industry)
    pf = service.portfolio()
    by_phase = {p["phase"]: p for p in pf["projects"]}
    build = by_phase["build"]
    assert build["phase_source"] == "register" and build["months_live"] is None
    assert build["reason"].startswith("In build: spend to date") and build["rotu"]["na"] == "no_data"
    assert build["project_spend_to_date"]["actual"] > 0 and build["owner"]
    # the project six months into its ramp-up is judged on its business case, not its (negative) return
    ramp = next(p for p in pf["projects"] if p["phase"] == "ramp_up")
    assert ramp["reason"].startswith("Ramp-up, ") and ramp["status"] != "at_risk", ramp
    assert {p["phase"] for p in pf["projects"]} == {"build", "ramp_up", "run"}


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_evolution_is_all_in_and_ties_to_the_summary(monkeypatch, industry):
    install(monkeypatch, industry)
    ev, s = service.evolution(window="fy"), service.summary(window="ytd")
    pts = ev["points"]
    assert all({"token_spend", "other_opex", "capex", "benefits"} <= set(p) for p in pts)
    # the chart runs on through the month in close (an estimate); the headline's year to date stops before it
    closed = [p for p in pts if p["period"] <= s["selection"]["period"]]
    assert closed and closed[-1]["period"] == s["selection"]["period"] != pts[-1]["period"]
    assert sum(p["token_spend"] + p["other_opex"] for p in closed) == pytest.approx(s["ai_opex"], abs=1)
    assert sum(p["capex"] for p in closed) == pytest.approx(s["ai_capex"], abs=1)


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_breakeven_reports_the_payback_period(monkeypatch, industry):
    install(monkeypatch, industry)
    be = service.breakeven()
    assert be["state"] in ("actual", "forecast")
    first, month = be["series"][0]["period"], be["month"]
    expected = [p["period"] for p in be["series"]].index(month)   # monthly series: the index is the months
    assert be["payback_months"] == expected > 0, (first, month)


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_spend_by_month_and_by_project_tie_to_the_window(monkeypatch, industry):
    install(monkeypatch, industry)
    sp = service.ai_spend(window="fy", compare="budget")
    months = sp["by_month"]
    assert [m["period"] for m in months] == sp["months"]["actual"] + sp["months"]["forecast"]
    assert any(not m["actual"] for m in months) and all(m["plan"] is not None for m in months)
    assert sum(m["token_spend"] for m in months) == pytest.approx(sp["token_spend"]["value"], abs=1)
    assert sum(m["token_budget"] for m in months) == pytest.approx(sp["token_spend"]["budget"], abs=1)
    projects = sp["by_project"]
    assert sum(p["total"] for p in projects) == pytest.approx(sp["ai_opex"] + sp["ai_capex"], abs=1)
    assert sum(p["token_budget"] for p in projects) == pytest.approx(sp["token_spend"]["budget"], abs=1)
    assert [p["variance"] for p in projects] == sorted((p["variance"] for p in projects), reverse=True)
    buckets = {p["project_code"]: p for p in projects if p["bucket"]}
    assert set(buckets) == {"NO_PROJECT", "UNALLOCATED"}
    # the no-project bucket is the same set as the no-project-by-BU panel (unallocated is shown apart)
    assert buckets["NO_PROJECT"]["token_spend"] == pytest.approx(sum(r["token_spend"] for r in sp["no_project_by_bu"]),
                                                                abs=1)
    # unallocated is one thing in both places: no business unit, whatever project code it carries, against the
    # one expected level the budget plans (the card and the variance by project used to disagree, even in sign)
    assert buckets["UNALLOCATED"]["token_spend"] == pytest.approx(sp["unallocated"]["value"], abs=1)
    assert buckets["UNALLOCATED"]["variance"] == pytest.approx(sp["unallocated"]["excess"], abs=1)


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_benefits_by_month_ties_to_the_types(monkeypatch, industry):
    install(monkeypatch, industry)
    b = service.benefits()
    # the chart runs on through the month in close (an estimate); the types are the window's, which stops before it
    months, close = b["by_month"][:-1], b["by_month"][-1]
    assert [m["period"] for m in months] == b["months"]["actual"] and close["period"] == b["selection"]["close_period"]
    assert sum(m["realised"] for m in months) == pytest.approx(sum(t["realised"] for t in b["by_type"]), abs=1)
    assert sum(m["planned"] for m in months) == pytest.approx(sum(t["planned"] for t in b["by_type"]), abs=1)


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_rows_with_plan_or_budget_alone_are_not_listed(monkeypatch, industry):
    install(monkeypatch, industry)
    from server.ai_roi import reads
    for kw in [{}, {"scope_type": "business_line", "scope_id": reads.business_lines()[0]}, {"project": "none"}]:
        for p in service.portfolio(**kw)["projects"]:
            assert p["phase"] == "build" or p["token_spend"] or p["benefits"], (kw, p["project_code"])
        for r in service.contribution(by="entity", **kw)["rows"]:
            assert r["token_spend"] or r["ai_opex"] or r["ai_capex"] or r["benefits"], (kw, r)



@pytest.mark.parametrize("industry", INDUSTRIES)
def test_review_fixes_on_the_summary(monkeypatch, industry):
    install(monkeypatch, industry)
    mtd = service.summary(window="mtd")
    if mtd["benefits"]["realised"] == 0 and mtd["benefits"]["pending"]:
        assert mtd["rotu"]["na"] == "pending_validation" and mtd["rotu"]["value"] is None
    if mtd["benefits"]["pending"]:              # the month in close is partly approved: the upside is shown
        assert mtd["rotu"]["with_pending"]["value"] > (mtd["rotu"]["value"] or -1)
    assert mtd["benefits"]["pending_latest"] == pytest.approx(mtd["benefits"]["pending"], abs=1)
    fy, ytd = service.summary(window="fy", compare="budget"), service.summary(window="ytd")
    assert fy["rotu"]["floor_to_date"] and fy["rotu"]["floor"] == ytd["rotu"]["floor"]   # to date, not vs forecast spend
    assert fy["net_ai_return"]["floor"] == ytd["net_ai_return"]["floor"]


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_ids_are_in_display_months(monkeypatch, industry):
    from server.demo_calendar import set_browser_today
    install(monkeypatch, industry)
    set_browser_today("2026-10-21")                              # four months ahead of the seed close
    try:
        ex = service.export(window="mtd")
        months = {j["period"] for j in ex["journals"]} | {j["ledger_period"] for j in ex["journals"]}
        for j in ex["journals"]:
            assert j["je_id"][6:13] in months | {j["prior_period"]}, j["je_id"]
        flagged = service.benefits(window="ytd")["flagged"]
        assert all(f["period"] in f["benefit_id"] for f in flagged)
    finally:
        set_browser_today(None)


def test_the_build_forecast_does_not_depend_on_the_scope(monkeypatch):
    install(monkeypatch, "software")
    from server.ai_roi import reads
    whole = service.ai_spend(window="fy")["full_year"]["token_spend"]
    parts = sum(service.ai_spend(window="fy", scope_type="business_unit", scope_id=o["business_unit_id"])
                ["full_year"]["token_spend"] for o in reads.org_units())
    assert parts == pytest.approx(whole, rel=1e-6)


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_the_uplift_on_the_benefits_tab_is_approved_claims_only(monkeypatch, industry):
    """Revenue uplift at margin is the revenue-uplift line of the approved benefits, not a figure with pending claims
    in it (the tab said otherwise to the headline)."""
    install(monkeypatch, industry)
    b = service.benefits()
    approved = sum(t["realised"] for t in b["by_type"] if t["key"] == "revenue_uplift")
    assert b["revenue_uplift"]["margin"] == pytest.approx(approved, abs=1)
