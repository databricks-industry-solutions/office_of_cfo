"""Bulk writer: pandas frame -> typed parquet on the module's landing volume -> Delta table.

Only the module's own objects (``ai_roi_*``, ``sys_*``) can be written, never
v1's (one of which shares the prefix), and never into ``blau``.
"""
from __future__ import annotations

import io
from decimal import ROUND_HALF_UP, Decimal
from typing import Callable, Mapping

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .schemas import Signature, arrow_schema, columns_for, load_statements
from .v1 import V1_OBJECTS

VOLUME = "ai_roi_landing"
ALLOWED_PREFIXES = ("ai_roi_", "sys_")


def _check_target(table: str, schema_fq: str) -> None:
    if table in V1_OBJECTS:
        raise ValueError(f"{table} is a v1 AI ROI object; v2 never writes it")
    if not table.startswith(ALLOWED_PREFIXES):
        raise ValueError(f"{table}: the AI ROI writer only writes ai_roi_* / sys_* tables")
    if schema_fq.split(".")[0].lower() == "blau":
        raise ValueError("the AI ROI writer never writes to the blau catalog")


def _missing(value) -> bool:
    return value is None or (isinstance(value, float) and pd.isna(value))


def _decimal(value, scale: int):
    if _missing(value):
        return None
    return Decimal(str(value)).quantize(Decimal(1).scaleb(-scale), rounding=ROUND_HALF_UP)


def _has_decimal(t: pa.DataType) -> bool:
    if pa.types.is_decimal(t):
        return True
    if pa.types.is_struct(t):
        return any(_has_decimal(t.field(i).type) for i in range(t.num_fields))
    if pa.types.is_list(t):
        return _has_decimal(t.value_type)
    if pa.types.is_map(t):
        return _has_decimal(t.item_type)
    return False


def _coerce(value, t: pa.DataType):
    """Floats -> Decimal at the declared scale, also inside STRUCT / ARRAY / MAP values."""
    if _missing(value):
        return None
    if pa.types.is_decimal(t):
        return _decimal(value, t.scale)
    if pa.types.is_integer(t):
        return int(value)
    if pa.types.is_struct(t):
        return {t.field(i).name: _coerce(value.get(t.field(i).name), t.field(i).type)
                for i in range(t.num_fields)}
    if pa.types.is_list(t):
        return [_coerce(v, t.value_type) for v in value]
    if pa.types.is_map(t):
        return {k: _coerce(v, t.item_type) for k, v in dict(value).items()}
    return value


def to_arrow(table: str, df: pd.DataFrame) -> pa.Table:
    """Convert with the pinned schema, so MAP / STRUCT / TIMESTAMP / DECIMAL types are exact."""
    schema = arrow_schema(table)
    expected = [c.name for c in columns_for(table)]
    if list(df.columns) != expected:
        raise ValueError(f"{table}: columns {list(df.columns)} != contract {expected}")
    arrays = []
    for field in schema:
        values = df[field.name]
        if pa.types.is_integer(field.type):
            arrays.append(pa.array([None if _missing(v) or v is pd.NA else int(v) for v in values.tolist()],
                                   type=field.type))
        elif pa.types.is_timestamp(field.type):
            ts = pd.to_datetime(values, utc=True)
            arrays.append(pa.array([None if pd.isna(v) else v.to_pydatetime() for v in ts], type=field.type))
        elif pa.types.is_date32(field.type):
            arrays.append(pa.array([None if _missing(v) else pd.Timestamp(v).date() for v in values],
                                   type=field.type))
        else:
            arrays.append(pa.array([_coerce(v, field.type) for v in values.tolist()], type=field.type))
    return pa.Table.from_arrays(arrays, schema=schema)


def write_frames(frames: Mapping[str, pd.DataFrame], schema_fq: str, raw_schema_fq: str,
                 run: Callable[[str], object], files_api,
                 live: Mapping[str, Signature] | None = None) -> None:
    """Write each frame to ``{schema_fq}.{name}`` via ``{raw_schema_fq}.ai_roi_landing``.

    ``live``: the target schema's ``live_signatures``. A table whose columns match the
    contract is overwritten in one commit; any other is recreated from its pinned DDL.
    """
    for name in frames:
        _check_target(name, schema_fq)
    _check_target("ai_roi_landing", raw_schema_fq)
    catalog, raw = raw_schema_fq.split(".")
    run(f"CREATE VOLUME IF NOT EXISTS {raw_schema_fq}.{VOLUME}")
    for name, df in frames.items():
        folder = f"/Volumes/{catalog}/{raw}/{VOLUME}/{name}/"
        buf = io.BytesIO()
        pq.write_table(to_arrow(name, df), buf)
        buf.seek(0)
        files_api.upload(f"{folder}{name}.parquet", buf, overwrite=True)
        cols = ", ".join(f"`{c.name}`" for c in columns_for(name))      # not *: read_files adds _rescued_data
        for stmt in load_statements(name, f"{schema_fq}.{name}",
                                    f"SELECT {cols} FROM read_files('{folder}', format => 'parquet')",
                                    (live or {}).get(name)):
            run(stmt)
