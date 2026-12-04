"""Proposed accrual journals: rendered SQL run locally (DuckDB) on each industry's truth ledger."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

DATA_GENERATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA_GENERATION))

from ai_roi.portable.render import proposed_journals_query, render_proposed_journals  # noqa: E402
from ai_roi.schemas import AI_ROI_TABLES  # noqa: E402
from industry_profiles import INDUSTRIES, profile  # noqa: E402

OPEN_PERIOD = "2026-06"
CELL = ["period", "business_unit_id", "business_line", "account_code"]
CONTROL_ACCOUNTS = {"20000", "11000", "22000", "12000", "10100", "10200"}
COA = DATA_GENERATION / "output" / "landing" / "chart_of_accounts.parquet"


def _jargs(industry: str, **over):
    args = dict(target=f"office_of_cfo.{industry}_serving.ai_roi_proposed_journals",
                ledger_table=f"office_of_cfo.{industry}_serving.ai_roi_token_ledger",
                coa_table=f"office_of_cfo.{industry}_close.chart_of_accounts",
                open_period=OPEN_PERIOD)
    args.update(over)
    return args


def _next(period: str) -> str:
    return (pd.Period(period, "M") + 1).strftime("%Y-%m")


@pytest.fixture(scope="module")
def runs():
    duckdb = pytest.importorskip("duckdb")
    sqlglot = pytest.importorskip("sqlglot")
    from ai_roi.demo.gl import gl_aggregates_from_parquet
    from ai_roi.demo.system_tables import build_system_tables
    from ai_roi.writer import to_arrow

    gl, out = gl_aggregates_from_parquet(), {}
    for ind in INDUSTRIES:
        ledger = build_system_tables(ind, gl)["ai_roi_truth_ledger"]
        con = duckdb.connect()
        con.execute("SET TimeZone = 'UTC'")
        con.register("ledger_arrow", to_arrow("ai_roi_truth_ledger", ledger))
        con.execute("CREATE TABLE ledger AS SELECT * FROM ledger_arrow")
        con.execute(f"CREATE TABLE coa AS SELECT * FROM read_parquet('{COA}')")
        query = proposed_journals_query(ledger_table="ledger", coa_table="coa", open_period=OPEN_PERIOD)
        con.execute("CREATE TABLE journals AS " + sqlglot.transpile(query, read="databricks", write="duckdb")[0])
        j = con.execute("SELECT * FROM journals").df()
        out[ind] = (j.assign(amount=j.amount.astype(float)), ledger)
    return out


def test_render_parses_and_reads_only_ledger_and_coa():
    sqlglot = pytest.importorskip("sqlglot")
    a = _jargs("software")
    create, insert = render_proposed_journals(**a)
    assert create.startswith(f"CREATE OR REPLACE TABLE {a['target']} (")
    tree = sqlglot.parse_one(insert, read="databricks")
    ctes = {c.alias for c in tree.find_all(sqlglot.exp.CTE)}
    tables = {".".join(p for p in (t.catalog, t.db, t.name) if p) for t in tree.find_all(sqlglot.exp.Table)}
    assert tables - ctes - {a["target"]} == {a["ledger_table"], a["coa_table"]}


def test_contract_columns(runs):
    j, _ = runs["software"]
    assert list(j.columns) == [c.name for c in AI_ROI_TABLES["ai_roi_proposed_journals"]]
    assert j.account_id.notna().all()


def test_every_journal_balances(runs):
    for ind, (j, _) in runs.items():
        signed = j.dr_cr.map({"D": 1, "C": -1}) * j.amount
        assert (signed.groupby(j.je_id).sum().abs() < 0.005).all(), ind
        assert (j.groupby("je_id").size() == 2).all()


def test_accruals_tie_to_ledger_per_grain(runs):
    for ind, (j, ledger) in runs.items():
        acc = j[(j.journal_kind == "accrual") & (j.account_code != "21000")]
        got = (acc.dr_cr.map({"D": 1, "C": -1}) * acc.amount).groupby([acc[c] for c in CELL]).sum()
        want = ledger.assign(a=ledger.amount_usd.astype(float)).groupby(CELL).a.sum()
        want = want[want.abs() > 0]
        pd.testing.assert_series_equal(got.sort_index().round(2), want.sort_index().round(2),
                                       check_names=False)


def test_every_accrual_has_exactly_one_reversal_next_month(runs):
    for ind, (j, _) in runs.items():
        acc = j[j.journal_kind == "accrual"].groupby("je_id").period.first()
        rev = j[j.journal_kind == "reversal"].groupby("reverses_je_id").period.first()
        assert set(rev.index) == set(acc.index), ind
        assert all(_next(acc[k]) == rev[k] for k in acc.index)
        assert j[j.journal_kind == "reversal"].groupby("reverses_je_id").je_id.nunique().eq(1).all()
        assert (j.ledger_period <= OPEN_PERIOD).all() and _next(OPEN_PERIOD) in set(j.period)


def test_dates_ids_and_memos(runs):
    j, _ = runs["consumer"]
    acc, rev = j[j.journal_kind == "accrual"], j[j.journal_kind == "reversal"]
    assert (pd.to_datetime(acc.entry_date).dt.is_month_end).all()
    assert (pd.to_datetime(rev.entry_date).dt.day == 1).all()
    assert j.je_id.str.match(r"^JE-AI-\d{4}-\d{2}-[AR]-BU-\d{3}-\d{5}-[DX]-[0-9A-F]{8}$").all()
    assert (j.je_id.str[6:13] == j.period).all()
    assert j.drop_duplicates(["je_id", "je_line"]).shape[0] == len(j)
    assert set(j.source_system) == {"Unity Gateway"}
    assert set(j.vendor) == {"Databricks", "External model providers (estimated)"}
    assert (j.je_id.str.contains("-X-") == (j.vendor != "Databricks")).all()
    current = acc[acc.prior_period.isna()]
    assert set(current.description) == {"AI usage accrual — Databricks",
                                        "AI usage accrual — External model providers (estimated)"}
    assert rev[rev.prior_period.isna()].description.str.startswith("Reversal of AI usage accrual — ").all()
    assert set(j.account_code) <= {"50000", "67000", "21000"}


def test_prior_period_corrections_have_their_own_journal(runs):
    for ind, (j, ledger) in runs.items():
        late = ledger[ledger.usage_period != ledger.period]
        corr = j[(j.journal_kind == "accrual") & j.prior_period.notna() & (j.account_code != "21000")]
        assert len(late) and set(corr.prior_period) == set(late.usage_period), ind
        signed = (corr.dr_cr.map({"D": 1, "C": -1}) * corr.amount).sum()
        assert abs(signed - float(late.amount_usd.astype(float).sum())) < 0.01
        assert corr.description.str.startswith("Prior-period AI usage correction (usage 2026-02)").all()


def test_ids_never_change_when_the_period_advances():
    """Journals for a closed ledger period are identical whether run as of that period or later."""
    duckdb = pytest.importorskip("duckdb")
    sqlglot = pytest.importorskip("sqlglot")
    from ai_roi.demo.gl import gl_aggregates_from_parquet
    from ai_roi.demo.system_tables import build_system_tables
    from ai_roi.writer import to_arrow

    ledger = build_system_tables("software", gl_aggregates_from_parquet())["ai_roi_truth_ledger"]
    con = duckdb.connect()
    con.register("ledger_arrow", to_arrow("ai_roi_truth_ledger", ledger))
    con.execute("CREATE TABLE ledger AS SELECT * FROM ledger_arrow")
    con.execute(f"CREATE TABLE coa AS SELECT * FROM read_parquet('{COA}')")

    def journals(open_period):
        q = proposed_journals_query(ledger_table="ledger", coa_table="coa", open_period=open_period)
        df = con.execute(sqlglot.transpile(q, read="databricks", write="duckdb")[0]).df()
        return df.sort_values(["je_id", "je_line"], ignore_index=True).astype(object).fillna("")
    may, june = journals("2026-05"), journals("2026-06")
    june_of_may = june[june.ledger_period <= "2026-05"].reset_index(drop=True)
    pd.testing.assert_frame_equal(may, june_of_may)
    assert not set(june[june.ledger_period == "2026-06"].je_id) & set(may.je_id)


def test_no_control_accounts_and_positive_amounts(runs):
    for ind, (j, _) in runs.items():
        assert not set(j.account_code) & CONTROL_ACCOUNTS, ind
        assert (j.amount > 0).all(), ind


def test_negative_cell_is_flipped(runs):
    """The retraction-dominated correction credits the expense and debits 21000."""
    j, _ = runs["fsi"]
    corr = j[(j.journal_kind == "accrual") & j.prior_period.notna()]
    assert len(corr)
    for _, g in corr.groupby("je_id"):
        assert set(zip(g.account_code != "21000", g.dr_cr)) == {(True, "C"), (False, "D")}


def test_business_lines_are_relabelled_values_of_that_industry(runs):
    baseline = {"Products", "Services", "Shared Services"}
    for ind, (j, _) in runs.items():
        bl_map = profile(ind)["business_line"]
        assert set(j.business_line) <= {bl_map.get(b, b) for b in baseline}, ind
