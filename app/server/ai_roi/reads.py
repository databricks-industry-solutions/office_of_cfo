"""The v2 module's SQL. Reads only ``{SRV}.ai_roi_*``, ``{SRV}.income_statement`` (revenue),
``{CLOSE}.dim_org`` and the GL's business lines; never ``mv_ai_roi``, never writes.

Every literal comes from a validated ``Selection`` (see ``selection.where``).
"""
from __future__ import annotations

import re
import time

from ..config import CLOSE_FQ, SRV_FQ, current_industry
from ..warehouse import query
from .errors import Unavailable

# a missing table or schema, as Databricks (error class) and DuckDB (the local test warehouse) say it
_MISSING = ("TABLE_OR_VIEW_NOT_FOUND", "SCHEMA_NOT_FOUND", "Catalog Error: Table with name")
_NOT_SEEDED_TTL = 60.0                     # seconds an industry stays "not seeded" before asking again
_not_seeded: dict[str, float] = {}
_RELEASED_TTL = 300.0                      # seconds a "released?" answer is kept
_released: dict[str, tuple[float, bool]] = {}
_BOOLS = {"bu_assigned", "benefit_counts", "flagged", "project_has_cost", "has_project_cost",
          "customer_facing", "project_assigned", "is_shared", "prior_period_correction", "shared_project_cost",
          "decided_in_app"}
_NUMS = {"amount", "amount_usd", "benefit_amount", "budget_usd", "revenue_amount", "margin_rate", "fte",
         "hours", "baseline_amount", "measured_headroom", "submitted_amount", "target_ratio"}
_INTS = {"tokens", "je_line", "account_id", "ramp_up_months"}

# the facts view aggregated to the grain every derived metric needs (no model service / method; the model and
# its maker for the model mix: a service usually runs one model, so they add few rows)
FACT_KEYS = ("period", "fact_kind", "scenario", "business_unit_id", "business_line", "project_code",
             "account_code", "source", "model", "provider", "bu_assigned", "benefit_type", "benefit_subtype",
             "benefit_counts",
             "evidence_level", "validation_status", "flagged", "capex_opex", "budget_row_kind",
             "project_has_cost", "prior_period_correction", "shared_project_cost")


def _q(sql: str) -> list[dict]:
    ind = current_industry()
    if time.monotonic() - _not_seeded.get(ind, -1e9) < _NOT_SEEDED_TTL:
        raise Unavailable("AI ROI data not seeded in this industry")
    try:
        return query(sql)
    except Exception as e:  # noqa: BLE001 - classify, then re-raise
        if any(m in str(e) for m in _MISSING):
            _not_seeded[ind] = time.monotonic()
            raise Unavailable("AI ROI data not seeded in this industry") from e
        raise


def _typed(rows: list[dict]) -> list[dict]:
    """The statement API returns strings; give the known columns their types."""
    out = []
    for r in rows:
        t = dict(r)
        for k, v in r.items():
            if v is None:
                continue
            if k in _BOOLS:
                t[k] = v if isinstance(v, bool) else str(v).lower() == "true"
            elif k in _NUMS:
                t[k] = float(v)
            elif k in _INTS:
                t[k] = int(float(v))
        out.append(t)
    return out


def forget_not_seeded() -> None:
    """Drop the short "not seeded" memory (after a seed, or between tests)."""
    _not_seeded.clear()
    _released.clear()


def released() -> bool:
    """Cutover has run here: v2's ``mv_ai_roi`` (and so the Genie space and dashboard built on it) is live.

    cutover.py writes ``ai_roi_release`` only after v1's tables are gone. Fails closed: a table the app
    cannot read, or any error, counts as not released.
    """
    ind = current_industry()
    at, ok = _released.get(ind, (-1e9, False))
    if time.monotonic() - at < _RELEASED_TTL:
        return ok
    try:
        # one attempt (no retries on a missing table); the answer is kept for _RELEASED_TTL
        ok = bool(query(f"SELECT count(*) AS n FROM {SRV_FQ}.ai_roi_release", use_cache=False))
    except Exception:  # noqa: BLE001 - not there (or not readable) yet
        ok = False
    _released[ind] = (time.monotonic(), ok)
    return ok


def _org_q(sql: str) -> list[dict]:
    """Org reads fail closed: no fallback to the baseline org."""
    try:
        rows = query(sql)
    except Exception as e:  # noqa: BLE001
        raise Unavailable("the industry's org can't be read", code="org") from e
    if not rows:
        raise Unavailable("the industry's org is empty", code="org")
    return rows


def settings_rows() -> list[dict]:
    return _q(f"SELECT key, value FROM {SRV_FQ}.ai_roi_settings")


def org_units() -> list[dict]:
    return _org_q(f"SELECT business_unit_id, business_unit_name, region, legal_entity_id, legal_entity_name "
                  f"FROM {CLOSE_FQ}.dim_org ORDER BY business_unit_id")


def business_lines() -> list[str]:
    """The industry's (relabelled) business lines, as the global scope picker lists them."""
    rows = _org_q(f"SELECT DISTINCT business_line FROM {CLOSE_FQ}.gl_journal_entries "
                  f"WHERE business_line IS NOT NULL ORDER BY business_line")
    return [r["business_line"] for r in rows]


_PROJECT_COLS = "project_code, project_name, launch_period, customer_facing, business_line, has_project_cost, owner"


def projects() -> list[dict]:
    try:
        return _typed(_q(f"SELECT {_PROJECT_COLS}, phase, ramp_up_months FROM {SRV_FQ}.ai_roi_project "
                         f"ORDER BY project_code"))
    except Unavailable:
        raise
    except Exception as e:  # noqa: BLE001 - a register seeded before the phase columns (21 Oct): derive phases
        if not any(m in str(e) for m in ("phase", "ramp_up_months")):
            raise
        rows = _typed(_q(f"SELECT {_PROJECT_COLS} FROM {SRV_FQ}.ai_roi_project ORDER BY project_code"))
        return [{**r, "phase": None, "ramp_up_months": None} for r in rows]


# columns a facts view built before them lacks: targets (23 Oct), the model and its maker (29 Oct). Such a view
# reads without them, as None, until the industry is reseeded
_LATER_COLS = ("target_ratio", "model", "provider")


def _unresolved(col: str, message: str) -> bool:
    """The error says ``col`` is the column that can't be resolved (Databricks' UNRESOLVED_COLUMN, maybe qualified;
    DuckDB's binder). Only that sentence counts: the same error also lists suggested columns, which may name the
    others."""
    return bool(re.search(rf"name `(?:[^`]+`\.`)*{col}` cannot be resolved|column \"{col}\" not found", message))


def facts(where: str) -> list[dict]:
    """``ai_roi_facts`` for the selection, every period, at ``FACT_KEYS`` grain (plus the row's return target,
    which a unit and project fix)."""
    cols = [*FACT_KEYS, "target_ratio"]
    missing: list[str] = []
    while True:
        keys = ", ".join(c for c in cols if c not in missing)
        try:
            rows = _typed(_q(f"SELECT {keys}, sum(amount_usd) AS amount, sum(tokens) AS tokens "
                             f"FROM {SRV_FQ}.ai_roi_facts{where} GROUP BY {keys}"))
            return [{**r, **{c: None for c in missing}} for r in rows] if missing else rows
        except Unavailable:
            raise
        except Exception as e:  # noqa: BLE001 - a facts view built before a later column: read without it
            gone = [c for c in _LATER_COLS if c not in missing and _unresolved(c, str(e))]
            if not gone:
                raise
            missing += gone


def project_units() -> list[dict]:
    """Where each project has spend or approved benefits: (project, business unit, business line), so the project
    picker can grey out the projects an entity has no figures for."""
    return _q(f"SELECT DISTINCT project_code, business_unit_id, business_line FROM {SRV_FQ}.ai_roi_facts "
              f"WHERE project_code IS NOT NULL AND scenario IN ('actual', 'realised') AND amount_usd <> 0")


def targets() -> list[dict]:
    """``ai_roi_targets`` (none before the seed that adds them)."""
    try:
        return _typed(_q(f"SELECT target_level, target_key, target_ratio FROM {SRV_FQ}.ai_roi_targets "
                         f"ORDER BY target_level, target_key"))
    except Unavailable:
        raise
    except Exception:  # noqa: BLE001 - not seeded yet
        return []


def revenue(where: str) -> list[dict]:
    """Revenue per period for an entity scope: the income statement's revenue line only."""
    cond = f"{where} AND line_id = 'revenue'" if where else " WHERE line_id = 'revenue'"
    return _typed(_q(f"SELECT period, sum(amount) AS amount FROM {SRV_FQ}.income_statement{cond} "
                     f"GROUP BY period"))


def data_start() -> str | None:
    """The first seed month with token spend in the industry (months before it have no data)."""
    rows = _q(f"SELECT min(period) AS first FROM {SRV_FQ}.ai_roi_token_ledger")
    return rows[0]["first"] if rows and rows[0].get("first") else None


def benefit_rows(where: str) -> list[dict]:
    """Claim-level benefits as finance has decided them (``ai_roi_claims``), joined to the org for scope."""
    return _typed(_q(f"SELECT b.*, o.region, o.legal_entity_id FROM {SRV_FQ}.ai_roi_claims b "
              f"LEFT JOIN {CLOSE_FQ}.dim_org o ON o.business_unit_id = b.business_unit_id{where} "
              f"ORDER BY b.period, b.benefit_id"))


def ledger_rows(where: str) -> list[dict]:
    return _typed(_q(f"SELECT l.*, o.region, o.legal_entity_id FROM {SRV_FQ}.ai_roi_token_ledger l "
              f"LEFT JOIN {CLOSE_FQ}.dim_org o ON o.business_unit_id = l.business_unit_id{where} "
              f"ORDER BY l.period, l.business_unit_id, l.business_line, l.project_code, l.account_code, "
              f"l.source, l.method, l.model_service"))


def journal_rows(where: str) -> list[dict]:
    return _typed(_q(f"SELECT j.*, o.region, o.legal_entity_id FROM {SRV_FQ}.ai_roi_proposed_journals j "
              f"LEFT JOIN {CLOSE_FQ}.dim_org o ON o.business_unit_id = j.business_unit_id{where} "
              f"ORDER BY j.period, j.je_id, j.je_line"))
