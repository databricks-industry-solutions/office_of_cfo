"""AI ROI v2 endpoints on the local warehouse, all five industries, with a demo date offset."""
from __future__ import annotations

import csv
import io
import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

pytest.importorskip("pandas")
pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.ai_roi import reads  # noqa: E402
from server.config import set_current_industry  # noqa: E402
from server.demo_calendar import set_browser_today  # noqa: E402
from server.routes import ai_roi  # noqa: E402
from server.tests.ai_roi_local import warehouse  # noqa: E402

INDUSTRIES = ["consumer", "software", "fsi", "energy", "capmarkets"]
TODAY = "2026-09-15"                       # display = seed + 3 months
KEYS = {
    "summary": {"rotu", "net_ai_return", "token_spend", "benefits", "ai_opex", "ai_capex", "full_year", "context"},
    "breakeven": {"state", "month", "series"},
    "portfolio": {"projects", "buckets", "programme"},
    "contribution": {"by", "rows", "total"},
    "evolution": {"points"},
    "ai-spend": {"token_spend", "full_year", "project_spend", "pct_of_revenue", "coverage", "no_project_by_bu",
                 "unallocated", "by_provider", "by_tier", "mix_baseline", "mix_bands"},
    "benefits": {"by_type", "by_project", "by_evidence", "validation", "flagged", "revenue_uplift", "context"},
    "methodology": {"parameters", "data_quality"},
    "export": {"ledger", "journals", "note"},
}
# per industry, not per window
EXPLAINED = {"definitions": {"terms", "na_reasons", "method"}, "reference": {"sections", "markdown", "params_applied_at"}}


def _client() -> TestClient:
    app = FastAPI()

    @app.middleware("http")
    async def _ctx(request: Request, call_next):          # as app.py does
        set_current_industry(request.headers.get("X-Industry"))
        set_browser_today(request.headers.get("X-Demo-Today"))
        return await call_next(request)
    app.include_router(ai_roi.router, prefix="/api")
    return TestClient(app)


@pytest.fixture
def api(monkeypatch):
    """``api(industry, path, **params)`` -> response, on the local warehouse."""
    client = _client()

    def call(industry, path, today=TODAY, **params):
        reads.forget_not_seeded()
        monkeypatch.setattr(reads, "query", warehouse(industry).query)
        return client.get(f"/api/ai-roi/{path}", params=params,
                          headers={"X-Industry": industry, "X-Demo-Today": today})
    return call


def _ok(resp):
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["available"] is True, body
    return body


def _code(api, industry):
    return _ok(api(industry, "selection"))["projects"][0]["project_code"]


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_every_endpoint_answers_in_every_industry(api, industry):
    sel = _ok(api(industry, "selection"))
    assert sel["close_period"] == "2026-09" and sel["projects"] and sel["business_lines"]
    assert sel["last_closed"] == "2026-08"                                  # the headline windows end here
    for path, keys in KEYS.items():
        body = _ok(api(industry, path))
        assert keys <= set(body), (path, keys - set(body))
        assert body["months"]["actual"][-1] == "2026-08"                    # display months; September is in close
        assert body["missing_months"] == {"actual": [], "compare": []} and body["units"]["money"] == "USD"
    for path, keys in EXPLAINED.items():
        assert keys <= set(_ok(api(industry, path))), path
    s = _ok(api(industry, "summary"))
    assert s["rotu"]["value"] is not None and s["rotu"]["floor"]["value"] < s["rotu"]["value"]
    assert "validated" not in s["benefits"] and s["benefits"]["pending"] >= 0      # realised = approved only
    b = _ok(api(industry, "breakeven"))
    assert b["series"][-1]["period"] > "2026-09" and b["series"][0]["actual"]


def test_each_project_says_where_it_has_figures(api):
    """The project picker greys out a project in an entity it has no figures for: a project listed for a unit has
    spend or benefits there, and one not listed for it has none."""
    sel = _ok(api("consumer", "selection"))
    p = next(x for x in sel["projects"] if x["business_units"])
    bu = p["business_units"][0]
    assert p["business_lines"]
    here = _ok(api("consumer", "summary", project=p["project_code"], scope_type="business_unit", scope_id=bu))
    assert here["token_spend"]["value"] or here["benefits"]["realised"]
    units = {u["business_unit_id"] for r in sel["regions"] for le in r["legal_entities"] for u in le["business_units"]}
    away = sorted(units - set(p["business_units"]))
    if away:
        none = _ok(api("consumer", "summary", project=p["project_code"], scope_type="business_unit", scope_id=away[0]))
        assert not none["token_spend"]["value"] and not none["benefits"]["realised"]


@pytest.mark.parametrize("params", [
    {"scope_type": "business_unit", "scope_id": "BU-999"}, {"scope_type": "business_line", "scope_id": "Products"},
    {"window": "week"}, {"compare": "plan"}, {"period": "2026-10"}, {"project": "PRJ-NOPE"},
])
def test_invalid_selection_is_400(api, params):
    assert api("energy", "summary", **params).status_code == 400


def test_other_invalid_parameters_are_400(api):
    assert api("software", "contribution", by="desk").status_code == 400
    assert api("software", "export", format="pdf").status_code == 400
    assert api("software", "export", format="csv").status_code == 400                 # needs a dataset


def test_unseeded_industry_is_an_explicit_empty_state(monkeypatch):
    def missing(sql, use_cache=True):
        raise RuntimeError("[TABLE_OR_VIEW_NOT_FOUND] ai_roi_settings cannot be found")
    monkeypatch.setattr(reads, "query", missing)
    reads.forget_not_seeded()
    client = _client()
    for path in ["selection", *KEYS, *EXPLAINED]:
        resp = client.get(f"/api/ai-roi/{path}", headers={"X-Industry": "software"})
        assert resp.status_code == 200 and resp.json()["available"] is False, path
    reads.forget_not_seeded()


def test_an_unreadable_org_is_503_not_an_empty_state(monkeypatch, api):
    from server.ai_roi.errors import Unavailable

    def broken():
        raise Unavailable("org", code="org")
    monkeypatch.setattr(reads, "org_units", broken)
    assert api("software", "summary", scope_type="business_unit", scope_id="BU-100").status_code == 503


def test_an_unrelated_error_is_not_called_unseeded(monkeypatch):
    def broken(sql, use_cache=True):
        raise RuntimeError("Query failed: warehouse 'f9e' does not exist")
    monkeypatch.setattr(reads, "query", broken)
    reads.forget_not_seeded()
    with pytest.raises(RuntimeError):
        _client().get("/api/ai-roi/summary", headers={"X-Industry": "software"})


@pytest.mark.parametrize("industry", ["software", "energy"])
@pytest.mark.parametrize("by", ["entity", "project", "matrix"])
def test_contribution_adds_up_to_the_summary(api, industry, by):
    for params in ({}, {"scope_type": "region", "scope_id": "EMEA"}, {"window": "t12m"}):
        s, c = _ok(api(industry, "summary", **params)), _ok(api(industry, "contribution", by=by, **params))
        for key, want in (("token_spend", s["token_spend"]["value"]), ("benefits", s["benefits"]["realised"]),
                          ("ai_opex", s["ai_opex"]), ("ai_capex", s["ai_capex"])):
            got = sum(r[key] for r in c["rows"])
            assert abs(got - want) < 0.05 * max(1, len(c["rows"])), (by, params, key, got, want)
        total = c["total"]["net_ai_return"]["value"]
        if total is not None:            # rows with a value + the reconciling figure = the total
            got = sum(r["net_ai_return"]["value"] or 0 for r in c["rows"]) + c["total"]["net_ai_return_not_covered"]
            assert abs(got - total) < 0.05 * len(c["rows"]), (by, params, got, total)
        if not params:                                    # consolidated: the buckets are always rows
            assert any(r["bucket"] for r in c["rows"]), by


def test_portfolio_lists_only_active_projects_and_ties_for_a_project(api):
    bu = _ok(api("software", "portfolio", scope_type="business_unit", scope_id="BU-100"))
    assert bu["projects"] and all(x["token_spend"] or x["benefits"] or x["ai_spend"] for x in bu["projects"])
    assert all(x["status_as_at"] == "2026-09" for x in bu["projects"])
    code = _code(api, "software")
    one = _ok(api("software", "portfolio", project=code))
    assert [x["project_code"] for x in one["projects"]] == [code] and one["buckets"] == []
    assert one["programme"]["token_spend"] == one["projects"][0]["token_spend"]


def test_status_is_as_at_the_close_whatever_the_period(api):
    now = {x["project_code"]: x["status"] for x in _ok(api("software", "portfolio"))["projects"]}
    then = {x["project_code"]: x["status"] for x in _ok(api("software", "portfolio", period="2025-12"))["projects"]}
    assert {k: v for k, v in then.items() if k in now} == {k: now[k] for k in then}
    assert any("metered or attested" in x["reason"] for x in _ok(api("software", "portfolio"))["projects"])


def test_portfolio_projects_plus_buckets_make_the_programme(api):
    p = _ok(api("software", "portfolio"))
    total = sum(x["token_spend"] for x in p["projects"]) + sum(x["token_spend"] for x in p["buckets"])
    assert abs(total - p["programme"]["token_spend"]) < 0.05
    statuses = {x["status"] for x in p["projects"]}
    assert statuses <= {"on_track", "watch", "at_risk", "insufficient_data"} and len(statuses) >= 2
    assert all("stop" not in x["reason"].lower() for x in p["projects"])
    assert {x["breakeven"]["state"] for x in p["projects"]} <= {"actual", "forecast", "not_within_forecast", "na",
                                                                 "no_data"}


def test_unallocated_only_at_scopes_containing_corporate(api):
    u = _ok(api("energy", "ai-spend"))["unallocated"]
    assert u["value"] > 0 and u["expected"] > 0
    code = _code(api, "energy")
    assert _ok(api("energy", "ai-spend", project=code))["unallocated"]["expected"] is None    # not like for like
    corp = [r for r in _ok(api("energy", "ai-spend"))["no_project_by_bu"] if r["business_unit_id"] == "BU-900"]
    assert not corp or corp[0]["token_spend"] < u["value"]               # unallocated isn't listed twice
    assert _ok(api("energy", "ai-spend", scope_type="business_unit", scope_id="BU-900"))["unallocated"]
    assert _ok(api("energy", "ai-spend", scope_type="business_unit", scope_id="BU-200"))["unallocated"] is None
    assert _ok(api("energy", "ai-spend", scope_type="region", scope_id="EMEA"))["unallocated"] is None


@pytest.mark.parametrize("params", [{}, {"scope_type": "business_unit", "scope_id": "BU-200", "window": "qtd"}])
def test_export_ties_to_the_ledger_and_journals(api, params):
    wh = warehouse("software")
    e = _ok(api("software", "export", **params))
    # display Jul-Aug / Jan-Aug 2026 = seed Apr-May 2026 / Oct 2025-May 2026 (offset 3; September is in close)
    seed = ["2026-04", "2026-05"] if params else \
        [f"2025-{m:02d}" for m in range(10, 13)] + [f"2026-{m:02d}" for m in range(1, 6)]
    shown = set(e["months"]["actual"])
    months = ", ".join(f"'{m}'" for m in seed)
    scope = " AND business_unit_id = 'BU-200'" if params else ""
    want_l = wh.con.execute(f"SELECT sum(amount_usd) FROM office_of_cfo.software_serving.ai_roi_token_ledger "
                            f"WHERE period IN ({months}){scope}").fetchone()[0]
    want_j = wh.con.execute(f"SELECT count(*) FROM office_of_cfo.software_serving.ai_roi_proposed_journals "
                            f"WHERE period IN ({months}){scope}").fetchone()[0]
    assert abs(sum(r["amount_usd"] for r in e["ledger"]) - float(want_l)) < 0.01
    assert len(e["journals"]) == want_j and "posting period" in e["note"]
    assert {r["period"] for r in e["ledger"]} <= shown and {r["period"] for r in e["journals"]} <= shown
    assert all(r["entry_date"][:7] == r["period"] for r in e["journals"])        # dates on the display calendar
    resp = api("software", "export", dataset="ledger", format="csv", **params)
    assert resp.status_code == 200 and resp.headers["content-type"].startswith("text/csv")
    assert "attachment" in resp.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(resp.text)))
    assert len(rows) == len(e["ledger"]) and "amount_usd" in rows[0]
    assert abs(sum(float(r["amount_usd"]) for r in rows) - float(want_l)) < 0.01


def test_export_with_a_project_notes_the_journals_are_entity_only(api):
    code = _code(api, "software")
    e = _ok(api("software", "export", project=code))
    assert e["note"] and {r["project_code"] for r in e["ledger"]} == {code}
    assert len(e["journals"]) == len(_ok(api("software", "export"))["journals"])


def test_na_is_explained(api):
    code = _code(api, "software")
    m = _ok(api("software", "summary", scope_type="business_unit", scope_id="BU-400", project=code, window="mtd"))
    assert m["rotu"]["value"] is not None or m["rotu"]["na"] in ("below_materiality", "negative_spend", "no_data")
    p = _ok(api("software", "summary", project=code))
    assert p["context"]["pct_of_revenue"] == {"value": None, "na": "not_applicable"}
    s = _ok(api("software", "summary"))
    assert 0.0005 < s["context"]["pct_of_revenue"]["value"] < 0.05         # revenue line only, 6 decimals


def test_only_the_v2_endpoints_are_mounted():
    paths = {getattr(r, "path", "") for r in ai_roi.router.routes}
    assert paths == {"/ai-roi/" + p for p in ("selection", "summary", "breakeven", "portfolio", "contribution",
                                              "evolution", "ai-spend", "ai-spend/mix-simulation", "benefits",
                                              "methodology", "export", "definitions", "reference",
                                              "claims", "claims/form", "claims/{claim_id}",
                                              "claims/{claim_id}/{action}")}


def test_full_year_is_actual_plus_forecast_against_a_full_year_comparison(api):
    fy = _ok(api("software", "summary", window="fy", compare="budget"))
    ytd = _ok(api("software", "summary", window="ytd"))
    assert fy["months"]["forecast"] == ["2026-09", "2026-10", "2026-11", "2026-12"]     # from the month in close on
    assert fy["token_spend"]["value"] == fy["full_year"]["token_spend"] > ytd["token_spend"]["value"]
    assert fy["token_spend"]["compare"] == fy["full_year"]["token_budget"]
    assert fy["benefits"]["forecast"] > 0 and fy["benefits"]["floor"] == ytd["benefits"]["floor"]
    past = _ok(api("software", "summary", window="fy", period="2025-12"))
    assert past["months"]["forecast"] == [] and past["full_year"]["forecast_months"] == []


def test_comparisons_line_up(api):
    q = _ok(api("software", "summary", window="qtd", compare="prior"))
    assert q["months"]["actual"] == ["2026-07", "2026-08"]                             # September is in close
    assert q["months"]["compare"] == ["2026-04", "2026-05"]                            # the previous quarter
    b = _ok(api("software", "summary", window="qtd", compare="budget"))
    assert b["token_spend"]["compare"] == _ok(api("software", "ai-spend", window="qtd"))["token_spend"]["budget"]


def test_year_boundary_offset(api):
    s = _ok(api("software", "summary", today="2027-01-10"))           # display Jan 2027 = seed Jun 2026
    # the month in close (Jan 2027) is not in the headline: year to date runs to the last closed month, December
    assert s["months"]["actual"] == [f"2026-{m:02d}" for m in range(1, 13)]
    assert s["months"]["compare"] == [f"2025-{m:02d}" for m in range(1, 13)]
    assert s["token_spend"]["value"] > 0
    m = _ok(api("software", "summary", window="mtd", today="2027-01-10"))      # December 2026 against December 2025
    assert m["months"]["actual"] == ["2026-12"] and m["months"]["compare"] == ["2025-12"]
    assert m["token_spend"]["value"] > 0 and m["token_spend"]["compare"] > 0


def test_months_before_the_data_are_flagged_not_zero(api):
    s = _ok(api("software", "summary", period="2025-03", window="t12m"))
    first = s["selection"]["first_period"]
    assert first and s["missing_months"]["actual"] == [m for m in s["months"]["actual"] if m < first] != []
    assert s["token_spend"]["compare"] is None and s["rotu"]["compare"]["na"] == "no_data"
    before = (lambda y, m: f"{y - (m == 1):04d}-{(m - 2) % 12 + 1:02d}")(int(first[:4]), int(first[5:]))
    assert api("software", "summary", period=before).status_code == 400


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_targets_roll_the_units_up_weighted_by_token_spend(api, industry):
    """The CFO's target is the units' targets weighted by their token spend (project targets in their spend)."""
    s = _ok(api(industry, "summary"))
    c = _ok(api(industry, "contribution", by="entity"))
    spend = sum(r["token_spend"] for r in c["rows"])
    target_benefits = sum((r["rotu_target"]["value"] + 1) * r["token_spend"] for r in c["rows"]
                          if r["rotu_target"]["value"] is not None)
    small = sum(r["token_spend"] for r in c["rows"] if r["rotu_target"]["value"] is None)   # under materiality
    assert small < 0.02 * spend
    rolled = target_benefits / (spend - small) - 1
    assert abs(rolled - s["rotu"]["target"]["value"]) < 0.01, (rolled, s["rotu"]["target"])
    assert s["benefits"]["target"] == pytest.approx((s["rotu"]["target"]["value"] + 1) * s["token_spend"]["value"],
                                                    rel=1e-4)
    targets = _ok(api(industry, "methodology"))["parameters"]["targets"]
    units = {u["key"]: u for u in targets["business_units"]}
    assert targets["default_return"] == 2.0 and units["BU-200"]["return"] == 4.0 and units["BU-200"]["name"] != "BU-200"
    assert [p["key"][:-2] for p in targets["projects"]] == [_code(api, industry)[:-2]]       # this industry's only
    code_assist = targets["projects"][0]["key"]
    assert _ok(api(industry, "summary", project=code_assist))["rotu"]["target"]["value"] == pytest.approx(1.0)  # 2:1
    bu = _ok(api(industry, "summary", scope_type="business_unit", scope_id="BU-200"))["rotu"]["target"]["value"]
    assert 1.0 < bu <= 4.0                     # 5:1, less where code assist (2:1) spends in the unit
    p = _ok(api(industry, "portfolio"))
    assert all("rotu_target" in x for x in p["projects"]) and p["programme"]["rotu_target"]["value"] is not None


def test_a_run_project_under_its_target_is_watch_not_at_risk(api):
    seen = [x for i in INDUSTRIES for x in _ok(api(i, "portfolio"))["projects"] if "target" in x["reason"]]
    assert seen and all(x["status"] == "watch" and x["phase"] == "run" for x in seen)


def test_the_date_picker_windows_answer(api):
    lm = _ok(api("software", "summary", window="pm", compare="prior"))
    assert lm["months"]["actual"] == ["2026-07"] and lm["months"]["compare"] == ["2026-06"]     # September is in close
    ly = _ok(api("software", "evolution", window="py"))
    assert ly["months"]["actual"][0] == "2025-01" and ly["points"][-1]["period"] == "2025-12"
    assert all(p["actual"] for p in ly["points"])                             # a past year: all actuals
    cu = _ok(api("software", "benefits", window="custom", start="2026-03", period="2026-06"))
    assert cu["selection"]["start"] == "2026-03" and [m["period"] for m in cu["by_month"]] == \
        ["2026-03", "2026-04", "2026-05", "2026-06"]
    assert api("software", "summary", window="custom").status_code == 400


def test_the_month_in_close_carries_its_pending_claims(api):
    ev = _ok(api("software", "evolution"))
    close = next(p for p in ev["points"] if p["period"] == "2026-09")
    assert close["pending"] > 0 and all(p["pending"] == 0 for p in ev["points"] if p["period"] < "2026-09")
    b = _ok(api("software", "benefits"))
    assert b["by_month"][-1]["pending"] > 0


def test_the_portfolio_looks_ahead_on_each_projects_forecast(api):
    """The quadrants are forward-looking: the next months' forecast return against target, and forecast spend."""
    p = _ok(api("software", "portfolio"))
    assert p["forward_months"][0] == "2026-10" and 1 <= len(p["forward_months"]) <= 12
    live = [x for x in p["projects"] if x["phase"] != "build"]
    assert live and all(x["forward"]["ai_spend"] > 0 and x["forward"]["rotu_target"]["value"] is not None for x in live)
    ramp = [x for x in live if x["phase"] == "ramp_up"]
    assert all(x["forward"]["benefits"] is not None for x in ramp)
    total = sum(x["forward"]["ai_spend"] for x in p["projects"])
    assert total <= p["programme"]["forward"]["ai_spend"] + 1                # the buckets carry spend too


def test_the_portfolio_flags_what_the_position_cannot_show(api):
    """Status stays as the PMO's record; the dot's caveats ride beside it as flags, none for a project in build."""
    p = _ok(api("software", "portfolio"))
    by = {x["project_code"]: x for x in p["projects"]}
    assert all(isinstance(x["flags"], list) for x in p["projects"])
    assert by["PRJ-SW-08"]["flags"] == []                                    # in build
    assert [f["kind"] for f in by["PRJ-SW-07"]["flags"]][:1] == ["ramp_up"]
    assert any(f["kind"] == "no_cost" for f in by["PRJ-SW-06"]["flags"])
    assert any(f["kind"] == "modelled" and f["severity"] == "warn" for f in by["PRJ-SW-02"]["flags"])
    assert any(f["kind"] == "behind_plan" for f in by["PRJ-SW-04"]["flags"])


def test_the_portfolio_looks_ahead_whatever_the_window(api):
    """Which projects are listed, and which carry the divergence flag, do not depend on the selected window."""
    def view(**kw):
        p = _ok(api("software", "portfolio", **kw))
        return ({x["project_code"] for x in p["projects"]},
                {x["project_code"] for x in p["projects"] if any(f["kind"] == "diverges" for f in x["flags"])})
    base = view()
    for kw in ({"window": "py"}, {"window": "mtd"}, {"window": "fy"}, {"window": "pm"}, {"window": "t12m"}):
        assert view(**kw) == base, kw


def test_each_live_project_carries_the_return_of_its_last_three_closed_months(api):
    """Between the year to date and the forecast, so a project falling from one to the other can be seen doing so."""
    p = _ok(api("software", "portfolio"))
    live = [x for x in p["projects"] if x["phase"] != "build"]
    assert live and all("rotu" in x["recent"] and "rotu_target" in x["recent"] for x in live)
    assert any(x["recent"]["rotu"]["value"] is not None for x in live)


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_the_target_mix_adds_up_and_explains_the_consolidated_target(api, industry):
    """Where the consolidated target comes from: the shares add up, and their spend-weighted targets give it."""
    m = _ok(api(industry, "methodology"))["parameters"]["targets"]["mix"]
    assert {x["kind"] for x in m} <= {"unit", "project", "untagged", "unallocated"} and m
    assert sum(x["share"]["value"] for x in m) == pytest.approx(1, abs=0.001)
    weighted = sum((x["target"]["value"] + 1) * x["token_spend"] for x in m if x["target"]["value"] is not None)
    covered = sum(x["token_spend"] for x in m if x["target"]["value"] is not None)
    s = _ok(api(industry, "summary"))
    assert weighted / covered - 1 == pytest.approx(s["rotu"]["target"]["value"], abs=0.02)


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_the_explanations_are_rendered_at_the_industry_s_parameters(api, industry):
    d = _ok(api(industry, "definitions"))
    assert len(d["terms"]) == 66 and d["terms"]["rotu"]["title"] == "Return on token spend"
    assert "{coverage_threshold" not in d["terms"]["net_ai_return"]["body"]          # parameters filled
    assert "{group}" in d["terms"]["contribution"]["body"]                            # copy left for the browser
    status = next(x for x in d["method"]["sections"] if x["id"] == "status")
    assert "more than 5% is Watch" in status["paragraphs"][0]
    assert any(x["id"] == "targets" for x in d["method"]["sections"])                 # every industry has targets
    r = _ok(api(industry, "reference"))
    assert [x["title"] for x in r["sections"]][-2:] == ["Metric view measures", "Parameters"]
    rotu = next(i for x in r["sections"] for i in x["items"] if i["term"] == "rotu")
    assert rotu["computed_in"] == {"python": "ai_roi_engine.measures.rotu", "metric_view": "Return on Tokens Used",
                                   "sql": None}
    assert {"key": "materiality_usd", "value": 1000.0, "unit": "USD",
            "meaning": "Return on token spend is n/a below this token spend"} in rotu["params"]
    assert r["markdown"].startswith("# AI ROI: how each figure is calculated")


def test_the_frontend_s_definitions_fixture_is_current(api):
    import json
    fixture = _APP / "frontend/src/test/fixtures/aiRoi/software.definitions.json"
    assert _ok(api("software", "definitions")) == json.loads(fixture.read_text()), \
        "re-run: python -I scripts/ai_roi_fixtures.py"


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_spend_by_maker_and_by_tier_add_up_to_the_token_spend(api, industry):
    """Every scope: the makers, their billing channels and the tiers each reconcile to the window's token spend."""
    code = _code(api, industry)
    for params in ({}, {"scope_type": "business_unit", "scope_id": "BU-200"}, {"project": code}):
        s = _ok(api(industry, "ai-spend", **params))
        total = s["token_spend"]["value"]
        assert sum(p["spend"] for p in s["by_provider"]) == pytest.approx(total, abs=0.05), params
        assert sum(t["spend"] for t in s["by_tier"]) == pytest.approx(total, abs=0.05), params
        for p in s["by_provider"]:
            assert sum(c["spend"] for c in p["billed_via"]) == pytest.approx(p["spend"], abs=0.05)
    whole = _ok(api(industry, "ai-spend"))
    assert [t["tier"] for t in whole["by_tier"]] == ["economy", "mid", "premium"]
    assert {"OpenAI", "Anthropic", "Google", "Meta", "xAI", "DeepSeek", "Moonshot AI"} <= \
        {p["provider_name"] for p in whole["by_provider"]}


def test_a_model_keeps_its_tier_whatever_the_scope(api):
    def tiers(**params):
        s = _ok(api("software", "ai-spend", **params))
        return {m["model"]: t["tier"] for t in s["by_tier"] for m in t["models"]}
    whole = tiers()
    for params in ({"scope_type": "business_unit", "scope_id": "BU-300"}, {"window": "mtd"}):
        assert all(whole[m] == t for m, t in tiers(**params).items()), params


def test_the_mix_simulation_starts_at_today_and_saves_when_premium_moves_down(api):
    s = _ok(api("consumer", "ai-spend"))
    base = _ok(api("consumer", "ai-spend/mix-simulation"))
    assert base["simulated"] and base["token_spend"]["delta"] == 0
    assert base["token_spend"]["baseline"] == pytest.approx(s["token_spend"]["value"], abs=0.05)
    m = s["mix_baseline"]
    mix = f"economy:{m['economy']},mid:{round(1 - m['economy'], 4)},premium:0"
    cheaper = _ok(api("consumer", "ai-spend/mix-simulation", mix=mix))
    assert cheaper["token_spend"]["delta"] < 0
    assert cheaper["rotu"]["scenario"]["value"] > cheaper["rotu"]["baseline"]["value"]
    assert cheaper["benefits"] == base["benefits"]


def test_a_facts_view_seeded_before_the_model_mix_still_serves_the_tab_without_it(monkeypatch):
    """Until an industry is reseeded its facts view has no model or maker: every endpoint answers as before, the
    spend tab leaves the mix out (rather than showing it all unknown) and the simulator says there is none."""
    import re
    wh = warehouse("software")

    def old_view(sql, use_cache=True):
        # as Databricks says it: the missing column, then suggestions that name columns the view does have
        for col in ("model", "provider"):
            if "ai_roi_facts" in sql and re.search(rf"\b{col}\b", sql):
                raise RuntimeError(
                    f"[UNRESOLVED_COLUMN.WITH_SUGGESTION] A column, variable, or function parameter with name `{col}` "
                    "cannot be resolved. Did you mean one of the following? [`target_ratio`, `source`, `method`, "
                    "`tokens`, `amount_usd`]. SQLSTATE: 42703")
        return wh.query(sql)
    client = _client()

    def get(path, query):
        reads.forget_not_seeded()
        monkeypatch.setattr(reads, "query", query)
        return client.get(f"/api/ai-roi/{path}", headers={"X-Industry": "software", "X-Demo-Today": TODAY})
    now, before = get("ai-spend", wh.query).json(), get("ai-spend", old_view).json()
    assert before["available"] is True
    assert not {"by_provider", "by_tier", "mix_baseline", "mix_bands"} & set(before)
    assert before["token_spend"] == now["token_spend"]
    assert get("summary", old_view).json()["rotu"] == get("summary", wh.query).json()["rotu"]
    sim = get("ai-spend/mix-simulation", old_view).json()
    assert sim["simulated"] is False and sim["na"] == "no_data"


def test_in_a_full_year_window_the_mix_says_it_is_to_date(api):
    """Review finding: the forecast has no model, so the mix and the simulator cover the actual months only; in a
    window with forecast months they say so (and agree with each other), rather than look like the tab's figure."""
    fy = _ok(api("software", "ai-spend", window="fy"))
    sim = _ok(api("software", "ai-spend/mix-simulation", window="fy"))
    assert fy["mix_to_date"] is True and sim["mix_to_date"] is True and fy["mix_months"] == sim["mix_months"]
    assert sim["token_spend"]["baseline"] == pytest.approx(sum(t["spend"] for t in fy["by_tier"]), abs=0.05)
    assert sim["token_spend"]["baseline"] < fy["token_spend"]["value"]              # the tab adds the forecast
    ytd = _ok(api("software", "ai-spend", window="ytd"))
    assert ytd["mix_to_date"] is False


@pytest.mark.parametrize("mix", ["economy:0.5,mid:0.6", "luxury:1", "economy=1", "economy:1,economy:0", "x" * 65])
def test_a_bad_mix_is_400(api, mix):
    assert api("software", "ai-spend/mix-simulation", mix=mix).status_code in (400, 422)


def test_a_model_reads_by_name_and_keeps_its_id():
    from server.ai_roi.service import model_name
    assert [model_name(m) for m in ("databricks-claude-sonnet-5-5", "databricks-gpt-oss-120b", "gpt-6-1-sol",
                                    "databricks-deepseek-v4-1-flash-1017", "databricks-kimi-k3", None)] == \
        ["Claude Sonnet 5.5", "GPT OSS 120B", "GPT 6.1 Sol", "DeepSeek V4.1 Flash 1017", "Kimi K3", "Unknown"]
