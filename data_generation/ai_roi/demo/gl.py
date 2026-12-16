"""Monthly GL aggregates the demo generators read (read-only).

At seed time the aggregate comes from the industry's own ``{close}`` GL
(``GL_AGG_SQL``); tests build the same frame from the landing parquet.
Amounts are signed debit - credit, so revenue is negative.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

LANDING_GL = Path(__file__).resolve().parents[2] / "output" / "landing" / "gl_journal_entries.parquet"
REVENUE_ACCOUNTS = ("40000", "41000")
COLUMNS = ["period", "business_unit_id", "business_line", "account_code", "amount"]

GL_AGG_SQL = """SELECT period, business_unit_id, business_line, account_code,
       SUM(CASE WHEN dr_cr = 'D' THEN amount ELSE -amount END) AS amount
FROM {close}.gl_journal_entries
GROUP BY period, business_unit_id, business_line, account_code"""


def gl_aggregates_from_parquet(path: Path | str = LANDING_GL) -> pd.DataFrame:
    gl = pd.read_parquet(path, columns=["period", "business_unit_id", "business_line",
                                        "account_code", "dr_cr", "amount"])
    gl = gl.assign(amount=gl.amount.where(gl.dr_cr == "D", -gl.amount))
    return (gl.groupby(COLUMNS[:-1], as_index=False).amount.sum()[COLUMNS]
              .sort_values(COLUMNS[:-1], ignore_index=True))


def gl_aggregates_from_rows(rows: list[tuple]) -> pd.DataFrame:
    """Frame from ``GL_AGG_SQL`` result rows (strings from the statement API)."""
    df = pd.DataFrame(rows, columns=COLUMNS)
    df["amount"] = df.amount.astype(float)
    return df.sort_values(COLUMNS[:-1], ignore_index=True)


def revenue_by_bu(agg: pd.DataFrame) -> pd.DataFrame:
    """Revenue (positive) per period x BU."""
    rev = agg[agg.account_code.isin(REVENUE_ACCOUNTS)]
    return (-rev.groupby(["period", "business_unit_id"]).amount.sum()).rename("revenue").reset_index()


def annual_revenue(agg: pd.DataFrame, end_period: str) -> float:
    """Revenue over the 12 months ending ``end_period``."""
    rev = revenue_by_bu(agg)
    periods = sorted(rev.period.unique())
    window = periods[max(0, periods.index(end_period) - 11): periods.index(end_period) + 1]
    return float(rev[rev.period.isin(window)].revenue.sum())
