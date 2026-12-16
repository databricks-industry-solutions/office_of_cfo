"""Write the Cash Flow Forecasting Genie tables for one or all industries.

Runs the app's own engines (13-week forecast, backtest, stress breaking points,
monthly FP&A baseline) against each industry's governed data and writes the
results to ``office_of_cfo.<industry>_serving.cash_*`` — see
``app/server/cash_genie_export.py`` for the tables. Re-run after a reseed or any
engine change so Genie keeps matching the app.

    DATABRICKS_PROFILE=DEFAULT python genie/cash_flow/refresh_tables.py all
    python genie/cash_flow/refresh_tables.py consumer --dry-run
"""
from __future__ import annotations

import argparse
import math
import os
import sys
from datetime import date, datetime
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "app"
sys.path.insert(0, str(APP))
os.environ.setdefault("CFO_MULTI_INDUSTRY", "1")
if not (os.environ.get("DATABRICKS_CONFIG_PROFILE") or os.environ.get("DATABRICKS_HOST")):
    os.environ.setdefault("DATABRICKS_PROFILE", "DEFAULT")

from server import cash_genie_export as cge  # noqa: E402
from server.config import MULTI_CATALOG, set_current_industry  # noqa: E402
from server.scenario_baseline import get_baseline  # noqa: E402
from server.scenario_engine import project  # noqa: E402
from server.treasury_backtest import backtest  # noqa: E402
from server.treasury_engine import forecast  # noqa: E402
from server.treasury_inputs import get_inputs, history  # noqa: E402
from server.warehouse import query  # noqa: E402

INDUSTRIES = ("consumer", "software", "fsi", "energy", "capmarkets")
BATCH = 400


def _lit(v) -> str:
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, datetime):
        return f"TIMESTAMP'{v.isoformat(sep=' ')}'"
    if isinstance(v, date):
        return f"DATE'{v.isoformat()}'"
    return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"


def _create_sql(fq: str, t: cge.Table) -> str:
    cols = ",\n  ".join(f"`{n}` {typ} COMMENT {_lit(c)}" for n, typ, c in t.columns)
    return f"CREATE OR REPLACE TABLE {fq} (\n  {cols}\n) COMMENT {_lit(t.comment)}"


def _insert_sqls(fq: str, t: cge.Table) -> list[str]:
    out = []
    for i in range(0, len(t.rows), BATCH):
        values = ",\n".join("(" + ", ".join(_lit(v) for v in row) + ")" for row in t.rows[i:i + BATCH])
        out.append(f"INSERT INTO {fq} VALUES\n{values}")
    return out


def tables_for(industry: str) -> list[cge.Table]:
    set_current_industry(industry)
    inp = get_inputs()
    fc = forecast(inp)
    close, hist = history()
    bt = backtest(hist, close)
    baseline = get_baseline()
    ss = project(baseline, {})
    return cge.build_all(inp, fc, bt, baseline, ss)


def refresh(industry: str, dry_run: bool = False) -> None:
    tables = tables_for(industry)
    schema = f"{MULTI_CATALOG}.{industry}_serving"
    for t in tables:
        assert all(len(r) == len(t.columns) for r in t.rows), t.name
        fq = f"{schema}.{t.name}"
        if not dry_run:
            query(_create_sql(fq, t), use_cache=False)
            for sql in _insert_sqls(fq, t):
                query(sql, use_cache=False)
        print(f"{industry}: {fq} — {len(t.rows)} rows{' (dry run)' if dry_run else ''}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("industry", nargs="*", choices=(*INDUSTRIES, "all"),
                        help="industries to process (default: all)")
    parser.add_argument("--dry-run", action="store_true", help="Compute and count rows, write nothing.")
    args = parser.parse_args()
    for industry in (INDUSTRIES if not args.industry or "all" in args.industry else args.industry):
        refresh(industry, args.dry_run)


if __name__ == "__main__":
    main()
