"""Seed the AI ROI module (v2) for one industry: build, validate, write, derive, grant.

Reads the industry's GL, chart of accounts and org (read only); writes only the
module's own objects: ``{raw}.sys_*``, ``{raw}.ai_roi_*``, ``{serving}.ai_roi_*``
and, once v1 is retired, ``{serving}.mv_ai_roi``.

Tables already on the contract are overwritten in one commit each, so readers never
see an empty table; a table whose columns differ is recreated from its pinned DDL.
"""
from __future__ import annotations

from typing import Callable, Mapping

import pandas as pd

from .demo.benefits import COUNTED_SUBTYPES, build_benefits
from .demo.budget import build_token_budget
from .demo.gl import GL_AGG_SQL, gl_aggregates_from_rows
from .demo.registers import FIRST_PERIOD, HORIZON, _periods, build_project_cost, build_project_register
from .demo.system_tables import OPEN_PERIOD, build_system_tables
from .portable.render import (render_claims_view, render_facts_view, render_metric_view, render_proposed_journals,
                              render_token_ledger)
from .schemas import LIVE_COLUMNS_SQL, ddl, live_signatures
from .settings import AiRoiSettings, load_settings
from .v1 import STAGING_METRIC_VIEW, markers_sql, v2_released
from .writer import to_arrow, write_frames

RAW_FRAMES = ("sys_ai_gateway_usage", "sys_billing_usage", "sys_list_prices", "sys_external_model_spend",
              "ai_roi_truth_ledger")
SERVING_FRAMES = ("ai_roi_project", "ai_roi_project_cost", "ai_roi_benefits", "ai_roi_token_budget",
                  "ai_roi_settings", "ai_roi_targets")
TTM = (_periods(FIRST_PERIOD, OPEN_PERIOD)[-12], OPEN_PERIOD)


def gl_agg_sql(close: str, ai_cost_gl_filter: str | None) -> str:
    """The GL aggregate, net of AI cost lines where the customer's GL has them."""
    sql = GL_AGG_SQL.format(close=close)
    if ai_cost_gl_filter:
        # coalesce: a line where the filter is NULL (e.g. no vendor) is not an AI cost line
        sql = sql.replace("\nGROUP BY", f"\nWHERE NOT coalesce(({ai_cost_gl_filter}), false)\nGROUP BY", 1)
    return sql


def settings_frame(s: AiRoiSettings, seeded_at: str | None = None) -> pd.DataFrame:
    """``seeded_at`` (UTC, ISO): the app ignores sign-off activity older than the seed that reset the demo."""
    rows = {**s.params.to_kv(),
            "open_period": OPEN_PERIOD, "close_day": s.close_day, "grouping_tag_key": s.grouping_tag_key,
            "pricing_basis": "list price x price_multiplier",
            **{f"price_multiplier.{k}": v for k, v in sorted(s.price_multiplier.items())},
            # a full seed applies the parameters with everything else
            **({"seeded_at": seeded_at, "params_applied_at": seeded_at} if seeded_at else {})}
    return pd.DataFrame({"key": list(rows), "value": [str(v) for v in rows.values()]})


def targets_frame(s: AiRoiSettings, project_codes: set[str] | None = None) -> pd.DataFrame:
    """``ai_roi_targets`` from the config: the default, then business units and the industry's own projects
    (the config holds every industry's project codes). The config sets returns (2.0 = +200%); the table holds
    $ of benefits per $1 of token spend (3.0), which the facts view multiplies token spend by."""
    t = s.targets
    rows = [("default", "*", t.default_return + 1),
            *(("business_unit", k, v + 1) for k, v in sorted(t.business_units.items())),
            *(("project", k, v + 1) for k, v in sorted(t.projects.items())
              if project_codes is None or k in project_codes)]
    return pd.DataFrame(rows, columns=["target_level", "target_key", "target_ratio"])


def build_frames(industry: str, gl: pd.DataFrame, s: AiRoiSettings,
                 business_line_map: Mapping[str, str], seeded_at: str | None = None) -> dict[str, pd.DataFrame]:
    bl_map = dict(business_line_map)
    frames = build_system_tables(industry, gl, s.grouping_tag_key, bl_map, cache=False)
    tl = frames["ai_roi_truth_ledger"]
    frames["ai_roi_project"] = build_project_register(industry, bl_map)
    frames["ai_roi_project_cost"] = build_project_cost(industry, tl, bl_map)
    frames["ai_roi_benefits"] = build_benefits(industry, gl, tl, bl_map)
    frames["ai_roi_token_budget"] = build_token_budget(industry, tl, bl_map)
    frames["ai_roi_settings"] = settings_frame(s, seeded_at)
    frames["ai_roi_targets"] = targets_frame(s, set(frames["ai_roi_project"].project_code))
    return frames


def _live(query: Callable[[str], list], schema_fq: str):
    catalog, schema = schema_fq.split(".")
    return live_signatures(query(LIVE_COLUMNS_SQL.format(catalog=catalog, schema=schema)))


def metric_view_allowed(query: Callable[[str], list], serving: str) -> bool:
    """Only after cutover (see ``v1.v2_released``): never replaces v1's live view."""
    return v2_released({r[0] for r in query(markers_sql(serving))})


def validate_frames(frames: Mapping[str, pd.DataFrame], gl: pd.DataFrame) -> None:
    """In-memory checks before any write: a failure leaves the previous tables in place."""
    problems = []
    for name, df in frames.items():
        try:
            to_arrow(name, df)
        except (ValueError, TypeError, KeyError) as e:
            problems.append(f"{name}: {e}")
    tl = frames["ai_roi_truth_ledger"]
    if not (tl[~tl.bu_assigned].business_unit_id == "BU-900").all():
        problems.append("unallocated token spend outside BU-900")
    b = frames["ai_roi_benefits"]
    if not b.benefit_id.is_unique:
        problems.append("benefit_id not unique")
    if int(b.flagged.sum()) != 1:
        problems.append(f"{int(b.flagged.sum())} flagged claims (expected 1)")
    if int((b.validation_status == "rejected").sum()) != 1:
        problems.append("expected exactly one rejected claim")
    real = b[(b.scenario == "realised") & (b.validation_status != "rejected") & b.period.between(*TTM)]
    amt = real.benefit_amount.astype(float)
    counted = real.benefit_type.isin(["revenue_uplift", "cost_reduction"]) | real.benefit_subtype.isin(COUNTED_SUBTYPES)
    ttm_gl = gl[gl.period.between(*TTM)]
    opex = float(ttm_gl[ttm_gl.account_code.str.startswith("6")].amount.sum())
    salaries = float(ttm_gl[ttm_gl.account_code == "60000"].amount.sum())
    if amt[counted].sum() > 0.07 * opex:
        problems.append(f"benefits {amt[counted].sum():,.0f} above 7% of opex ({0.07 * opex:,.0f})")
    people = amt[real.benefit_subtype.isin(COUNTED_SUBTYPES)].sum()
    if people > 0.03 * salaries:
        problems.append(f"people-cost benefits {people:,.0f} above 3% of salaries ({0.03 * salaries:,.0f})")
    pc, reg = frames["ai_roi_project_cost"], frames["ai_roi_project"]
    if set(pc.project_code) != set(reg[reg.has_project_cost].project_code):
        problems.append("project cost rows don't match has_project_cost")
    lines = set(gl.business_line)                  # the industry's GL: relabelled in the seed's copy
    for name in ("ai_roi_truth_ledger", "ai_roi_project", "ai_roi_project_cost", "ai_roi_benefits",
                 "ai_roi_token_budget"):
        unknown = set(frames[name].business_line.dropna()) - lines
        if unknown:
            problems.append(f"{name}: business lines not in the GL {sorted(unknown)}")
    tg = frames["ai_roi_targets"]
    if (tg.target_level == "default").sum() != 1:
        problems.append("ai_roi_targets needs exactly one default target")
    unknown = set(tg[tg.target_level == "business_unit"].target_key) - set(gl.business_unit_id)
    if unknown:
        problems.append(f"targets for business units not in the GL {sorted(unknown)}")
    if set(frames["ai_roi_token_budget"].period) != set(_periods(FIRST_PERIOD, HORIZON)):
        problems.append("token budget does not cover the calendar range")
    if problems:
        raise ValueError("AI ROI build failed validation:\n  " + "\n  ".join(problems))


def seed_ai_roi(industry: str, dst: Mapping[str, str], run: Callable[[str], object],
                query: Callable[[str], list], files_api, settings: AiRoiSettings | None = None) -> None:
    """Rebuild the AI ROI module for ``industry`` in its schemas ``dst`` (raw / close / serving / ops)."""
    from industry_profiles import profile          # demo seed only; the portable SQL gets the map as data
    s = settings or load_settings()
    raw, close, serving = dst["raw"], dst["close"], dst["serving"]
    bl_map = profile(industry)["business_line"]

    gl = gl_aggregates_from_rows(query(gl_agg_sql(close, s.ai_cost_gl_filter)))
    seeded_at = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ")
    frames = build_frames(industry, gl, s, bl_map, seeded_at)
    validate_frames(frames, gl)

    live_raw, live_serving = _live(query, raw), _live(query, serving)
    write_frames({k: frames[k] for k in RAW_FRAMES}, raw, raw, run, files_api, live_raw)
    write_frames({k: frames[k] for k in SERVING_FRAMES}, serving, raw, run, files_api, live_serving)

    ledger = f"{serving}.ai_roi_token_ledger"
    for stmt in render_token_ledger(
            target=ledger, live=live_serving.get("ai_roi_token_ledger"), sources=dict(s.render_sources(raw)),
            project_table=f"{serving}.ai_roi_project", org_table=f"{close}.dim_org",
            business_lines=sorted(set(gl.business_line)), pt_endpoint_ids=s.pt_endpoints.get(industry),
            business_line_map=bl_map, grouping_tag_key=s.grouping_tag_key,
            price_multiplier=dict(s.price_multiplier), open_period=OPEN_PERIOD, close_day=s.close_day,
            provider_patterns=s.provider_patterns):
        run(stmt)
    for stmt in render_proposed_journals(target=f"{serving}.ai_roi_proposed_journals",
                                         live=live_serving.get("ai_roi_proposed_journals"), ledger_table=ledger,
                                         coa_table=f"{close}.chart_of_accounts", open_period=OPEN_PERIOD):
        run(stmt)
    # claims entered in the app and finance's decisions are app-written demo state: the seed starts them
    # afresh, empty
    decisions, claims = f"{serving}.ai_roi_benefit_decisions", f"{serving}.ai_roi_claims"
    submitted = f"{serving}.ai_roi_submitted_benefits"
    run(ddl("ai_roi_benefit_decisions", decisions))
    run(ddl("ai_roi_submitted_benefits", submitted))
    run(render_claims_view(target=claims, benefits=f"{serving}.ai_roi_benefits", submitted=submitted,
                           decisions=decisions, gl=f"{close}.gl_journal_entries", token_ledger=ledger,
                           project_table=f"{serving}.ai_roi_project", ai_cost_gl_filter=s.ai_cost_gl_filter,
                           open_period=OPEN_PERIOD, close_day=s.close_day))
    facts = f"{serving}.ai_roi_facts"
    run(render_facts_view(target=facts, token_ledger=ledger, token_budget=f"{serving}.ai_roi_token_budget",
                          benefits=claims, project_cost=f"{serving}.ai_roi_project_cost",
                          project_table=f"{serving}.ai_roi_project", dim_org=f"{close}.dim_org",
                          targets=f"{serving}.ai_roi_targets"))

    catalog = serving.split(".")[0]
    # v1's mv_ai_roi is live until cutover: until then v2's metric view is the pre-release copy, so
    # Genie and the dashboards can be tried on the warehouse (cutover drops the copy)
    released = metric_view_allowed(query, serving)
    target = f"{serving}.{'mv_ai_roi' if released else STAGING_METRIC_VIEW}"
    run(render_metric_view(target=target, facts=facts, materiality_usd=s.params.materiality_usd,
                           coverage_threshold=s.params.coverage_threshold))
    if not released:
        print(f"    {STAGING_METRIC_VIEW}: pre-release copy (mv_ai_roi waits for cutover.py)")

    for principal in s.grant_principals:
        run(f"GRANT USE CATALOG ON CATALOG {catalog} TO `{principal}`")
        run(f"GRANT USE SCHEMA ON SCHEMA {serving} TO `{principal}`")
        run(f"GRANT SELECT ON SCHEMA {serving} TO `{principal}`")
        run(f"GRANT MODIFY ON TABLE {decisions} TO `{principal}`")      # the sign-off workflow appends
        run(f"GRANT MODIFY ON TABLE {submitted} TO `{principal}`")      # ... and so does claim entry
    tl = frames["ai_roi_truth_ledger"]
    print(f"    ai_roi: {len(frames['ai_roi_project'])} projects, token spend "
          f"${float(tl.amount_usd.astype(float).sum()):,.0f}, {len(frames['ai_roi_benefits'])} benefit rows")


# --- params-only deploy -----------------------------------------------------------------------------------
def apply_params(industry: str, dst: Mapping[str, str], run: Callable[[str], object],
                 query: Callable[[str], list], files_api, settings: AiRoiSettings | None = None,
                 now: str | None = None) -> list[str]:
    """Apply ``config/ai_roi.yaml``'s parameters and targets to ``industry`` without a reseed.

    Rewrites ``ai_roi_settings`` (its parameter keys, and ``params_applied_at``), ``ai_roi_targets`` and the metric
    view (its n/a thresholds are rendered into its SQL), and nothing else. Every other key stays as the live table
    has it: ``open_period`` and ``seeded_at`` (the close and the sign-off trail don't move), and the data
    preparation's keys, which only a reseed changes (a difference from the config is reported, not applied).
    Returns the objects written."""
    s = settings or load_settings()           # the parameters are validated here, before anything is written
    raw, close, serving = dst["raw"], dst["close"], dst["serving"]
    live = {str(k): str(v) for k, v in query(f"SELECT key, value FROM {serving}.ai_roi_settings")}
    if "open_period" not in live:
        raise ValueError(f"{serving}.ai_roi_settings is not seeded: run --ai-roi-only first")
    config = {"close_day": str(s.close_day), "grouping_tag_key": s.grouping_tag_key,
              **{f"price_multiplier.{k}": str(v) for k, v in s.price_multiplier.items()}}
    for k, v in config.items():
        if live.get(k) is not None and _num(live[k]) != _num(v):
            print(f"    NOTE {industry}: {k} is {live[k]} in the warehouse and {v} in the config; "
                  "it changes the data, so only --ai-roi-only applies it")
    rows = {**live, **s.params.to_kv(),
            "params_applied_at": now or pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ")}
    settings_df = pd.DataFrame({"key": list(rows), "value": list(rows.values())})
    projects = {r[0] for r in query(f"SELECT project_code FROM {serving}.ai_roi_project")}
    targets = targets_frame(s, projects)
    units = {r[0] for r in query(f"SELECT business_unit_id FROM {close}.dim_org")}
    unknown = set(targets[targets.target_level == "business_unit"].target_key) - units
    if (targets.target_level == "default").sum() != 1 or unknown:
        raise ValueError(f"ai_roi_targets: needs exactly one default and only known business units ({sorted(unknown)})")

    frames = {"ai_roi_settings": settings_df, "ai_roi_targets": targets}
    write_frames(frames, serving, raw, run, files_api, _live(query, serving))
    target = f"{serving}.{'mv_ai_roi' if metric_view_allowed(query, serving) else STAGING_METRIC_VIEW}"
    run(render_metric_view(target=target, facts=f"{serving}.ai_roi_facts", materiality_usd=s.params.materiality_usd,
                           coverage_threshold=s.params.coverage_threshold))
    return [f"{serving}.ai_roi_settings", f"{serving}.ai_roi_targets", target]


def _num(v: str):
    try:
        return float(v)
    except ValueError:
        return v
