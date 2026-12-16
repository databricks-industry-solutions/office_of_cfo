"""Contract tests for the reproducible AI/BI dashboard and Genie artifacts (v2, on ``mv_ai_roi``)."""
from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

from ai_roi.v1 import V1_METRIC_NAMES

ROOT = Path(__file__).resolve().parents[2]
INDUSTRIES = ("consumer", "software", "fsi", "energy", "capmarkets")


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


AIBI = _load("ai_roi_aibi_build", ROOT / "aibi/ai_roi/build.py")
GENIE = _load("ai_roi_genie_build", ROOT / "genie/ai_roi/build.py")
DIMS, MEASURES = GENIE.metric_view_names()


def _named_measures(text: str) -> set[str]:
    return set(re.findall(r"MEASURE\(`([^`]+)`\)", text))


def _widgets(dashboard: dict) -> dict:
    return {item["widget"]["name"]: item for item in dashboard["pages"][0]["layout"]}


def test_dashboard_contract_for_all_industries():
    required = {
        "kpi-ai-spend", "kpi-realised-benefits", "kpi-net-ai-return", "kpi-return-on-token-spend",
        "kpi-budget-variance", "kpi-plan-attainment", "kpi-measured-share", "kpi-awaiting-review",
        "filter-business-unit", "filter-region", "filter-project", "filter-month",
        "spend-by-month", "benefits-vs-plan", "token-spend-vs-budget", "benefits-by-type",
        "project-detail", "business-unit-detail",
    }
    for industry in INDUSTRIES:
        dashboard = AIBI.build_dashboard(industry)
        assert json.loads(json.dumps(dashboard)) == dashboard
        assert dashboard["datasets"][0]["asset_name"] == f"office_of_cfo.{industry}_serving.mv_ai_roi"
        widgets = _widgets(dashboard)
        assert required <= set(widgets)
        text = json.dumps(dashboard)
        assert _named_measures(text) <= set(MEASURES)
        assert not [n for n in V1_METRIC_NAMES if f"`{n}`" in text]
        # budget and plan are compared to date, never against forecast months
        for name in ("kpi-budget-variance", "kpi-plan-attainment"):
            assert "To Date" in json.dumps(widgets[name])
        # filters name metric-view dimensions; every grid row is full width
        for name in ("filter-business-unit", "filter-region", "filter-project", "filter-month"):
            assert widgets[name]["widget"]["queries"][0]["query"]["fields"][0]["name"] in DIMS
        rows: dict[int, int] = {}
        for item in widgets.values():
            rows[item["position"]["y"]] = rows.get(item["position"]["y"], 0) + item["position"]["width"]
        assert set(rows.values()) <= {6, 12} and sum(1 for v in rows.values() if v == 12) >= 4
        assert dashboard["uiSettings"]["theme"]["visualizationColors"][:3] == ["#3179C9", "#9DBDE8", "#6E5BC7"]


def test_dashboard_builder_is_reproducible():
    assert AIBI.build_dashboard("software") == AIBI.build_dashboard("software")


def test_genie_semantics_examples_and_benchmarks():
    for industry in INDUSTRIES:
        space = GENIE.build_space(industry)
        assert space == GENIE.build_space(industry)
        schema = f"office_of_cfo.{industry}_serving"
        sources = space["data_sources"]
        mv = sources["metric_views"][0]
        assert mv["identifier"] == f"{schema}.mv_ai_roi"
        # every dimension and measure is described, in name order (as the API expects)
        names = [c["column_name"] for c in mv["column_configs"]]
        assert names == sorted(DIMS + MEASURES)
        assert all(c["description"][0] for c in mv["column_configs"])
        table_ids = [t["identifier"] for t in sources["tables"]]
        assert table_ids == sorted(table_ids)
        assert {f"{schema}.{t}" for t in ("ai_roi_project", "ai_roi_benefits", "ai_roi_proposed_journals",
                                          "ai_roi_token_ledger", "ai_roi_settings")} == set(table_ids)
        text = "".join(space["instructions"]["text_instructions"][0]["content"]).lower()
        for phrase in ("measure()", "never to current_date()", "null means n/a", "to date",
                       "ai opex + ai capex", "return on token spend", "flagged", "finance has approved"):
            assert phrase in text, (industry, phrase)
        examples = space["instructions"]["example_question_sqls"]
        benchmarks = space["benchmarks"]["questions"]
        assert len(examples) >= 10 and len(benchmarks) == 2 * len(examples)
        on_mv = 0
        for example in examples:
            sql = "".join(example["sql"])
            assert schema in sql and "SELECT *" not in sql.upper() and "current_date" not in sql.lower()
            assert _named_measures(sql) <= set(MEASURES)
            assert not [n for n in V1_METRIC_NAMES if f"`{n}`" in sql]
            on_mv += "mv_ai_roi" in sql
        assert on_mv >= 8
        benchmark_sql = {"".join(answer["content"]) for item in benchmarks for answer in item["answer"]}
        assert benchmark_sql == {"".join(item["sql"]) for item in examples}


def test_example_sql_uses_safe_metric_view_join_shape():
    for industry in INDUSTRIES:
        for _, sql, _ in GENIE.example_sql(industry):
            normalized = " ".join(sql.split()).lower()
            if "mv_ai_roi" in normalized and " join " in normalized:
                assert normalized.startswith("with ")
                assert normalized.index("mv_ai_roi") < normalized.index(" join ")
                assert "group by all" in normalized[:normalized.index(" join ")]


def test_grouping_labels_follow_the_overlay():
    """A project is a desk in Capital Markets: the builders say what the app says."""
    ts = (ROOT / "app/frontend/src/lib/industries.ts").read_text()
    default = re.findall(r'groupingLabel: "(\w+)"', ts)[0]
    blocks = dict(re.findall(r"const (\w+): Overlay = \{(.*?)\n\};", ts, flags=re.DOTALL))
    for industry in INDUSTRIES:
        found = re.search(r'groupingLabel: "(\w+)"', blocks[industry.upper()])
        label = found.group(1) if found else default
        assert AIBI.GROUPING.get(industry, "Project") == label, industry
        assert GENIE.grouping(industry)[0] == label.lower(), industry


def test_asset_config_has_per_industry_env_contract():
    # The team's record of its spaces and dashboards (internal/, not published); an
    # install keeps its own in the bundle target's state.
    path = ROOT / "internal/ai_roi_assets.json"
    if not path.exists():
        pytest.skip("no team assets file (public copy)")
    config = json.loads(path.read_text())
    assert set(config["industries"]) == set(INDUSTRIES)
    assert config["warehouse_id"]
    for record in config["industries"].values():
        assert set(record) == {"dashboard_id", "dashboard_url", "genie_space_id", "genie_url"}
