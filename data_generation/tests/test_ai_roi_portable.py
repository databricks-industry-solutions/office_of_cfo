"""Portable token-ledger SQL: rendering, portability, and (locally, via DuckDB) equality with the truth ledger."""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

DATA_GENERATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA_GENERATION))

from ai_roi.portable.render import render_token_ledger, token_ledger_query  # noqa: E402
from ai_roi.settings import load_settings  # noqa: E402
from industry_profiles import profile  # noqa: E402

OPEN_PERIOD = "2026-06"
LANDING = DATA_GENERATION / "output" / "landing"
KEYS = ["period", "business_unit_id", "business_line", "project_code", "account_code", "source"]


def _args(industry: str, **over):
    s = load_settings()
    raw, serving = f"office_of_cfo.{industry}_raw", f"office_of_cfo.{industry}_serving"
    args = dict(
        target=f"{serving}.ai_roi_token_ledger",
        sources=dict(s.render_sources(raw)),
        project_table=f"{serving}.ai_roi_project",
        org_table=f"office_of_cfo.{industry}_close.dim_org",
        pt_endpoint_ids=None,
        business_line_map=profile(industry)["business_line"],
        grouping_tag_key=s.grouping_tag_key,
        price_multiplier=dict(s.price_multiplier),
        open_period=OPEN_PERIOD,
    )
    args.update(over)
    return args


def _sql(industry: str, **over) -> str:
    return "\n".join(render_token_ledger(**_args(industry, **over)))


def _query(industry: str, **over) -> str:
    args = _args(industry, **over)
    args.pop("target")
    return token_ledger_query(**args)


def _cte(sql: str, name: str) -> str:
    m = re.search(rf"\b{name} AS \((.*?)\n\),?\n", sql, re.S)
    assert m, name
    return m.group(1)


def _strip_names(sql: str) -> str:
    sql = re.sub(r"office_of_cfo\.\w+\.", "", sql)
    return re.sub(r"CASE line .*? ELSE line END|\bline AS business_line", "LINE", sql)


def test_render_uses_given_tables_only():
    sql = _sql("software")
    assert "system." not in sql
    assert "office_of_cfo.software_raw.sys_billing_usage" in sql
    assert "price_start_time" in sql and "price_end_time" in sql
    assert "'project_code'" in sql
    create, insert = render_token_ledger(**_args("software"))
    assert create.startswith("CREATE OR REPLACE TABLE office_of_cfo.software_serving.ai_roi_token_ledger (")
    assert "`amount_usd` DECIMAL(18,2) NOT NULL" in create                    # the pinned contract
    assert insert.startswith("INSERT OVERWRITE office_of_cfo.software_serving.ai_roi_token_ledger BY NAME "
                             "SELECT `period`, `usage_period`,")


def test_a_live_table_with_the_contract_columns_is_overwritten_in_one_statement():
    from ai_roi.schemas import signature
    stmts = render_token_ledger(**_args("software"), live=signature("ai_roi_token_ledger"))
    assert len(stmts) == 1 and stmts[0].startswith("INSERT OVERWRITE ")
    drifted = signature("ai_roi_token_ledger")[:-1]
    assert render_token_ledger(**_args("software"), live=drifted)[0].startswith("CREATE OR REPLACE TABLE")


def test_render_against_system_tables_for_customers():
    sql = _sql("software", sources={
        "ai_gateway_usage": "system.ai_gateway.usage",
        "billing_usage": "system.billing.usage",
        "list_prices": "system.billing.list_prices",
        "external_model_spend": "system.ai_gateway.external_model_spend"})
    assert "system.billing.usage" in sql and "sys_billing_usage" not in sql


def test_render_is_identical_shape_across_industries():
    assert _strip_names(_sql("consumer")) == \
           _strip_names(_sql("energy"))


def test_render_parses_as_databricks_sql():
    sqlglot = pytest.importorskip("sqlglot")
    for stmt in render_token_ledger(**_args("software")):
        sqlglot.parse_one(stmt, read="databricks")


def test_pt_is_identified_by_the_billing_flag_and_hosted_excludes_it():
    sql = _sql("software")
    assert "offering_type = 'PROVISIONED_THROUGHPUT'" in _cte(sql, "billing")
    assert "WHERE is_pt" in _cte(sql, "pt_cost")
    assert "NOT is_pt" in _cte(sql, "hosted")


def test_pt_override_ids_are_rendered_when_given():
    sql = _sql("software", pt_endpoint_ids=["ep-123"])
    assert "IN ('ep-123')" in _cte(sql, "billing")
    assert "endpoint_id IN" not in _cte(_sql("software"), "billing")


def test_relabel_and_multipliers_are_rendered():
    sql = _sql("energy", price_multiplier={"hosted": 0.8, "pt": 0.9, "external": 1.0})
    assert "WHEN 'Products' THEN 'Energy Supply'" in sql
    assert "* 0.8 AS cost" in sql and "* 0.9 AS cost" in sql
    assert "line AS business_line" in _sql("software")      # empty map: no CASE


def test_unsafe_names_are_rejected():
    with pytest.raises(ValueError):
        _sql("software", target="x; DROP TABLE y")
    with pytest.raises(ValueError):
        _sql("software", open_period="2026-6")
    assert "'it\\'s'" in _sql("software", grouping_tag_key="it's")


def test_portable_never_imports_demo_code():
    for f in (DATA_GENERATION / "ai_roi" / "portable").rglob("*.py"):
        tree = ast.parse(f.read_text())
        names = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        assert not any("demo" in m or "industry_profiles" in m or "seed_industries" in m for m in names), f


# --- execution: the rendered SQL, transpiled to DuckDB, reproduces the truth ledger -------------
def _run_locally(industry: str, tz: str = "UTC"):
    duckdb = pytest.importorskip("duckdb")
    sqlglot = pytest.importorskip("sqlglot")
    from ai_roi.demo.gl import gl_aggregates_from_parquet
    from ai_roi.demo.registers import build_project_register
    from ai_roi.demo.system_tables import build_system_tables
    from ai_roi.writer import to_arrow

    gl = gl_aggregates_from_parquet()
    frames = build_system_tables(industry, gl)
    frames["ai_roi_project"] = build_project_register(industry)
    con = duckdb.connect()
    con.execute(f"SET TimeZone = '{tz}'")      # months must come out UTC whatever the session zone
    con.execute("CREATE MACRO current_timezone() AS current_setting('TimeZone')")   # Databricks builtin
    for name, df in frames.items():
        con.register(f"{name}_arrow", to_arrow(name, df))
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM {name}_arrow")
    con.execute(f"CREATE TABLE dim_org AS SELECT * FROM read_parquet('{LANDING / 'dim_org.parquet'}')")
    bl = profile(industry)["business_line"]
    query = _query(industry, sources={k: f"sys_{k}" for k in ("ai_gateway_usage", "billing_usage",
                                                             "list_prices", "external_model_spend")},
                   project_table="ai_roi_project", org_table="dim_org",
                   business_lines=sorted({bl.get(x, x) for x in gl.business_line}))
    con.execute("CREATE TABLE ai_roi_token_ledger AS "
                + sqlglot.transpile(query, read="databricks", write="duckdb")[0])
    got = con.execute("SELECT * FROM ai_roi_token_ledger").df()
    return got, frames["ai_roi_truth_ledger"]


@pytest.mark.parametrize("industry, tz", [("consumer", "UTC"), ("software", "UTC"), ("fsi", "UTC"),
                                          ("energy", "Asia/Tokyo"), ("capmarkets", "America/New_York")])
def test_sql_reproduces_the_truth_ledger(industry, tz):
    got, truth = _run_locally(industry, tz)
    assert list(got.columns) == list(truth.columns)
    full = [c for c in truth.columns if c not in ("tokens", "amount_usd")]

    def cells(df, keys):
        return df.assign(amount_usd=df.amount_usd.astype(float)).groupby(keys, dropna=False).amount_usd.sum()

    a, b = cells(got, KEYS), cells(truth, KEYS)
    assert set(a.index) == set(b.index)
    assert (a - b.reindex(a.index)).abs().max() < 0.01 * 30          # rounding per finer row, at most
    total_got, total_truth = float(got.amount_usd.astype(float).sum()), float(truth.amount_usd.astype(float).sum())
    assert abs(total_got - total_truth) < 1.0
    # finer grain: same rows, method and service included
    fa, fb = cells(got, full), cells(truth, full)
    assert set(fa.index) == set(fb.index)
    assert (fa - fb.reindex(fa.index)).abs().max() < 0.011
    tok = (got.groupby(full, dropna=False).tokens.sum(min_count=1)
           .compare(truth.groupby(full, dropna=False).tokens.sum(min_count=1)))
    assert tok.empty, tok.head()
