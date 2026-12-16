"""Render the portable AI ROI SQL from parameters only (no demo imports)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Mapping, Sequence

from ..schemas import Signature, columns_for, load_statements

SQL_DIR = Path(__file__).resolve().parent / "sql"
TAG_BU, TAG_LINE = "business_unit", "business_line"
SOURCE_KEYS = ("ai_gateway_usage", "billing_usage", "list_prices", "external_model_spend")
_IDENT = re.compile(r"^[A-Za-z_][\w]*(\.[A-Za-z_][\w]*){0,2}$")
_PERIOD = re.compile(r"^\d{4}-\d{2}$")
_PATTERN = re.compile(r"^[a-z0-9][a-z0-9.-]*$")
# (substring of the model name -> model maker), first match wins: the maker of a hosted model (billing names the
# endpoint, not the maker), and of an external one before the source's provider (which may be a cloud, not the maker)
DEFAULT_PROVIDER_PATTERNS = (
    ("claude", "anthropic"), ("gpt", "openai"), ("gemini", "google"), ("gemma", "google"), ("llama", "meta"),
    ("grok", "xai"), ("kimi", "moonshot"), ("deepseek", "deepseek"), ("glm", "zhipu"), ("qwen", "alibaba"),
)


def _template(name: str) -> str:
    """A SQL file without its header comment, so the statement starts with its keyword."""
    lines = (SQL_DIR / name).read_text().splitlines(keepends=True)
    while lines and lines[0].startswith("--"):
        lines.pop(0)
    return "".join(lines)


def _lit(value: str) -> str:
    return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"


def _table(name: str) -> str:
    if not _IDENT.match(name):
        raise ValueError(f"not a table name: {name!r}")
    return name


def _key(value: str) -> str:
    """A tag key, rendered inside an existing '...' map lookup."""
    return _lit(value)[1:-1]


def _line_case(business_line_map: Mapping[str, str], expr: str = "line") -> str:
    if not business_line_map:
        return expr
    whens = " ".join(f"WHEN {_lit(k)} THEN {_lit(v)}" for k, v in sorted(business_line_map.items()))
    return f"CASE {expr} {whens} ELSE {expr} END"


def _line_known(business_line_map: Mapping[str, str], business_lines: Sequence[str] | None) -> str:
    """A business-line tag counts if, relabelled, it is one of ``business_lines`` (None: any)."""
    if business_lines is None:
        return "true"
    if not business_lines:
        raise ValueError("business_lines is empty; pass None to accept any business-line tag")
    expr = _line_case(business_line_map, "coalesce(l.svc_line, l.req_line)")
    return f"{expr} IN ({', '.join(_lit(x) for x in sorted(business_lines))})"


def _provider_case(patterns: Sequence[tuple[str, str]], expr: str = "model") -> str:
    """The maker a model name's first matching pattern names; NULL when none matches (or no model)."""
    if not patterns:
        raise ValueError("provider_patterns is empty")
    for sub, maker in patterns:
        if not (_PATTERN.match(sub) and _PATTERN.match(maker)):
            raise ValueError(f"provider pattern must be lowercase [a-z0-9.-]: {(sub, maker)!r}")
    whens = " ".join(f"WHEN lower({expr}) LIKE {_lit('%' + sub + '%')} THEN {_lit(maker)}" for sub, maker in patterns)
    return f"CASE {whens} END"


def _load(table: str, target: str, query: str, live: Signature | None) -> list[str]:
    """Load the query's rows into ``target``: overwritten in one commit, or created from the pinned DDL."""
    cols = ", ".join(f"`{c.name}`" for c in columns_for(table))
    return load_statements(table, _table(target), f"SELECT {cols} FROM (\n{query}\n)", live)


def render_token_ledger(target: str, live: Signature | None = None, **params) -> list[str]:
    """Statements that (re)build ``ai_roi_token_ledger`` at ``target``; see ``token_ledger_query``.

    ``live``: the target's current column signature (``schemas.live_signatures``), if it exists.
    """
    return _load("ai_roi_token_ledger", target, token_ledger_query(**params), live)


def token_ledger_query(sources: Mapping[str, str], project_table: str, org_table: str,
                       pt_endpoint_ids: Sequence[str] | None, business_line_map: Mapping[str, str],
                       grouping_tag_key: str, price_multiplier: Mapping[str, float],
                       open_period: str, business_lines: Sequence[str] | None = None,
                       close_day: int = 5,
                       provider_patterns: Sequence[tuple[str, str]] = DEFAULT_PROVIDER_PATTERNS) -> str:
    """The token spend ledger as one SELECT over the system tables.

    PT rows are found by the billing flag; ``pt_endpoint_ids`` adds endpoint ids
    for workspaces whose PT rows are not flagged. A BU tag counts only if it is a
    ``business_unit_id`` in ``org_table``; a business-line tag only if it is one of
    ``business_lines`` (after relabelling; None accepts any). Month M closes on day
    ``close_day`` of M+1: rows ingested by then count in M, later ones in the open month.
    ``provider_patterns``: (substring of the model name, maker) pairs that name a row's maker; an external model
    no pattern matches keeps the source's provider, anything else is ``other``.
    """
    missing = [k for k in SOURCE_KEYS if k not in sources]
    if missing:
        raise KeyError(f"sources missing {missing}")
    if not _PERIOD.match(open_period):
        raise ValueError(f"open_period must be YYYY-MM, got {open_period!r}")
    if not (isinstance(close_day, int) and 1 <= close_day <= 28):
        raise ValueError(f"close_day must be 1..28, got {close_day!r}")
    pt_override = ""
    if pt_endpoint_ids:
        ids = ", ".join(_lit(i) for i in pt_endpoint_ids)
        pt_override = f" OR b.usage_metadata.endpoint_id IN ({ids})"
    template = (SQL_DIR / "token_ledger.sql").read_text()
    return template.format(
        **{k: _table(sources[k]) for k in SOURCE_KEYS},
        project_table=_table(project_table), org_table=_table(org_table),
        pt_override=pt_override, line_known=_line_known(business_line_map, business_lines),
        tag_bu=_key(TAG_BU), tag_line=_key(TAG_LINE), tag_project=_key(grouping_tag_key),
        mult_hosted=float(price_multiplier.get("hosted", 1.0)),
        mult_pt=float(price_multiplier.get("pt", 1.0)),
        mult_external=float(price_multiplier.get("external", 1.0)),
        open_period=open_period, close_day=close_day,
        line_case=_line_case(business_line_map),
        provider_case=_provider_case(provider_patterns),
    )


ACCRUAL_ACCOUNT = "21000"                      # Accrued Liabilities
SOURCE_SYSTEM = "Unity Gateway"
VENDOR_DATABRICKS = "Databricks"
VENDOR_EXTERNAL = "External model providers (estimated)"     # provider estimates, trued up on invoice


def render_proposed_journals(target: str, live: Signature | None = None, **params) -> list[str]:
    """Statements that (re)build ``ai_roi_proposed_journals`` at ``target`` (``live`` as for the ledger)."""
    return _load("ai_roi_proposed_journals", target, proposed_journals_query(**params), live)


def proposed_journals_query(ledger_table: str, coa_table: str, open_period: str) -> str:
    """Accruals + M+1 reversals from the ledger, as one SELECT.

    Reads only ``ledger_table`` and ``coa_table`` (for ``account_id``); posts nothing.
    """
    if not _PERIOD.match(open_period):
        raise ValueError(f"open_period must be YYYY-MM, got {open_period!r}")
    template = (SQL_DIR / "proposed_journals.sql").read_text()
    return template.format(
        ledger_table=_table(ledger_table), coa_table=_table(coa_table),
        open_period=open_period, accrual_account=ACCRUAL_ACCOUNT,
        source_system=_key(SOURCE_SYSTEM), vendor_databricks=_key(VENDOR_DATABRICKS),
        vendor_external=_key(VENDOR_EXTERNAL),
    )


def render_facts_view(target: str, token_ledger: str, token_budget: str, benefits: str,
                      project_cost: str, project_table: str, dim_org: str, targets: str) -> str:
    """``CREATE OR REPLACE VIEW`` for ``ai_roi_facts`` (``targets``: ``ai_roi_targets``)."""
    names = dict(target=target, token_ledger=token_ledger, token_budget=token_budget, benefits=benefits,
                 project_cost=project_cost, project_table=project_table, dim_org=dim_org, targets=targets)
    return _template("facts_view.sql").format(**{k: _table(v) for k, v in names.items()})


def render_claims_view(target: str, benefits: str, submitted: str, decisions: str, gl: str, token_ledger: str,
                       project_table: str, ai_cost_gl_filter: str | None = None, open_period: str = "9999-12",
                       close_day: int = 5) -> str:
    """``CREATE OR REPLACE VIEW`` for ``ai_roi_claims``: loaded and submitted claims, finance's latest decision
    applied, each with its measured-change check from the GL (``gl``: ``gl_journal_entries``, net of the AI
    cost lines ``ai_cost_gl_filter`` picks, as the demo's GL aggregate)."""
    names = dict(target=target, benefits=benefits, submitted=submitted, decisions=decisions, gl=gl,
                 token_ledger=token_ledger, project_table=project_table)
    where = f"\n  WHERE NOT coalesce(({ai_cost_gl_filter}), false)" if ai_cost_gl_filter else ""
    return _template("claims_view.sql").format(gl_where=where, open_period=_lit(open_period), close_day=int(close_day),
                                               **{k: _table(v) for k, v in names.items()})


def render_metric_view(target: str, facts: str, materiality_usd: float = 1000.0,
                       coverage_threshold: float = 0.5) -> str:
    """``CREATE OR REPLACE VIEW ... WITH METRICS`` for ``mv_ai_roi`` over the facts view.

    Ratios are n/a below ``materiality_usd`` of token spend (and for negative spend); net AI
    return is n/a below ``coverage_threshold`` of spend whose projects have project cost.
    """
    return _template("metric_view.yaml.sql").replace("{target}", _table(target)) \
        .replace("{facts}", _table(facts)) \
        .replace("{materiality_usd}", repr(float(materiality_usd))) \
        .replace("{coverage_threshold}", repr(float(coverage_threshold)))
