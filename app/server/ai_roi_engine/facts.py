"""The fact-row contract and its predicates (the metric view's FILTER clauses).

A fact row is one ``ai_roi_facts`` aggregate: the API reads them at ``reads.FACT_KEYS`` grain, plus
``target_ratio``, ``amount`` and ``tokens``. Forecast rows (``forecast.py``) have the same shape, with
``forecast: True``.
"""
from __future__ import annotations

from typing import TypedDict


class Fact(TypedDict, total=False):
    period: str                      # seed month, "YYYY-MM"
    fact_kind: str                   # token / budget / project_cost / benefit
    scenario: str                    # actual / plan / realised / budget
    business_unit_id: str | None
    business_line: str | None
    project_code: str | None         # None: no valid project code
    account_code: str | None
    source: str | None               # token: hosted / pt / external
    model: str | None                # token: the model (None: PT capacity no traffic used)
    provider: str | None             # token: the model's maker, lowercase
    bu_assigned: bool | None         # token: a business unit resolved from the tags
    benefit_type: str | None
    benefit_subtype: str | None
    benefit_counts: bool | None      # a counting benefit type, not rejected
    evidence_level: str | None       # metered / attested / modelled (forecast rows: forecast)
    validation_status: str | None    # validated / pending / rejected (forecast rows: forecast)
    flagged: bool | None
    capex_opex: str | None           # project_cost: capex / opex
    budget_row_kind: str | None      # budget: project / expected_unallocated / ...
    project_has_cost: bool | None    # the row's project has its other cost recorded
    prior_period_correction: bool | None
    shared_project_cost: bool | None
    target_ratio: float | None       # token: $ of benefits per $1 of spend the return target asks
    amount: float | None             # USD
    tokens: int | None
    forecast: bool                   # forecast rows only


Row = dict


def is_token(r: Row) -> bool:
    return r["fact_kind"] == "token"


def is_claimed(r: Row) -> bool:
    """A realised claim of a counting type, not rejected (``benefit_counts``), not flagged."""
    return (r["fact_kind"] == "benefit" and r["scenario"] == "realised" and bool(r["benefit_counts"])
            and not r["flagged"])


def is_counted_realised(r: Row) -> bool:
    """What counts: claims finance has approved (validated); forecast rows (``forecast.py``) are plan."""
    return is_claimed(r) and (r["validation_status"] == "validated" or bool(r.get("forecast")))


def is_counted_plan(r: Row) -> bool:
    return r["fact_kind"] == "benefit" and r["scenario"] == "plan" and bool(r["benefit_counts"])


def is_actual_cost(r: Row, kind: str) -> bool:
    return r["fact_kind"] == "project_cost" and r["scenario"] == "actual" and r["capex_opex"] == kind
