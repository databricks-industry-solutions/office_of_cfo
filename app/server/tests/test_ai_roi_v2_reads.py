"""AI ROI v2 reads: the facts aggregate per selection, allowed objects only, empty state."""
from __future__ import annotations

import pathlib
import re
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

pd = pytest.importorskip("pandas")
pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from server.ai_roi import reads, selection  # noqa: E402
from server.ai_roi.errors import Unavailable  # noqa: E402
from server.tests.ai_roi_local import install  # noqa: E402

ALLOWED = {"ai_roi_facts", "ai_roi_settings", "ai_roi_project", "ai_roi_claims", "ai_roi_token_ledger",
           "ai_roi_proposed_journals", "income_statement", "dim_org", "gl_journal_entries"}
SELECTIONS = [dict(), dict(scope_type="region", scope_id="EMEA"), dict(scope_type="business_unit", scope_id="BU-900"),
              dict(project="none"), dict(scope_type="business_unit", scope_id="BU-200", project="PRJ-{p}-01")]
PREFIX = {"energy": "EN", "fsi": "FS"}


@pytest.fixture(autouse=True)
def fresh():
    reads.forget_not_seeded()
    yield
    reads.forget_not_seeded()


def _all_facts(wh) -> "pd.DataFrame":
    df = wh.con.execute(f"SELECT * FROM office_of_cfo.{wh.industry}_serving.ai_roi_facts").df()
    return df.assign(amount_usd=df.amount_usd.astype(float))


@pytest.mark.parametrize("industry", ["energy", "fsi"])
def test_facts_aggregate_equals_the_filtered_view(monkeypatch, industry):
    wh = install(monkeypatch, industry)
    full = _all_facts(wh)
    lines = reads.business_lines()
    assert lines and set(full.business_line) <= set(lines)                 # relabelled in energy
    for kw in SELECTIONS + [dict(scope_type="business_line", scope_id=lines[0])]:
        kw = {k: v.format(p=PREFIX[industry]) for k, v in kw.items()}
        sel = selection.parse(open_period="2026-06", **kw)
        rows = reads.facts(selection.where(sel))
        want = full
        if sel.scope_type != "consolidated":
            want = want[want[selection.FACT_COLS[sel.scope_type]] == sel.scope_id]
        if sel.project == "none":
            want = want[want.project_code.isna()]
        elif sel.project != "all":
            want = want[want.project_code == sel.project]
        got = sum(r["amount"] for r in rows)
        assert abs(got - want.amount_usd.sum()) < 0.01, kw
        assert all(isinstance(r["flagged"], bool) or r["flagged"] is None for r in rows)
        by_kind = pd.DataFrame(rows).groupby("fact_kind").amount.sum()
        assert ((by_kind - want.groupby("fact_kind").amount_usd.sum()).abs() < 0.01).all(), kw


def test_reads_touch_only_the_allowed_objects(monkeypatch):
    wh = install(monkeypatch, "energy")
    sel = selection.parse(open_period="2026-06", scope_type="region", scope_id="EMEA")
    start = len(wh.statements)
    w = selection.where(sel)
    reads.facts(w), reads.projects(), reads.settings_rows(), reads.org_units(), reads.business_lines()
    reads.revenue(selection.where(sel, project_col=None))
    alias = {"region": "o.region", "legal_entity": "o.legal_entity_id", "business_unit": "b.business_unit_id",
             "business_line": "b.business_line"}
    reads.benefit_rows(selection.where(sel, alias, "b.project_code"))
    sql = "\n".join(wh.statements[start:])
    assert set(re.findall(r"office_of_cfo\.energy_\w+\.(\w+)", sql)) <= ALLOWED
    assert "mv_ai_roi" not in sql and not re.search(r"\b(INSERT|UPDATE|DELETE|MERGE|CREATE|DROP)\b", sql)


def test_a_missing_table_is_an_explicit_empty_state(monkeypatch):
    def missing(sql, use_cache=True):
        raise RuntimeError("Query failed (FAILED): [TABLE_OR_VIEW_NOT_FOUND] The table or view "
                           "`office_of_cfo`.`energy_serving`.`ai_roi_facts` cannot be found.")
    monkeypatch.setattr(reads, "query", missing)
    with pytest.raises(Unavailable):
        reads.facts("")
    with pytest.raises(Unavailable):
        reads.org_units()
    with pytest.raises(Unavailable):                       # remembered briefly: no second statement
        reads.projects()


def test_revenue_reads_the_revenue_line_only(monkeypatch):
    wh = install(monkeypatch, "energy")
    rows = reads.revenue("")
    want = wh.con.execute("SELECT sum(amount) FROM office_of_cfo.energy_serving.income_statement "
                          "WHERE line_id = 'revenue'").fetchone()[0]
    allines = wh.con.execute("SELECT sum(amount) FROM office_of_cfo.energy_serving.income_statement").fetchone()[0]
    assert abs(sum(r["amount"] for r in rows) - float(want)) < 0.01 and float(allines) > 1.5 * float(want)


def test_other_errors_stay_visible(monkeypatch):
    def broken(sql, use_cache=True):
        raise RuntimeError("Query failed (FAILED): warehouse is stopped")
    monkeypatch.setattr(reads, "query", broken)
    with pytest.raises(RuntimeError, match="stopped"):
        reads.facts("")


def test_only_the_column_an_error_cannot_resolve_is_left_out():
    """Review finding: the error's suggestion list names columns the view has; those must not be dropped."""
    db = ("[UNRESOLVED_COLUMN.WITH_SUGGESTION] A column, variable, or function parameter with name `model` cannot be "
          "resolved. Did you mean one of the following? [`target_ratio`, `source`]. SQLSTATE: 42703")
    assert reads._unresolved("model", db) and not reads._unresolved("target_ratio", db)
    assert reads._unresolved("provider", "with name `f`.`provider` cannot be resolved")             # qualified
    assert reads._unresolved("model", 'Binder Error: Referenced column "model" not found in FROM clause!')
    assert not reads._unresolved("model", "with name `model_service` cannot be resolved")


def test_an_old_view_on_duckdb_keeps_its_targets(monkeypatch):
    """The real binder error on a facts view without the model columns: only those two go."""
    wh = install(monkeypatch, "software")
    wh.con.execute("CREATE OR REPLACE VIEW office_of_cfo.software_serving.ai_roi_facts_old AS "
                   "SELECT * EXCLUDE (model, provider) FROM office_of_cfo.software_serving.ai_roi_facts")
    real = wh.query
    monkeypatch.setattr(reads, "query", lambda sql, use_cache=True: real(sql.replace(".ai_roi_facts", ".ai_roi_facts_old")))
    try:
        rows = reads.facts("")
    finally:
        wh.con.execute("DROP VIEW office_of_cfo.software_serving.ai_roi_facts_old")
    assert rows and all(r["model"] is None and r["provider"] is None for r in rows)
    assert any(r["target_ratio"] is not None for r in rows)
