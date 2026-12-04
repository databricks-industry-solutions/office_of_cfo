"""Layer 4 on the local warehouse: every Genie example and every dashboard query runs on v2's data,
and the Genie headline agrees with the app.

DuckDB has no metric views, so ``mv_ai_roi`` is emulated: its dimensions become columns of the facts
view, and each ``MEASURE()`` is expanded into its expression (as the parity test does).
"""
from __future__ import annotations

import importlib.util
import pathlib
import re
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
ROOT = _APP.parent
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

INDUSTRIES = ("consumer", "software", "fsi", "energy", "capmarkets")


def _load(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def mv():
    pytest.importorskip("duckdb")
    pytest.importorskip("pandas")
    yaml = pytest.importorskip("yaml")
    from server.tests.ai_roi_local import _dg
    _dg()
    from ai_roi.portable.render import render_metric_view
    return yaml.safe_load(render_metric_view(target="c.s.mv", facts="FACTS").split("$$")[1])


@pytest.fixture(scope="module")
def builders():
    return _load("l4_genie", ROOT / "genie/ai_roi/build.py"), _load("l4_aibi", ROOT / "aibi/ai_roi/build.py")


def emulate(sql: str, industry: str, mv: dict) -> str:
    serving = f"office_of_cfo.{industry}_serving"
    measures = {m["name"]: m["expr"] for m in mv["measures"]}

    def expand(text: str) -> str:
        return re.sub(r"MEASURE\(`([^`]+)`\)", lambda m: f"({expand(measures[m.group(1)])})", text)

    # a dimension that is just a facts column of the same name (Period, Region, Source) is already there
    dims = ", ".join(f"{d['expr']} AS `{d['name']}`" for d in mv["dimensions"] if d["name"].lower() != d["expr"])
    return expand(sql.replace(f"FROM {serving}.mv_ai_roi", f"FROM (SELECT *, {dims} FROM {serving}.ai_roi_facts) mv"))


def near(a, b) -> bool:
    return abs(float(a) - float(b)) <= 1.0          # the example rounds to whole dollars


def widget_sql(q: dict, industry: str) -> str:
    fields = ", ".join(f"{f['expression']} AS `{f['name']}`" for f in q["fields"])
    sql = f"SELECT {fields} FROM office_of_cfo.{industry}_serving.mv_ai_roi GROUP BY ALL"
    if q.get("orders"):
        sql += " ORDER BY " + ", ".join(f"{o['expression']} {o['direction']}" for o in q["orders"])
    return sql


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_every_genie_example_runs(monkeypatch, mv, builders, industry):
    from server.tests.ai_roi_local import install
    wh = install(monkeypatch, industry)
    genie, _ = builders
    for question, sql, _ in genie.example_sql(industry):
        rows = wh.query(emulate(sql, industry, mv))
        assert rows, (industry, question)


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_every_dashboard_query_runs(monkeypatch, mv, builders, industry):
    from server.tests.ai_roi_local import install
    wh = install(monkeypatch, industry)
    _, aibi = builders
    for item in aibi.build_dashboard(industry)["pages"][0]["layout"]:
        for q in item["widget"].get("queries", []):
            rows = wh.query(emulate(widget_sql(q["query"], industry), industry, mv))
            assert rows, (industry, item["widget"]["name"])
            names = [f["name"] for f in q["query"]["fields"]]
            assert all(set(r) == set(names) for r in rows)


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_genie_headline_agrees_with_the_app(monkeypatch, mv, builders, industry):
    """'What is our AI return year to date?' gives the Overview's YTD figures."""
    from server.ai_roi import service
    from server.tests.ai_roi_local import install
    wh = install(monkeypatch, industry)
    genie, _ = builders
    sql = genie.example_sql(industry)[0][1]
    got = wh.query(emulate(sql, industry, mv))[0]
    app = service.summary(window="ytd")
    assert app["selection"]["window"] == "ytd"
    assert near(got["token_spend_usd"], app["token_spend"]["value"])
    assert near(got["realised_benefits_usd"], app["benefits"]["realised"])      # approved claims only
    assert near(got["ai_spend_all_in_usd"], app["ai_opex"] + app["ai_capex"])
    if app["net_ai_return"]["value"] is None:
        assert got["net_ai_return_usd"] is None
    else:
        assert near(got["net_ai_return_usd"], app["net_ai_return"]["value"])
    assert abs(float(got["return_on_token_spend"]) - app["rotu"]["value"]) < 0.001


def test_links_appear_only_after_cutover(monkeypatch):
    """Before cutover the Genie space and dashboard still answer on v1: the module shows no links."""
    pytest.importorskip("duckdb")
    from server.ai_roi import service
    from server.tests.ai_roi_local import install
    wh = install(monkeypatch, "fsi")
    monkeypatch.setenv("AI_ROI_GENIE_URL_FSI", "https://w/genie/rooms/fsi")
    monkeypatch.setenv("AI_ROI_DASHBOARD_URL_FSI", "https://w/dashboards/fsi")
    assert service.selection_options()["links"] is None
    marker = "office_of_cfo.fsi_serving.ai_roi_release"
    wh.con.execute(f"CREATE TABLE {marker} AS SELECT now() AS released_at, 'abc' AS git_sha")
    try:
        assert service.selection_options()["links"] is None              # the answer is kept for a while
        install(monkeypatch, "fsi")                                        # ... and forgotten between tests
        assert service.selection_options()["links"] == {"genie": "https://w/genie/rooms/fsi",
                                                         "dashboard": "https://w/dashboards/fsi"}
        monkeypatch.delenv("AI_ROI_GENIE_URL_FSI")
        monkeypatch.delenv("AI_ROI_DASHBOARD_URL_FSI")
        monkeypatch.setattr(service, "AI_ROI_GENIE_URL", None)
        monkeypatch.setattr(service, "AI_ROI_DASHBOARD_URL", None)
        assert service.selection_options()["links"] is None              # released, but nothing configured
    finally:
        wh.con.execute(f"DROP TABLE {marker}")


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_the_metric_view_says_not_yet_reviewed_where_nothing_is_approved(monkeypatch, mv, industry):
    """Claims pending and none approved: n/a, not -100% (the app's rule, mirrored for Genie and the dashboards)."""
    from server.tests.ai_roi_local import install
    wh = install(monkeypatch, industry)
    sql = f"""SELECT `Period`, `Project`, MEASURE(`Realised Benefits`) AS approved, MEASURE(`Realised Benefits Pending`) AS pending,
                     MEASURE(`Return on Tokens Used`) AS rotu, MEASURE(`Net AI Return`) AS net,
                     MEASURE(`Token Spend`) AS spend
              FROM office_of_cfo.{industry}_serving.mv_ai_roi GROUP BY ALL"""
    rows = wh.query(emulate(sql, industry, mv))
    waiting = [r for r in rows if float(r["approved"] or 0) == 0 and float(r["pending"] or 0) > 0
               and float(r["spend"] or 0) >= 1000]
    if not waiting:
        pytest.skip("no project with claims pending and none approved in this industry's demo data")
    assert all(r["rotu"] is None and r["net"] is None for r in waiting)
    assert any(r["rotu"] is not None for r in rows)                   # the rule is not blanket
