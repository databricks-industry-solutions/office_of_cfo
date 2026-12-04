"""The v1 AI ROI objects (no dependencies, so read-only tools can import it without pandas).

Live in prod until cutover (``ai_roi_semantic.py`` on main); v2 never writes them.
"""
V1_OBJECTS = frozenset({
    "fact_ai_daily", "fact_usage_daily", "fact_value_event", "fact_investment_event", "fact_invocation",
    "fact_budget", "dim_org_unit", "dim_use_case", "dim_model", "dim_allocation_policy",
    "dim_attribution_policy", "dim_reorganisation", "ai_roi_metric_registry", "mv_ai_roi",
})
V1_MARKER = "fact_ai_daily"          # v1 is live while this table exists
RELEASE_MARKER = "ai_roi_release"     # written by cutover.py once v1 is retired
STAGING_METRIC_VIEW = "mv_ai_roi_v2"  # v2's metric view next to v1's until release; cutover drops it
V1_TABLES = V1_OBJECTS - {"mv_ai_roi"}   # the name mv_ai_roi carries on into v2
# v1's metric-view measures and dimensions that v2's mv_ai_roi doesn't have (Month, Business Unit and
# Total Tokens carry on): a dashboard or Genie space naming one still expects v1's view
V1_METRIC_NAMES = frozenset({
    "Token Run Cost", "Amortised Build Cost", "Allocated Build Cost", "Fully Loaded Cost", "Realised Value All",
    "Realised Value Proven", "Net Value", "Profitability Index", "Profitability Index Proven", "Requests",
    "Revenue per Mtok", "Token Cost per Mtok", "Fully Loaded Cost per Mtok",
    "Use Case", "Market", "Model", "Environment",
})


def markers_sql(serving: str) -> str:
    """Which of the two markers ``serving`` (``catalog.schema``) has, one table name per row."""
    catalog, schema = serving.split(".")
    return (f"SELECT table_name FROM {catalog}.information_schema.tables WHERE table_schema = '{schema}' "
            f"AND table_name IN ('{V1_MARKER}', '{RELEASE_MARKER}')")


def v2_released(markers: set[str]) -> bool:
    """Fail closed: only after cutover's marker exists and v1's marker table is gone.

    A principal that cannot see a table gets no row for it, so "no v1 marker" alone could
    mean "no privilege"; requiring the release marker as well never replaces v1's live view.
    """
    return RELEASE_MARKER in markers and V1_MARKER not in markers
