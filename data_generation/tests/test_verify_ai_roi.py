"""verify_ai_roi: every check is a read-only statement that parses, for every industry."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

DATA_GENERATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA_GENERATION))

from industry_profiles import INDUSTRIES  # noqa: E402
from verify_ai_roi import READ_ONLY, checks, null_safe  # noqa: E402

LEGACY_CATALOG = "blau"  # the team's old single-industry catalog, which writer.py refuses


@pytest.mark.parametrize("industry", INDUSTRIES)
def test_checks_are_read_only_and_parse(industry):
    sqlglot = pytest.importorskip("sqlglot")
    found = checks(industry, "2026-10-21T08:00:00Z")
    assert len(found) >= 17
    for name, sql, expect in found:
        assert READ_ONLY.match(sql), name
        assert expect in ("zero", "positive")
        assert f"{LEGACY_CATALOG}." not in sql
        assert f"office_of_cfo.{industry}_" in sql or f"'{industry}_raw'" in sql, name
        sqlglot.parse_one(sql, read="databricks")


def test_isolation_check_only_with_since():
    names = [n for n, _, _ in checks("energy", None)]
    assert not any("since" in n for n in names)


def test_isolation_check_watches_v1_objects_with_the_module_prefix():
    sql = next(q for n, q, _ in checks("software", "2026-10-21T08:00:00Z") if "since" in n)
    assert "'ai_roi_metric_registry'" in sql and "'fact_ai_daily'" in sql


def test_null_safe_join_matches_null_keys():
    assert null_safe("period, project_code") == "a.period <=> b.period AND a.project_code <=> b.project_code"


# --- the checks, executed (DuckDB) against a locally built industry ----------------------------
IND = "software"
RAW, SERVING, CLOSE = (f"office_of_cfo.{IND}_{k}" for k in ("raw", "serving", "close"))
LANDING = DATA_GENERATION / "output" / "landing"


@pytest.fixture(scope="module")
def local():
    duckdb = pytest.importorskip("duckdb")
    sqlglot = pytest.importorskip("sqlglot")
    from ai_roi.demo.gl import gl_aggregates_from_parquet
    import re
    from ai_roi.portable.render import (proposed_journals_query, render_claims_view, render_facts_view,
                                        token_ledger_query)
    from ai_roi.schemas import ddl
    from ai_roi.seed import RAW_FRAMES, build_frames
    from ai_roi.settings import load_settings
    from ai_roi.writer import to_arrow
    from industry_profiles import profile

    s, bl, gl = load_settings(), profile(IND)["business_line"], gl_aggregates_from_parquet()
    frames = build_frames(IND, gl, s, bl)
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.execute("CREATE MACRO current_timezone() AS current_setting('TimeZone')")   # Databricks builtin
    con.execute("ATTACH ':memory:' AS office_of_cfo")
    for schema in (RAW, SERVING, CLOSE):
        con.execute(f"CREATE SCHEMA {schema}")
    for name, df in frames.items():
        con.register(f"{name}_a", to_arrow(name, df))
        con.execute(f"CREATE TABLE {RAW if name in RAW_FRAMES else SERVING}.{name} AS SELECT * FROM {name}_a")
    for name in ("dim_org", "chart_of_accounts"):
        con.execute(f"CREATE TABLE {CLOSE}.{name} AS SELECT * FROM read_parquet('{LANDING / name}.parquet')")

    def duck(sql: str) -> str:
        return sqlglot.transpile(sql, read="databricks", write="duckdb")[0]
    ledger = token_ledger_query(sources=dict(s.render_sources(RAW)), project_table=f"{SERVING}.ai_roi_project",
                                org_table=f"{CLOSE}.dim_org", pt_endpoint_ids=None, business_line_map=bl,
                                grouping_tag_key=s.grouping_tag_key, price_multiplier=dict(s.price_multiplier),
                                open_period="2026-06", business_lines=sorted({bl.get(x, x) for x in gl.business_line}))
    con.execute(f"CREATE TABLE {SERVING}.ai_roi_token_ledger AS " + duck(ledger))
    journals = proposed_journals_query(ledger_table=f"{SERVING}.ai_roi_token_ledger",
                                       coa_table=f"{CLOSE}.chart_of_accounts", open_period="2026-06")
    con.execute(f"CREATE TABLE {SERVING}.ai_roi_proposed_journals AS " + duck(journals))
    con.register("gl_a", gl)
    con.execute(f"CREATE TABLE {CLOSE}.gl_journal_entries AS SELECT *, 'D' AS dr_cr FROM gl_a")
    for table in ("ai_roi_benefit_decisions", "ai_roi_submitted_benefits"):          # DuckDB: no comments
        con.execute(duck(re.sub(r" COMMENT '(?:[^'\\]|\\.)*'", "", ddl(table, f"{SERVING}.{table}"))))
    con.execute(duck(render_claims_view(
        target=f"{SERVING}.ai_roi_claims", benefits=f"{SERVING}.ai_roi_benefits",
        submitted=f"{SERVING}.ai_roi_submitted_benefits", decisions=f"{SERVING}.ai_roi_benefit_decisions",
        gl=f"{CLOSE}.gl_journal_entries", token_ledger=f"{SERVING}.ai_roi_token_ledger",
        project_table=f"{SERVING}.ai_roi_project")))
    con.execute(duck(render_facts_view(
        target=f"{SERVING}.ai_roi_facts", token_ledger=f"{SERVING}.ai_roi_token_ledger",
        token_budget=f"{SERVING}.ai_roi_token_budget", benefits=f"{SERVING}.ai_roi_claims",
        project_cost=f"{SERVING}.ai_roi_project_cost", project_table=f"{SERVING}.ai_roi_project",
        dim_org=f"{CLOSE}.dim_org", targets=f"{SERVING}.ai_roi_targets")))
    return con, duck


def _value(local, name: str) -> float:
    con, duck = local
    sql = next(q for n, q, _ in checks(IND, None) if n == name)
    return float(con.execute(duck(sql)).fetchone()[0] or 0)


def test_every_check_passes_on_a_correct_build(local):
    for name, _, expect in checks(IND, None):
        v = _value(local, name)
        assert (v == 0) if expect == "zero" else (v > 0), (name, v)


@pytest.mark.parametrize("name, damage", [
    ("ledger cells off the truth ledger",
     f"UPDATE {SERVING}.ai_roi_token_ledger SET amount_usd = amount_usd + 1 WHERE period = '2026-03'"),
    ("unbalanced journals", f"UPDATE {SERVING}.ai_roi_proposed_journals SET amount = amount + 1 WHERE je_line = 1"),
    ("unallocated token spend outside BU-900",
     f"UPDATE {SERVING}.ai_roi_token_ledger SET business_unit_id = 'BU-100' WHERE NOT bu_assigned"),
    ("token rows without a model or maker (other than PT with no traffic)",
     f"UPDATE {SERVING}.ai_roi_token_ledger SET provider = NULL WHERE source = 'external'"),
    ("services x months whose ledger total differs from billed cost",
     f"DELETE FROM {SERVING}.ai_roi_token_ledger WHERE source = 'external' AND period = '2026-01'"),
    ("model-serving DBU rows with no list price",
     f"UPDATE {RAW}.sys_billing_usage SET sku_name = 'NEW_SKU' WHERE usage_date = DATE '2026-03-03'"),
    ("services x months whose ledger total differs from billed cost",
     f"UPDATE {SERVING}.ai_roi_settings SET value = '0.9' WHERE key = 'price_multiplier.hosted'"),
    ("facts view: benefit facts off ai_roi_claims",              # a fan-out join in the view
     f"INSERT INTO {CLOSE}.dim_org SELECT * FROM {CLOSE}.dim_org WHERE business_unit_id = 'BU-200'"),
    ("journal ids that are not unique per line",
     f"UPDATE {SERVING}.ai_roi_proposed_journals SET je_line = 1"),
])
def test_each_check_catches_its_failure(local, name, damage):
    con, _ = local
    assert _value(local, name) == 0
    con.execute("BEGIN")
    try:
        con.execute(damage)
        assert _value(local, name) > 0, name
    finally:
        con.execute("ROLLBACK")
