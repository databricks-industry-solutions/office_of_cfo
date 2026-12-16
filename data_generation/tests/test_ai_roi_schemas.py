"""AI ROI table contract: shapes, money types, DDL rendering, Arrow mapping."""
from __future__ import annotations

import sys
from pathlib import Path

import pyarrow as pa
import pytest

DATA_GENERATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA_GENERATION))

from ai_roi.schemas import AI_ROI_TABLES, arrow_schema, columns_for, ddl, parse_type  # noqa: E402

NO_PERIOD = {"ai_roi_project", "ai_roi_settings", "ai_roi_benefit_decisions", "ai_roi_targets"}
MONEY = {"amount_usd", "amount", "budget_usd", "revenue_amount", "benefit_amount", "baseline_amount"}


def test_every_table_is_prefixed():
    assert all(name.startswith("ai_roi_") for name in AI_ROI_TABLES)


def test_period_column_present():
    for name, cols in AI_ROI_TABLES.items():
        if name not in NO_PERIOD:
            assert "period" in [c.name for c in cols], name


def test_money_columns_are_decimal_18_2():
    for name, cols in AI_ROI_TABLES.items():
        for c in cols:
            if c.name in MONEY:
                assert c.type == "DECIMAL(18,2)", (name, c.name)


def test_truth_ledger_mirrors_token_ledger():
    assert AI_ROI_TABLES["ai_roi_truth_ledger"] == AI_ROI_TABLES["ai_roi_token_ledger"]


def test_proposed_journals_carry_gl_layout_and_ledger_link():
    names = [c.name for c in AI_ROI_TABLES["ai_roi_proposed_journals"]]
    for gl_col in ("je_id", "je_line", "period", "entry_date", "account_code", "account_id",
                   "business_unit_id", "business_line", "dr_cr", "amount", "source_system", "description"):
        assert gl_col in names
    assert {"journal_kind", "reverses_je_id", "ledger_period"} <= set(names)


def test_benefits_carry_subtype_and_validation():
    cols = {c.name: c for c in AI_ROI_TABLES["ai_roi_benefits"]}
    assert not cols["benefit_id"].nullable
    assert {"benefit_subtype", "fte", "validation_status", "validated_by", "validated_at",
            "validation_note"} <= set(cols)
    assert all(cols[c].nullable for c in ("benefit_subtype", "validation_status", "validated_by"))
    assert cols["validated_at"].type == "TIMESTAMP"


def test_ddl_renders_create_with_comments_and_not_null():
    sql = ddl("ai_roi_token_ledger", "office_of_cfo.software_serving.ai_roi_token_ledger")
    assert sql.startswith("CREATE OR REPLACE TABLE office_of_cfo.software_serving.ai_roi_token_ledger (")
    assert "`amount_usd` DECIMAL(18,2) NOT NULL" in sql
    assert "`project_code` STRING COMMENT" in sql          # nullable, commented
    assert "NOT NULL COMMENT" in sql or "COMMENT" in sql


def test_ddl_parses_as_databricks_sql():
    sqlglot = pytest.importorskip("sqlglot")
    for name in AI_ROI_TABLES:
        sqlglot.parse_one(ddl(name, f"c.s.{name}"), read="databricks")


@pytest.mark.parametrize("spark,arrow", [
    ("STRING", pa.string()),
    ("BIGINT", pa.int64()),
    ("INT", pa.int32()),
    ("BOOLEAN", pa.bool_()),
    ("DOUBLE", pa.float64()),
    ("DATE", pa.date32()),
    ("TIMESTAMP", pa.timestamp("us", tz="UTC")),
    ("DECIMAL(18,2)", pa.decimal128(18, 2)),
    ("ARRAY<STRING>", pa.list_(pa.string())),
    ("MAP<STRING,STRING>", pa.map_(pa.string(), pa.string())),
    ("STRUCT<a: STRING, b: STRUCT<c: BIGINT>>",
     pa.struct([("a", pa.string()), ("b", pa.struct([("c", pa.int64())]))])),
    ("STRUCT<default: DECIMAL(38,18), m: MAP<STRING,STRING>>",
     pa.struct([("default", pa.decimal128(38, 18)), ("m", pa.map_(pa.string(), pa.string()))])),
])
def test_parse_type(spark, arrow):
    assert parse_type(spark) == arrow


def test_arrow_schema_respects_nullability():
    schema = arrow_schema("ai_roi_token_ledger")
    assert not schema.field("amount_usd").nullable
    assert schema.field("project_code").nullable


def test_columns_for_unknown_table_raises():
    with pytest.raises(KeyError):
        columns_for("fact_ai_daily")      # v1 table: not part of this contract
