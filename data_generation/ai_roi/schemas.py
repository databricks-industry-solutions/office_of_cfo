"""The AI ROI table contract (layer 1 -> layer 2) and the synthetic system-table shapes.

``AI_ROI_TABLES`` is what the API reads. ``SYSTEM_TABLES`` mirrors the columns
the pipeline needs from the real ``system.*`` tables; the demo writes them as
``{raw}.sys_<name>``.
"""
from __future__ import annotations

import re
from typing import NamedTuple

import pyarrow as pa


class Col(NamedTuple):
    name: str
    type: str
    nullable: bool
    comment: str = ""


_TOKEN_LEDGER = [
    Col("period", "STRING", False, "Seed period the cost is recognised in"),
    Col("usage_period", "STRING", False, "Period the usage happened; differs after the cut-off"),
    Col("business_unit_id", "STRING", False, "BU-900 when bu_assigned is false"),
    Col("business_line", "STRING", False, "Relabelled business-line name"),
    Col("project_code", "STRING", True, "NULL = no project code"),
    Col("bu_assigned", "BOOLEAN", False),
    Col("project_assigned", "BOOLEAN", False),
    Col("account_code", "STRING", False, "50000 customer-facing, 67000 internal"),
    Col("source", "STRING", False, "hosted | external | pt"),
    Col("method", "STRING", False, "service_tag | request_share | unassigned"),
    Col("model_service", "STRING", True),
    Col("model", "STRING", True, "Hosted: the Databricks endpoint name; external: the maker's model id; "
                                 "NULL = a PT endpoint with no traffic that month"),
    Col("provider", "STRING", True, "Model maker, lowercase (anthropic, openai, google, ...)"),
    Col("tokens", "BIGINT", True),
    Col("amount_usd", "DECIMAL(18,2)", False),
]

AI_ROI_TABLES: dict[str, list[Col]] = {
    "ai_roi_project": [
        Col("project_code", "STRING", False),
        Col("project_name", "STRING", False),
        Col("launch_period", "STRING", False, "Go-live month (e.g. the asset-under-construction capitalisation date)"),
        Col("customer_facing", "BOOLEAN", False),
        Col("business_line", "STRING", True, "Default business line when the tags carry none (relabelled name)"),
        Col("has_project_cost", "BOOLEAN", False, "Behind the Project Cost Coverage measure"),
        Col("owner", "STRING", True),
        Col("expected_services", "ARRAY<STRING>", True),
        Col("phase", "STRING", True, "build | ramp_up | run, as the PMO sets it (e.g. SAP PS user status or PPM "
                                     "phase); NULL = derived from launch_period and the ramp-up months"),
        Col("ramp_up_months", "INT", True, "Months from go-live to full benefits, from the business case; "
                                           "NULL = the status.ramp_up_months setting"),
    ],
    "ai_roi_token_ledger": _TOKEN_LEDGER,
    "ai_roi_truth_ledger": _TOKEN_LEDGER,
    "ai_roi_proposed_journals": [
        # gl_journal_entries layout, so the export loads into a GL as-is
        Col("je_id", "STRING", False, "Natural key: period, kind, BU, account, vendor, line hash"),
        Col("je_line", "INT", False),
        Col("period", "STRING", False),
        Col("entry_date", "DATE", False),
        Col("account_code", "STRING", False),
        Col("account_id", "BIGINT", True, "From chart_of_accounts, as in the GL"),
        Col("business_unit_id", "STRING", False),
        Col("business_line", "STRING", False),
        Col("dr_cr", "STRING", False, "D | C"),
        Col("amount", "DECIMAL(18,2)", False, "Always positive; sign is in dr_cr"),
        Col("source_system", "STRING", False),
        Col("description", "STRING", False),
        Col("vendor", "STRING", False, "Databricks | External model providers (estimated)"),
        Col("prior_period", "STRING", True, "Usage month of a prior-period correction; NULL otherwise"),
        # ledger link
        Col("journal_kind", "STRING", False, "accrual | reversal"),
        Col("reverses_je_id", "STRING", True),
        Col("ledger_period", "STRING", False, "Ledger period the journal comes from"),
    ],
    "ai_roi_project_cost": [
        Col("period", "STRING", False),
        Col("project_code", "STRING", True),
        Col("business_unit_id", "STRING", False),
        Col("business_line", "STRING", False),
        Col("is_shared", "BOOLEAN", False, "True: no single BU, sits at BU-900"),
        Col("cost_category", "STRING", False, "people | contractors_vendors | licences | platform"),
        Col("capex_opex", "STRING", False, "capex | opex"),
        Col("gl_account", "STRING", False),
        Col("scenario", "STRING", False, "plan | actual"),
        Col("amount_usd", "DECIMAL(18,2)", False),
    ],
    "ai_roi_benefits": [
        Col("benefit_id", "STRING", False, "Stable id per claim, for validation and audit"),
        Col("period", "STRING", False),
        Col("project_code", "STRING", False),
        Col("business_unit_id", "STRING", False),
        Col("business_line", "STRING", False),
        Col("benefit_type", "STRING", False, "revenue_uplift | cost_reduction | losses_avoided | productivity"),
        Col("benefit_subtype", "STRING", True, "productivity only: headcount_reduction | hiring_savings | time_saved"),
        Col("scenario", "STRING", False, "plan | realised"),
        Col("evidence_level", "STRING", False, "metered | attested | modelled | plan"),
        Col("revenue_amount", "DECIMAL(18,2)", True),
        Col("margin_rate", "DECIMAL(9,6)", True),
        Col("benefit_amount", "DECIMAL(18,2)", False,
            "Margin for uplift; reduction amount; FTE x loaded cost for headcount / hiring; 0 for time saved"),
        Col("fte", "DECIMAL(9,2)", True),
        Col("hours", "DECIMAL(18,2)", True),
        Col("affected_account", "STRING", True),
        Col("baseline_amount", "DECIMAL(18,2)", True),
        Col("flagged", "BOOLEAN", False),
        Col("flag_reason", "STRING", True),
        Col("validation_status", "STRING", True, "realised: pending | validated | rejected; null on plan"),
        Col("validated_by", "STRING", True),
        Col("validated_at", "TIMESTAMP", True),
        Col("validation_note", "STRING", True),
    ],
    # claims entered in the app by project owners (realised, pending); the seed resets it
    "ai_roi_submitted_benefits": [],               # = ai_roi_benefits + who submitted it (filled below)
    # finance's decisions on realised claims, appended by the app's sign-off workflow (the seed resets it)
    "ai_roi_benefit_decisions": [
        Col("decision_id", "STRING", False),
        Col("benefit_id", "STRING", False),
        Col("decision", "STRING", False, "validated | rejected"),
        Col("benefit_amount", "DECIMAL(18,2)", False, "As approved: the claim's amount, or finance's change"),
        Col("evidence_level", "STRING", False, "As approved: metered | attested | modelled"),
        Col("note", "STRING", True),
        Col("decided_by", "STRING", False),
        Col("decided_at", "TIMESTAMP", False),
    ],
    "ai_roi_token_budget": [
        Col("period", "STRING", False),
        Col("business_unit_id", "STRING", False),
        Col("business_line", "STRING", False),
        Col("project_code", "STRING", True),
        Col("account_code", "STRING", False),
        Col("row_kind", "STRING", False, "project | no_project | expected_unallocated"),
        Col("budget_usd", "DECIMAL(18,2)", False),
    ],
    "ai_roi_settings": [
        Col("key", "STRING", False),
        Col("value", "STRING", False),
    ],
    "ai_roi_targets": [
        Col("target_level", "STRING", False, "default | business_unit | project"),
        Col("target_key", "STRING", False, "Business unit id or project code; '*' for the default"),
        Col("target_ratio", "DOUBLE", False, "$ of approved benefits per $1 of token spend (3.0: a +200% return on token spend)"),
    ],
}

AI_ROI_TABLES["ai_roi_submitted_benefits"] = AI_ROI_TABLES["ai_roi_benefits"] + [
    Col("submitted_by", "STRING", False, "Who entered the claim in the app"),
    Col("submitted_at", "TIMESTAMP", False),
]

# Pinned from DESCRIBE on the real tables (the demo workspace, 2026-10-20), keeping
# only the columns the pipeline or the Operations tab needs. Every system column is
# nullable, as in the real tables.
def _sys(*cols: tuple[str, str]) -> list[Col]:
    return [Col(n, t, True) for n, t in cols]


SYSTEM_TABLES: dict[str, list[Col]] = {
    # system.ai_gateway.usage: one row per request
    "ai_gateway_usage": _sys(
        ("request_id", "STRING"), ("event_time", "TIMESTAMP"),
        ("endpoint_id", "STRING"), ("endpoint_name", "STRING"),
        ("endpoint_tags", "MAP<STRING,STRING>"),
        ("destination_type", "STRING"), ("destination_name", "STRING"), ("destination_model", "STRING"),
        ("requester", "STRING"), ("requester_type", "STRING"), ("api_type", "STRING"),
        ("request_tags", "MAP<STRING,STRING>"),
        ("input_tokens", "BIGINT"), ("output_tokens", "BIGINT"), ("total_tokens", "BIGINT"),
        ("token_details", "STRUCT<cache_read_input_tokens: BIGINT, cache_creation_input_tokens: BIGINT, "
                          "output_reasoning_tokens: BIGINT>"),
        ("status_code", "INT"), ("latency_ms", "BIGINT"),
        ("service_type", "STRING"), ("service_id", "STRING"), ("service_name", "STRING"),
        ("service_tags", "MAP<STRING,STRING>"),
    ),
    # system.billing.usage: MODEL_SERVING rows (pay-per-token via the gateway, and PT capacity)
    "billing_usage": _sys(
        ("record_id", "STRING"), ("sku_name", "STRING"), ("cloud", "STRING"),
        ("usage_start_time", "TIMESTAMP"), ("usage_end_time", "TIMESTAMP"), ("usage_date", "DATE"),
        ("custom_tags", "MAP<STRING,STRING>"),
        ("usage_unit", "STRING"), ("usage_quantity", "DECIMAL(38,18)"),
        ("usage_metadata", "STRUCT<endpoint_name: STRING, endpoint_id: STRING, "
                           "ai_gateway: STRUCT<endpoint_name: STRING, endpoint_id: STRING, "
                           "destination_id: STRING, destination_model: STRING>>"),
        ("record_type", "STRING"), ("ingestion_date", "DATE"), ("billing_origin_product", "STRING"),
        ("product_features", "STRUCT<serving_type: STRING, model_serving: STRUCT<offering_type: STRING>>"),
        ("usage_type", "STRING"),
    ),
    # system.billing.list_prices
    "list_prices": _sys(
        ("price_start_time", "TIMESTAMP"), ("price_end_time", "TIMESTAMP"),
        ("sku_name", "STRING"), ("cloud", "STRING"), ("currency_code", "STRING"), ("usage_unit", "STRING"),
        ("pricing", "STRUCT<default: DECIMAL(38,18), effective_list: STRUCT<default: DECIMAL(38,18)>>"),
    ),
    # system.ai_gateway.external_model_spend: hourly estimated USD per dimension combination
    "external_model_spend": _sys(
        ("record_id", "STRING"), ("usage_date", "DATE"),
        ("usage_start_time", "TIMESTAMP"), ("usage_end_time", "TIMESTAMP"), ("ingestion_date", "DATE"),
        ("usage_metadata", "STRUCT<provider: STRING, model: STRING, endpoint_id: STRING, endpoint_name: STRING, "
                           "destination_id: STRING, destination_name: STRING>"),
        ("custom_tags", "STRUCT<endpoint_tags: MAP<STRING,STRING>, request_tags: MAP<STRING,STRING>>"),
        ("usage_unit", "STRING"), ("usage_quantity", "DECIMAL(38,18)"),
    ),
}


def columns_for(table: str) -> list[Col]:
    """Columns of an ``ai_roi_*`` table or a ``sys_*`` synthetic system table."""
    if table in AI_ROI_TABLES:
        return AI_ROI_TABLES[table]
    if table.startswith("sys_") and table[4:] in SYSTEM_TABLES:
        return SYSTEM_TABLES[table[4:]]
    raise KeyError(f"{table} is not part of the AI ROI contract")


def ddl(table: str, fq: str) -> str:
    def col(c: Col) -> str:
        s = f"`{c.name}` {c.type}"
        if not c.nullable:
            s += " NOT NULL"
        if c.comment:
            s += " COMMENT '" + c.comment.replace("'", "\\'") + "'"
        return s
    return f"CREATE OR REPLACE TABLE {fq} (" + ", ".join(col(c) for c in columns_for(table)) + ")"


Signature = tuple[tuple[str, str, bool, str], ...]


def _norm_type(t: str) -> str:
    return re.sub(r"[\s`]", "", t).lower()


def signature(table: str) -> Signature:
    """The contract's (name, type, nullable, comment) per column, comparable with ``LIVE_COLUMNS_SQL``."""
    return tuple((c.name, _norm_type(c.type), c.nullable, c.comment) for c in columns_for(table))


# one query per schema: the live columns of the module's tables, to compare with ``signature``
LIVE_COLUMNS_SQL = """SELECT table_name, column_name, full_data_type, is_nullable, coalesce(comment, '')
FROM {catalog}.information_schema.columns
WHERE table_schema = '{schema}' AND (table_name LIKE 'ai\\\\_roi\\\\_%' OR table_name LIKE 'sys\\\\_%')
ORDER BY table_name, ordinal_position"""


def live_signatures(rows) -> dict[str, Signature]:
    """``LIVE_COLUMNS_SQL`` rows -> {table: signature}."""
    out: dict[str, list] = {}
    for table, name, dtype, nullable, comment in rows:
        out.setdefault(table, []).append((name, _norm_type(dtype), str(nullable).upper() == "YES",
                                          comment or ""))
    return {t: tuple(cols) for t, cols in out.items()}


def load_statements(table: str, fq: str, select: str, live: Signature | None) -> list[str]:
    """Statements that load ``select`` (contract columns, any order) into ``fq``.

    One ``INSERT OVERWRITE`` (a single commit: readers see the old rows or the new,
    never an empty table) when the live table already has the contract's columns;
    otherwise the pinned DDL first. ``live`` is the target's ``live_signatures`` entry.
    """
    stmts = [] if live == signature(table) else [ddl(table, fq)]
    return stmts + [f"INSERT OVERWRITE {fq} BY NAME {select}"]


_SIMPLE = {"STRING": pa.string(), "BIGINT": pa.int64(), "INT": pa.int32(), "BOOLEAN": pa.bool_(),
           "DOUBLE": pa.float64(), "DATE": pa.date32(), "TIMESTAMP": pa.timestamp("us", tz="UTC")}


def _split_top(s: str, sep: str) -> list[str]:
    """Split on ``sep`` outside angle brackets and parentheses."""
    parts, depth, cur = [], 0, ""
    for ch in s:
        depth += ch in "<("
        depth -= ch in ">)"
        if ch == sep and depth == 0:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += ch
    parts.append(cur.strip())
    return parts


def parse_type(spark: str) -> pa.DataType:
    """Spark SQL type text -> Arrow type (STRING, DECIMAL(p,s), ARRAY<>, MAP<,>, STRUCT<a: T, ...>)."""
    t = spark.strip()
    up = t.upper()
    if up in _SIMPLE:
        return _SIMPLE[up]
    if m := re.fullmatch(r"DECIMAL\((\d+),\s*(\d+)\)", up):
        return pa.decimal128(int(m[1]), int(m[2]))
    if up.startswith("ARRAY<") and t.endswith(">"):
        return pa.list_(parse_type(t[6:-1]))
    if up.startswith("MAP<") and t.endswith(">"):
        k, v = _split_top(t[4:-1], ",")
        return pa.map_(parse_type(k), parse_type(v))
    if up.startswith("STRUCT<") and t.endswith(">"):
        fields = []
        for part in _split_top(t[7:-1], ","):
            name, typ = part.split(":", 1)
            fields.append((name.strip().strip("`"), parse_type(typ)))
        return pa.struct(fields)
    raise ValueError(f"unsupported Spark type: {spark}")


def arrow_schema(table: str) -> pa.Schema:
    return pa.schema([pa.field(c.name, parse_type(c.type), nullable=c.nullable) for c in columns_for(table)])
