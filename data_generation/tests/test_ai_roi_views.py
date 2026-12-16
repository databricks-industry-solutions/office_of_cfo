"""ai_roi_facts (run locally in DuckDB) and the mv_ai_roi YAML."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
import yaml

DATA_GENERATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA_GENERATION))

from ai_roi.portable.render import render_facts_view, render_metric_view, token_ledger_query  # noqa: E402

LANDING = DATA_GENERATION / "output" / "landing"
FACT_COLUMNS = ["fact_kind", "period", "business_unit_id", "business_unit_name", "region", "legal_entity_id",
                "legal_entity_name", "business_line", "project_code", "project_name", "source", "method",
                "bu_assigned", "account_code", "benefit_type", "benefit_subtype", "benefit_counts",
                "evidence_level", "validation_status", "scenario", "capex_opex", "cost_category",
                "budget_row_kind", "flagged", "prior_period_correction", "shared_project_cost",
                "project_has_cost", "forecast", "target_ratio", "model", "provider", "tokens", "amount_usd"]


@pytest.fixture(scope="module")
def facts():
    duckdb = pytest.importorskip("duckdb")
    sqlglot = pytest.importorskip("sqlglot")
    from ai_roi.demo.gl import gl_aggregates_from_parquet
    from ai_roi.seed import build_frames
    from ai_roi.settings import load_settings
    from ai_roi.writer import to_arrow
    from industry_profiles import profile

    s, bl = load_settings(), profile("fsi")["business_line"]          # fsi: has losses avoided
    frames = build_frames("fsi", gl_aggregates_from_parquet(), s, bl)
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.execute("CREATE MACRO current_timezone() AS current_setting('TimeZone')")   # Databricks builtin
    for name, df in frames.items():
        con.register(f"{name}_a", to_arrow(name, df))
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM {name}_a")
    con.execute(f"CREATE TABLE dim_org AS SELECT * FROM read_parquet('{LANDING / 'dim_org.parquet'}')")
    q = token_ledger_query(sources={k: f"sys_{k}" for k in ("ai_gateway_usage", "billing_usage", "list_prices",
                                                            "external_model_spend")},
                           project_table="ai_roi_project", org_table="dim_org", pt_endpoint_ids=None,
                           business_line_map=bl,
                           grouping_tag_key=s.grouping_tag_key, price_multiplier=dict(s.price_multiplier),
                           open_period="2026-06")
    con.execute("CREATE TABLE ai_roi_token_ledger AS " + sqlglot.transpile(q, read="databricks", write="duckdb")[0])
    # the facts read the claims view, which adds the period a claim counts in; here every claim counts in its own
    con.execute("CREATE VIEW ai_roi_claims_counted AS SELECT *, period AS counted_period FROM ai_roi_benefits")
    view = render_facts_view(target="ai_roi_facts", token_ledger="ai_roi_token_ledger",
                             token_budget="ai_roi_token_budget", benefits="ai_roi_claims_counted",
                             project_cost="ai_roi_project_cost", project_table="ai_roi_project", dim_org="dim_org",
                             targets="ai_roi_targets")
    assert view.startswith("CREATE OR REPLACE VIEW ai_roi_facts AS")
    con.execute(sqlglot.transpile(view, read="databricks", write="duckdb")[0])
    return con.execute("SELECT * FROM ai_roi_facts").df(), frames


def test_columns(facts):
    df, _ = facts
    assert list(df.columns) == FACT_COLUMNS


def test_model_and_maker_are_on_token_facts_only(facts):
    df, _ = facts
    tok = df[df.fact_kind == "token"]
    assert tok.model.notna().all() and tok.provider.notna().all()      # the demo's PT always has traffic
    assert df[df.fact_kind != "token"][["model", "provider"]].isna().all().all()


def test_each_fact_ties_to_its_table(facts):
    df, frames = facts
    amt = df.assign(a=df.amount_usd.astype(float)).groupby("fact_kind").a.sum()
    for kind, table, col in (("token", "ai_roi_truth_ledger", "amount_usd"),
                             ("budget", "ai_roi_token_budget", "budget_usd"),
                             ("benefit", "ai_roi_benefits", "benefit_amount"),
                             ("project_cost", "ai_roi_project_cost", "amount_usd")):
        assert abs(amt[kind] - float(frames[table][col].astype(float).sum())) < 1.0, kind
    assert len(df) == sum(len(frames[t]) for t in ("ai_roi_token_budget", "ai_roi_benefits",
                                                   "ai_roi_project_cost")) + (df.fact_kind == "token").sum()


def test_benefit_counts_and_org_join(facts):
    df, _ = facts
    b = df[df.fact_kind == "benefit"]
    assert b.benefit_counts.notna().all()                  # never NULL: `NOT benefit_counts` must work
    context = (b.validation_status == "rejected") | (b.benefit_subtype == "time_saved") \
        | (b.benefit_type == "losses_avoided")
    assert (b.benefit_type == "losses_avoided").any()
    assert (b[context].benefit_counts == False).all()      # noqa: E712
    assert b[(b.benefit_type == "revenue_uplift") & (b.validation_status != "rejected")].benefit_counts.all()
    assert df.region.notna().all() and df.business_unit_name.notna().all()
    assert set(df[df.fact_kind != "token"].source.dropna()) == set()


def test_forecast_marks_the_months_after_the_open_period(facts):
    df, _ = facts
    assert df.period[df.fact_kind == "token"].max() == "2026-06"
    assert (df.forecast == (df.period > "2026-06")).all()
    assert set(df[df.forecast].fact_kind) <= {"budget", "benefit", "project_cost"}
    assert set(df[df.forecast & (df.fact_kind == "benefit")].scenario) == {"plan"}


def test_project_has_cost_follows_the_register(facts):
    df, frames = facts
    reg = frames["ai_roi_project"].set_index("project_code").has_project_cost
    t = df[(df.fact_kind == "token") & df.project_code.notna()]
    assert (t.project_has_cost == t.project_code.map(reg)).all()
    assert not df[df.project_code.isna()].project_has_cost.any()


def test_every_row_carries_its_target_project_then_unit_then_default(facts):
    df, frames = facts
    t = frames["ai_roi_targets"]
    units = dict(t[t.target_level == "business_unit"][["target_key", "target_ratio"]].values)
    projects = dict(t[t.target_level == "project"][["target_key", "target_ratio"]].values)
    default = float(t[t.target_level == "default"].target_ratio.iloc[0])
    expect = df.apply(lambda r: projects.get(r.project_code, units.get(r.business_unit_id, default)), axis=1)
    assert df.target_ratio.notna().all() and (df.target_ratio == expect).all()
    assert (df.project_code.isin(projects) & (df.target_ratio != df.business_unit_id.map(units))).any()


# --- metric view ------------------------------------------------------------------------------
def _yaml():
    sql = render_metric_view(target="c.s.mv_ai_roi", facts="c.s.ai_roi_facts")
    assert sql.startswith("CREATE OR REPLACE VIEW c.s.mv_ai_roi\nWITH METRICS\nLANGUAGE YAML\nAS $$")
    return yaml.safe_load(sql.split("$$")[1])


def test_metric_view_yaml_parses_and_reads_the_facts_view():
    mv = _yaml()
    assert mv["version"] == 1.1 and mv["source"] == "c.s.ai_roi_facts"
    names = [m["name"] for m in mv["measures"]] + [d["name"] for d in mv["dimensions"]]
    assert len(names) == len(set(names))


def test_metric_view_has_the_planned_measures():
    names = {m["name"] for m in _yaml()["measures"]}
    assert {"Token Spend", "PT Spend", "Pay-per-token Spend", "Unallocated Spend", "No-project Spend",
            "Token Budget", "Realised Benefits", "Realised Benefits Floor", "Realised Benefits Pending",
            "Flagged Benefits", "Planned Benefits", "Token Budget To Date", "Planned Benefits To Date", "AI OpEx",
            "AI CapEx", "Project Cost Coverage", "Return on Tokens Used", "Return on Tokens Used Floor",
            "Net AI Return", "Target Benefits", "Target Return on Tokens Used"} <= names
    assert not {n for n in names if "Validated" in n}           # the headline is the approved figure


def test_metric_view_names_only_facts_columns():
    mv = _yaml()
    measures = {m["name"] for m in mv["measures"]}
    sql_words = {"SUM", "FILTER", "WHERE", "AND", "OR", "NOT", "IN", "IS", "NULL", "NULLIF", "MEASURE",
                 "COALESCE", "CASE", "WHEN", "THEN", "END", "TO_DATE", "CONCAT"}
    for item in mv["dimensions"] + mv["measures"]:
        expr = re.sub(r"`[^`]+`|'[^']*'", "", item["expr"])
        for word in re.findall(r"[A-Za-z_]+", expr):
            assert word.upper() in sql_words or word in FACT_COLUMNS, (item["name"], word)
        for ref in re.findall(r"MEASURE\(`([^`]+)`\)", item["expr"]):
            assert ref in measures


def test_metric_view_applies_the_spec_na_rules():
    measures = {m["name"]: m["expr"] for m in _yaml()["measures"]}
    for name in ("Return on Tokens Used", "Return on Tokens Used Floor"):
        assert measures[name].startswith("CASE WHEN MEASURE(`Token Spend`) >= 1000.0"), name   # also n/a if < 0
    assert measures["Net AI Return"].startswith("CASE WHEN MEASURE(`Project Cost Coverage`) >= 0.5")
    for name in ("Realised Benefits", "Realised Benefits Floor", "Realised Benefits Pending"):
        assert "AND NOT flagged" in measures[name] and measures[name].startswith("COALESCE("), name
    for name in ("Realised Benefits", "Realised Benefits Floor"):      # only approved claims count
        assert "validation_status = 'validated'" in measures[name], name
    assert "validation_status = 'pending'" in measures["Realised Benefits Pending"]
    custom = render_metric_view(target="c.s.mv_ai_roi", facts="c.s.ai_roi_facts", materiality_usd=250,
                                coverage_threshold=0.8)
    assert ">= 250.0" in custom and ">= 0.8" in custom


def test_headline_split_adds_up(facts):
    """Realised = validated + pending (rejected never counts); flagged sits apart."""
    df, _ = facts
    b = df[(df.fact_kind == "benefit") & (df.scenario == "realised") & df.benefit_counts]
    amt = b.amount_usd.astype(float)
    headline = amt[~b.flagged].sum()
    split = amt[~b.flagged & (b.validation_status == "validated")].sum() + \
        amt[~b.flagged & (b.validation_status == "pending")].sum()
    assert abs(headline - split) < 0.01 and amt[b.flagged].sum() > 0


def test_project_cost_is_never_unallocated_and_shared_cost_is_marked(facts):
    df, frames = facts
    pc = df[df.fact_kind == "project_cost"]
    assert pc.bu_assigned.isna().all()                          # a NOT bu_assigned filter can't pick it up
    assert pc.shared_project_cost.sum() == frames["ai_roi_project_cost"].is_shared.sum() > 0
    tok = df[df.fact_kind == "token"]
    late = frames["ai_roi_truth_ledger"]
    assert tok.prior_period_correction.sum() == (late.usage_period != late.period).sum() > 0
