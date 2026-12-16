"""Bulk writer: Arrow typing, BY NAME inserts, landing volume, write-target guard."""
from __future__ import annotations

import io
import sys
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

DATA_GENERATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA_GENERATION))

from ai_roi import schemas  # noqa: E402
from ai_roi.writer import to_arrow, write_frames  # noqa: E402

LEGACY_CATALOG = "blau"  # the team's old single-industry catalog, which writer.py refuses

RAW = "office_of_cfo.software_raw"
SERVING = "office_of_cfo.software_serving"


class FakeFiles:
    def __init__(self):
        self.uploads: dict[str, bytes] = {}

    def upload(self, path, contents, overwrite=False):
        self.uploads[path] = contents.read()


@pytest.fixture
def mapped_table(monkeypatch):
    """A test-only table with MAP / STRUCT / TIMESTAMP columns, like the system tables."""
    cols = [schemas.Col("usage_start_time", "TIMESTAMP", False),
            schemas.Col("custom_tags", "MAP<STRING,STRING>", True),
            schemas.Col("usage_metadata", "STRUCT<endpoint_id: STRING>", True),
            schemas.Col("usage_quantity", "DECIMAL(18,2)", False)]
    monkeypatch.setitem(schemas.SYSTEM_TABLES, "test_usage", cols)
    return pd.DataFrame({
        "usage_start_time": pd.to_datetime(["2026-06-01T10:00:00Z"]),
        "custom_tags": [{"business_unit": "BU-100"}],
        "usage_metadata": [{"endpoint_id": "ep-1"}],
        "usage_quantity": [1.234],
    })


def test_to_arrow_types_map_struct_timestamp_decimal(mapped_table):
    t = to_arrow("sys_test_usage", mapped_table)
    assert pa.types.is_map(t.schema.field("custom_tags").type)
    assert pa.types.is_struct(t.schema.field("usage_metadata").type)
    assert t.schema.field("usage_start_time").type == pa.timestamp("us", tz="UTC")
    assert t.column("usage_quantity").to_pylist() == [Decimal("1.23")]


def test_to_arrow_coerces_nested_decimals():
    df = pd.DataFrame({
        "price_start_time": pd.to_datetime(["2025-10-01T00:00:00Z"]),
        "price_end_time": [None],
        "sku_name": ["ENTERPRISE_ANTHROPIC_MODEL_SERVING"], "cloud": ["AWS"],
        "currency_code": ["USD"], "usage_unit": ["DBU"],
        "pricing": [{"default": 0.07, "effective_list": {"default": 0.065}}],
    })
    t = to_arrow("sys_list_prices", df)
    assert t.column("pricing").to_pylist()[0]["effective_list"]["default"] == Decimal("0.065")
    assert t.column("price_end_time").to_pylist() == [None]


def test_system_table_shapes_round_trip_empty():
    for name in schemas.SYSTEM_TABLES:
        cols = [c.name for c in schemas.SYSTEM_TABLES[name]]
        assert to_arrow(f"sys_{name}", pd.DataFrame({c: [] for c in cols})).num_rows == 0


def test_to_arrow_rejects_wrong_columns(mapped_table):
    with pytest.raises(ValueError):
        to_arrow("sys_test_usage", mapped_table.drop(columns=["custom_tags"]))


def test_write_frames_uploads_parquet_and_inserts_by_name(mapped_table):
    stmts, files = [], FakeFiles()
    write_frames({"sys_test_usage": mapped_table}, RAW, RAW, stmts.append, files)
    path = "/Volumes/office_of_cfo/software_raw/ai_roi_landing/sys_test_usage/sys_test_usage.parquet"
    assert path in files.uploads
    back = pq.read_table(io.BytesIO(files.uploads[path]))
    assert pa.types.is_map(back.schema.field("custom_tags").type)
    assert stmts[0] == f"CREATE VOLUME IF NOT EXISTS {RAW}.ai_roi_landing"
    assert stmts[1].startswith(f"CREATE OR REPLACE TABLE {RAW}.sys_test_usage (")
    cols = ", ".join(f"`{c}`" for c in mapped_table.columns)
    assert stmts[2] == (f"INSERT OVERWRITE {RAW}.sys_test_usage BY NAME SELECT {cols} FROM read_files("
                        f"'/Volumes/office_of_cfo/software_raw/ai_roi_landing/sys_test_usage/', format => 'parquet')")
    assert "_rescued_data" not in stmts[2] and "SELECT *" not in stmts[2]


def test_write_frames_serving_table_lands_in_raw_volume():
    stmts, files = [], FakeFiles()
    df = pd.DataFrame({"key": ["materiality_usd"], "value": ["1000"]})
    write_frames({"ai_roi_settings": df}, SERVING, RAW, stmts.append, files)
    assert list(files.uploads) == [
        "/Volumes/office_of_cfo/software_raw/ai_roi_landing/ai_roi_settings/ai_roi_settings.parquet"]
    assert stmts[1].startswith(f"CREATE OR REPLACE TABLE {SERVING}.ai_roi_settings (")


@pytest.mark.parametrize("name", ["fact_ai_daily", "gl_journal_entries", "mv_ai_roi", "budget_forecast"])
def test_write_frames_refuses_tables_outside_the_module(name):
    with pytest.raises(ValueError):
        write_frames({name: pd.DataFrame()}, SERVING, RAW, lambda s: None, FakeFiles())


def test_write_frames_refuses_v1_objects_even_with_the_module_prefix():
    from ai_roi.writer import V1_OBJECTS
    assert "ai_roi_metric_registry" in V1_OBJECTS
    for name in V1_OBJECTS:
        with pytest.raises(ValueError, match="v1"):
            write_frames({name: pd.DataFrame()}, SERVING, RAW, lambda s: None, FakeFiles())


def test_genie_reads_only_v2_objects():
    """The v1 seed, the app's v1 queries and the v1 Genie build are gone: Genie names only v2's tables."""
    import re
    from ai_roi.schemas import AI_ROI_TABLES
    repo = DATA_GENERATION.parent
    assert not (repo / "app" / "server" / "ai_roi_queries.py").exists()
    genie = (repo / "genie" / "ai_roi" / "build.py").read_text()
    used = set(re.findall(r"\b((?:fact|dim)_[a-z_]+|ai_roi_[a-z_]+|mv_ai_roi)\b", genie))
    assert used and used <= set(AI_ROI_TABLES) | {"mv_ai_roi"}, used


def test_write_frames_refuses_blau():
    df = pd.DataFrame({"key": ["k"], "value": ["v"]})
    with pytest.raises(ValueError):
        write_frames({"ai_roi_settings": df}, f"{LEGACY_CATALOG}.cfo_office_serving", f"{LEGACY_CATALOG}.cfo_office_raw",
                     lambda s: None, FakeFiles())
