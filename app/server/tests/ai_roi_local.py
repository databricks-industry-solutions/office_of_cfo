"""A local stand-in for the warehouse: one industry's AI ROI v2 tables in DuckDB.

Built with layer 1's own code (``data_generation/ai_roi``): the seed's frames, the rendered
ledger / journals / facts SQL, plus ``dim_org``, ``chart_of_accounts``, the GL's business
lines and an ``income_statement`` with every line the real view has (revenue, cogs, opex,
interest, tax), all from the landing parquet relabelled as the seed's copy is. ``LocalWarehouse.query`` takes Databricks SQL, transpiles it with sqlglot
and returns rows as the statement API does: every value a string (or None).

Test-only; needs pandas, pyarrow, numpy, duckdb and sqlglot (callers ``importorskip``).
"""
from __future__ import annotations

import functools
import pathlib
import re
import sys
from datetime import date, datetime
from decimal import Decimal

DATA_GENERATION = pathlib.Path(__file__).resolve().parents[3] / "data_generation"
LANDING = DATA_GENERATION / "output" / "landing"
CATALOG = "office_of_cfo"


def _dg():
    if str(DATA_GENERATION) not in sys.path:
        sys.path.insert(0, str(DATA_GENERATION))


def _text(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, float) and v != v:          # NaN from pandas
        return None
    if isinstance(v, Decimal):
        return format(v, "f")
    return str(v)


class LocalWarehouse:
    def __init__(self, industry: str):
        import duckdb
        import sqlglot
        _dg()
        from ai_roi.demo.gl import gl_aggregates_from_parquet
        from ai_roi.portable.render import (proposed_journals_query, render_claims_view, render_facts_view,
                                            token_ledger_query)
        from ai_roi.schemas import ddl
        from ai_roi.seed import RAW_FRAMES, build_frames
        from ai_roi.settings import load_settings
        from ai_roi.writer import to_arrow
        from industry_profiles import profile

        self.industry, self._sqlglot, self.statements = industry, sqlglot, []
        raw, serving, close = (f"{CATALOG}.{industry}_{k}" for k in ("raw", "serving", "close"))
        s, bl = load_settings(), profile(industry)["business_line"]
        gl = gl_aggregates_from_parquet()
        gl = gl.assign(business_line=gl.business_line.map(lambda x: bl.get(x, x)))     # the seed's relabelled copy
        self.frames = build_frames(industry, gl, s, bl, seeded_at="2026-01-01T00:00:00Z")

        con = self.con = duckdb.connect()
        con.execute("SET GLOBAL TimeZone = 'UTC'")             # every cursor (one per query) sees it
        con.execute("CREATE MACRO current_timezone() AS current_setting('TimeZone')")   # Databricks builtin
        con.execute(f"ATTACH ':memory:' AS {CATALOG}")
        for schema in (raw, serving, close):
            con.execute(f"CREATE SCHEMA {schema}")
        for name, df in self.frames.items():
            con.register(f"{name}_a", to_arrow(name, df))
            con.execute(f"CREATE TABLE {raw if name in RAW_FRAMES else serving}.{name} AS SELECT * FROM {name}_a")
        for name in ("dim_org", "chart_of_accounts"):
            con.execute(f"CREATE TABLE {close}.{name} AS SELECT * FROM read_parquet('{LANDING / name}.parquet')")
        con.register("gl_a", gl)
        # the aggregate as journal lines: signed amounts, all on the debit side (the views sum D - C)
        con.execute(f"CREATE TABLE {close}.gl_journal_entries AS SELECT *, 'D' AS dr_cr FROM gl_a")
        # as serving_views.sql: every line positive (credits - debits for revenue, else debits - credits)
        con.execute(f"""CREATE TABLE {serving}.income_statement AS
            SELECT g.period, g.business_unit_id, o.region, o.legal_entity_id, g.business_line,
                   CASE WHEN g.account_code IN ('40000', '41000') THEN 'revenue'
                        WHEN g.account_code = '50000' THEN 'cogs' WHEN g.account_code = '70000' THEN 'interest_income'
                        WHEN g.account_code = '71000' THEN 'interest_expense'
                        WHEN g.account_code = '80000' THEN 'tax_expense' ELSE 'opex' END AS line_id,
                   sum(CASE WHEN g.account_code IN ('40000', '41000', '70000') THEN -g.amount ELSE g.amount END)
                     AS amount
            FROM gl_a g JOIN {close}.dim_org o USING (business_unit_id)
            WHERE g.account_code >= '40000' GROUP BY ALL""")
        ledger = token_ledger_query(
            sources=dict(s.render_sources(raw)), project_table=f"{serving}.ai_roi_project",
            org_table=f"{close}.dim_org", pt_endpoint_ids=None, business_line_map=bl,
            grouping_tag_key=s.grouping_tag_key, price_multiplier=dict(s.price_multiplier),
            open_period="2026-06", business_lines=sorted(set(gl.business_line)), close_day=s.close_day)
        con.execute(f"CREATE TABLE {serving}.ai_roi_token_ledger AS " + self._duck(ledger))
        journals = proposed_journals_query(ledger_table=f"{serving}.ai_roi_token_ledger",
                                           coa_table=f"{close}.chart_of_accounts", open_period="2026-06")
        con.execute(f"CREATE TABLE {serving}.ai_roi_proposed_journals AS " + self._duck(journals))
        for table in ("ai_roi_benefit_decisions", "ai_roi_submitted_benefits"):        # DuckDB: no comments
            con.execute(self._duck(re.sub(r" COMMENT '(?:[^'\\]|\\.)*'", "", ddl(table, f"{serving}.{table}"))))
        con.execute(self._duck(render_claims_view(
            target=f"{serving}.ai_roi_claims", benefits=f"{serving}.ai_roi_benefits",
            submitted=f"{serving}.ai_roi_submitted_benefits", decisions=f"{serving}.ai_roi_benefit_decisions",
            gl=f"{close}.gl_journal_entries", token_ledger=f"{serving}.ai_roi_token_ledger",
            project_table=f"{serving}.ai_roi_project", open_period="2026-06", close_day=s.close_day)))
        con.execute(self._duck(render_facts_view(
            target=f"{serving}.ai_roi_facts", token_ledger=f"{serving}.ai_roi_token_ledger",
            token_budget=f"{serving}.ai_roi_token_budget", benefits=f"{serving}.ai_roi_claims",
            project_cost=f"{serving}.ai_roi_project_cost", project_table=f"{serving}.ai_roi_project",
            dim_org=f"{close}.dim_org", targets=f"{serving}.ai_roi_targets")))

    def _duck(self, sql: str) -> str:
        return self._sqlglot.transpile(sql, read="databricks", write="duckdb")[0]

    def query(self, sql: str, use_cache: bool = True) -> list[dict]:
        self.statements.append(sql)
        # a cursor per query: the dev API serves requests on several threads, and one shared
        # connection would hand one request another's result
        cur = self.con.cursor().execute(self._duck(sql))
        cols = [d[0] for d in cur.description]
        return [{c: _text(v) for c, v in zip(cols, row)} for row in cur.fetchall()]

    def drop(self, table: str) -> None:
        """Simulate an unseeded table (``table`` in the serving schema)."""
        kind = "VIEW" if table in ("ai_roi_facts", "ai_roi_claims") else "TABLE"
        self.con.execute(f"DROP {kind} IF EXISTS {CATALOG}.{self.industry}_serving.{table}")


@functools.lru_cache(maxsize=None)
def warehouse(industry: str) -> LocalWarehouse:
    return LocalWarehouse(industry)


def install(monkeypatch, industry: str) -> LocalWarehouse:
    """Point the v2 reads (and the active industry) at the local warehouse for one test."""
    from server.ai_roi import reads
    from server.config import set_current_industry
    wh = warehouse(industry)
    reads.forget_not_seeded()
    monkeypatch.setattr(reads, "query", wh.query)
    set_current_industry(industry)
    return wh
