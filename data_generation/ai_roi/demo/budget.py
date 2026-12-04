"""Demo token budget (``ai_roi_token_budget``): its own table; ``budget_forecast`` is never touched."""
from __future__ import annotations

import pandas as pd

from ..schemas import AI_ROI_TABLES
from .profiles import PROFILES
from .registers import FIRST_PERIOD, HORIZON, _bl_map, _periods, _rng, _shift, planned_run_rate
from .system_tables import OPEN_PERIOD

BUDGET_FACTOR = (0.97, 0.05)     # per-project budget / actual, N(mean, sd)
FORWARD_GROWTH = 0.02            # monthly growth of the plan beyond the open period
PLANNED_RAMP_MONTHS = 6          # a project not live at the close: its token budget ramps to full over these
LEAKAGE_PLANNED = 0.8            # expected unallocated = this x the smoothed actual unallocated
GRAIN = ["business_unit_id", "business_line", "project_code", "account_code"]


def _smoothed(series: pd.Series, periods: list[str]) -> pd.Series:
    s = series.reindex(periods, fill_value=0.0)
    return s.rolling(3, center=True, min_periods=1).mean()


def build_token_budget(industry: str, truth_ledger: pd.DataFrame,
                       business_line_map: dict[str, str] | None = None) -> pd.DataFrame:
    """Budget per period x BU x line x project x account, 2024-07 .. the horizon.

    Row kinds: ``project``, ``no_project`` (per BU), and one ``expected_unallocated``
    row per period at BU-900 for the planned leakage.
    """
    bl_map = _bl_map(industry, business_line_map)
    rng = _rng(industry, "token_budget")
    actual_periods = _periods(FIRST_PERIOD, OPEN_PERIOD)
    forward = _periods(_shift(OPEN_PERIOD, 1), HORIZON)
    # backcast by usage month, so a billing error and its later correction net out of the plan
    tl = truth_ledger.assign(amount=truth_ledger.amount_usd.astype(float), period=truth_ledger.usage_period)
    tl = tl[tl.period.isin(actual_periods)]
    unallocated = ~tl.bu_assigned          # as the metric view's Unallocated Spend: no BU resolved
    rows = []

    def emit(kind: str, key: tuple, series: pd.Series, factor: float):
        values = _smoothed(series, actual_periods) * factor
        # carry on from the latest month (a mean of the last three would step down on a rising series)
        last = float(values.iloc[-1])
        for period, v in values.items():
            rows.append((period, *key, kind, v))
        for k, period in enumerate(forward, start=1):
            rows.append((period, *key, kind, last * (1 + FORWARD_GROWTH) ** k))

    for key, grp in tl[~unallocated].groupby(GRAIN, dropna=False):
        kind = "project" if pd.notna(key[2]) else "no_project"
        factor = float(rng.normal(*BUDGET_FACTOR))
        emit(kind, tuple(None if pd.isna(x) else x for x in key), grp.groupby("period").amount.sum(), factor)
    # projects not live at the close: budgeted from go-live at their planned run rate, ramping up
    planned = planned_run_rate(industry, truth_ledger) / 12
    for pr in PROFILES[industry].projects:
        if pr.launch_period <= OPEN_PERIOD or not planned.get(pr.code):
            continue
        account = "50000" if pr.customer_facing else "67000"
        for bu, share in pr.bu_shares.items():
            for k, period in enumerate(p for p in forward if p >= pr.launch_period):
                rows.append((period, bu, bl_map.get(pr.business_line, pr.business_line), pr.code, account, "project",
                             float(planned[pr.code]) * share * min((k + 1) / PLANNED_RAMP_MONTHS, 1.0)))
    leak = tl[unallocated].groupby("period").amount.sum()
    emit("expected_unallocated", ("BU-900", bl_map.get("Shared Services", "Shared Services"), None, "67000"),
         leak, LEAKAGE_PLANNED)

    cols = [c.name for c in AI_ROI_TABLES["ai_roi_token_budget"]]
    df = pd.DataFrame(rows, columns=cols)
    df["budget_usd"] = df.budget_usd.clip(lower=0).round(2)
    return df.sort_values(["period", "row_kind", "business_unit_id", "business_line", "project_code",
                           "account_code"], na_position="first", ignore_index=True)
