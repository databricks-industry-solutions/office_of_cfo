"""Build reproducible per-industry AI ROI Genie space payloads (the CFO lens, on v2's ``mv_ai_roi``).

Builders never call workspace APIs; ``deploy.py`` does.

Run:  python3 genie/ai_roi/build.py [--catalog CATALOG] [all|industry ...]

Environment: CFO_CATALOG (default: office_of_cfo); CFO_GENERATED_DIR (default: generated/).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT / "data_generation") not in sys.path:
    sys.path.insert(0, str(ROOT / "data_generation"))

from ai_roi.engine import explain  # noqa: E402
from ai_roi.settings import load_settings  # noqa: E402
from industry_profiles import INDUSTRIES, profile  # noqa: E402  (the one industry list)

CATALOG = os.environ.get("CFO_CATALOG", "office_of_cfo")
# Where the built artifacts go. Defaults to the committed generated/ folder (built
# for the default catalog); scripts/setup.py points CFO_GENERATED_DIR at the bundle
# target's state directory so an install never rewrites committed files.
GENERATED = Path(os.environ["CFO_GENERATED_DIR"]) / "genie" if os.environ.get("CFO_GENERATED_DIR") \
    else HERE / "generated"
METRIC_VIEW_SQL = ROOT / "data_generation" / "ai_roi" / "portable" / "sql" / "metric_view.yaml.sql"
# what a project is called, as in the Overlay's groupingLabel / groupingNoun (a test keeps them in step)
GROUPING = {"capmarkets": ("desk", "desks")}


def grouping(industry: str) -> tuple[str, str]:
    return GROUPING.get(industry, ("project", "projects"))


def stable_id(industry: str, kind: str, name: str) -> str:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"office-of-cfo/ai-roi/{industry}/{kind}/{name}").hex


def sql_lines(sql: str) -> list[str]:
    lines = sql.strip().splitlines()
    return [line + "\n" for line in lines[:-1]] + [lines[-1]]


def metric_view_names() -> tuple[list[str], list[str]]:
    """Dimension and measure names, read from the metric view's YAML (so the space never drifts)."""
    text = METRIC_VIEW_SQL.read_text()
    dims, measures = text.split("measures:")
    return (re.findall(r"^  - name: (.+)$", dims, flags=re.MULTILINE),
            re.findall(r"^  - name: (.+)$", measures, flags=re.MULTILINE))


def measure_descriptions(industry: str) -> dict[str, str]:
    """The metric view's measures, as the engine's registry describes them (``explain.MEASURE_TEXT``), at the
    deployed parameters and in the industry's words."""
    g, gs = grouping(industry)
    values = explain.values(load_settings().params)
    copy = {"groupingLabel": g.capitalize(), "groupingNoun": gs, "bucketLabels": {}, "benefitTypeLabels": {},
            "customerFacingLabel": ""}
    return {name: explain.fill_copy(explain.render(text, values), copy) for name, text in explain.MEASURE_TEXT.items()}


def column_descriptions(industry: str) -> dict[str, str]:
    g, _ = grouping(industry)
    return {
        # dimensions
        "Period": "Month as 'YYYY-MM'. The latest month with token spend is the open period (still in close); "
                  "later months carry only budget and plan.",
        "Month": "First day of the month, as a date (for date filters and trends).",
        "Forecast Month": "True for months after the open period: only budget and plan rows.",
        "Business Unit": "Business unit name. 'Corporate' (Business Unit Id BU-900) holds token spend with no "
                         "business unit and shared project cost.",
        "Business Unit Id": "Stable business-unit id (BU-100 .. BU-900); BU-900 is Corporate.",
        "Region": "Region code of the business unit (AMER, EMEA, APAC, GLOBAL).",
        "Legal Entity": "Legal entity of the business unit.",
        "Business Line": "Business line, as in the GL.",
        "Project Code": f"The {g} code from the gateway tags; NULL is token spend with no {g} code.",
        "Project": f"The {g} name from the {g} register; NULL is token spend with no {g} code.",
        "Source": "Token spend source: 'hosted' (Databricks model serving), 'external' (other model providers, "
                  "their own estimate) or 'pt' (provisioned throughput). NULL on other facts.",
        "Attribution Method": "How token spend reached a business unit: service_tag, request_share or "
                              "unassigned.",
        "Benefit Type": "revenue_uplift, cost_reduction, productivity or losses_avoided.",
        "Benefit Subtype": "Productivity only: headcount_reduction, hiring_savings or time_saved.",
        "Evidence Level": "metered (measured in the books or source systems), attested (signed off by the "
                          "business owner), modelled (an estimate) or plan.",
        "Validation Status": "Finance review of a realised claim: validated, pending or rejected (the app says approved, pending, declined).",
        "Cost Category": f"{g.capitalize()} cost category: people, contractors_vendors, licences or platform.",
    } | measure_descriptions(industry)


def table_descriptions(industry: str) -> dict[str, str]:
    g, _ = grouping(industry)
    return {
        "ai_roi_project": f"The {g} register: name, go-live month (launch_period), owner, customer_facing, phase "
                          f"(build, ramp_up, run; NULL = derived from the go-live month and ramp_up_months). "
                          f"Join to an aggregated metric-view CTE on project_code.",
        "ai_roi_benefits": "One row per benefit claim (benefit_id): amount, evidence, validation status, who "
                           "validated it, flagged and flag_reason, affected GL account and its baseline. "
                           "scenario = 'realised' for claims, 'plan' for the business case.",
        "ai_roi_proposed_journals": "Proposed accrual and reversal journals for token spend, in the GL's "
                                    "journal-entry layout (amount positive, sign in dr_cr).",
        "ai_roi_token_ledger": "Token spend by month, business unit, project, source and model_service, with "
                               "tokens; usage_period differs from period after the close cut-off.",
        "ai_roi_settings": "Module settings as key/value; key 'open_period' is the month still in close.",
    }


def example_sql(industry: str) -> list[tuple[str, str, str]]:
    schema = f"{CATALOG}.{industry}_serving"
    mv = f"{schema}.mv_ai_roi"
    g, gs = grouping(industry)
    open_p = f"(SELECT value FROM {schema}.ai_roi_settings WHERE key = 'open_period')"
    # the last closed month: the one before the open period (the month in close is left out of "year to date", as
    # in the app, so spend and approved benefits cover the same months)
    closed_p = (f"(SELECT CASE WHEN right(value, 2) = '01' THEN concat(CAST(CAST(left(value, 4) AS INT) - 1 AS STRING), '-12') "
                f"ELSE concat(left(value, 4), '-', lpad(CAST(CAST(right(value, 2) AS INT) - 1 AS STRING), 2, '0')) END "
                f"FROM {schema}.ai_roi_settings WHERE key = 'open_period')")
    year_start = f"(SELECT concat(left({closed_p}, 4), '-01'))"
    ramp = load_settings().params.ramp_up_months
    ytd = f"WHERE `Period` BETWEEN {year_start}\n  AND {closed_p}"        # January of the last closed month's year on
    ytd_cte = ytd.replace("\n", "\n  ")                                   # ... indented inside a CTE
    return [
        (
            "What is our AI return year to date?",
            f"""SELECT ROUND(MEASURE(`AI OpEx`) + MEASURE(`AI CapEx`), 0) AS ai_spend_all_in_usd,
       ROUND(MEASURE(`Token Spend`), 0) AS token_spend_usd,
       ROUND(MEASURE(`Realised Benefits`), 0) AS realised_benefits_usd,
       ROUND(MEASURE(`Realised Benefits Floor`) / NULLIF(MEASURE(`Realised Benefits`), 0), 3)
         AS measured_or_signed_off_share,
       ROUND(MEASURE(`Net AI Return`), 0) AS net_ai_return_usd,
       ROUND(MEASURE(`Return on Tokens Used`), 3) AS return_on_token_spend
FROM {mv}
{ytd}""",
            "Year to date runs from January of the last closed month's year to the last closed month (the month "
            "before the open period in ai_roi_settings; the open period is still in close and is left out), never "
            "to current_date(). Quote return on token spend as a percentage.",
        ),
        (
            f"Which {gs} have a negative net AI return this year?",
            f"""WITH by_project AS (
  SELECT `Project` AS {g}, MEASURE(`Realised Benefits`) AS realised_benefits,
         MEASURE(`AI OpEx`) AS ai_opex, MEASURE(`AI CapEx`) AS ai_capex,
         MEASURE(`Net AI Return`) AS net_ai_return
  FROM {mv}
  {ytd_cte}
  GROUP BY ALL
)
SELECT coalesce({g}, 'No {g} code') AS {g}, ROUND(realised_benefits, 0) AS realised_benefits_usd,
       ROUND(ai_opex, 0) AS ai_opex_usd, ROUND(ai_capex, 0) AS ai_capex_usd,
       ROUND(net_ai_return, 0) AS net_ai_return_usd
FROM by_project
WHERE net_ai_return < 0
ORDER BY net_ai_return""",
            f"Filter on a measure only after aggregating in a CTE. A {g} in build is expected to be "
            "negative; check its phase in ai_roi_project before calling it a problem.",
        ),
        (
            "Which business units are over their token budget this year?",
            f"""WITH by_bu AS (
  SELECT `Business Unit` AS business_unit, MEASURE(`Token Spend`) AS token_spend,
         MEASURE(`Token Budget To Date`) AS token_budget
  FROM {mv}
  {ytd_cte}
  GROUP BY ALL
)
SELECT business_unit, ROUND(token_spend, 0) AS token_spend_usd, ROUND(token_budget, 0) AS token_budget_usd,
       ROUND(token_spend - token_budget, 0) AS variance_usd,
       ROUND((token_spend - token_budget) / NULLIF(token_budget, 0), 3) AS variance_share
FROM by_bu
ORDER BY variance_usd DESC""",
            "Compare token spend with Token Budget To Date, never with Token Budget (which includes forecast "
            "months). A positive variance is over budget.",
        ),
        (
            "Show token spend against budget by month.",
            f"""SELECT `Period` AS period, `Forecast Month` AS forecast_month,
       ROUND(MEASURE(`Token Spend`), 0) AS token_spend_usd,
       ROUND(MEASURE(`Token Budget`), 0) AS token_budget_usd
FROM {mv}
GROUP BY ALL
ORDER BY period""",
            "Forecast months have budget but no spend; say so rather than reporting them as under budget.",
        ),
        (
            f"Which {gs} are behind their benefits plan?",
            f"""WITH by_project AS (
  SELECT `Project` AS {g}, MEASURE(`Realised Benefits`) AS realised_benefits,
         MEASURE(`Planned Benefits To Date`) AS planned_benefits
  FROM {mv}
  {ytd_cte}
  GROUP BY ALL
)
SELECT {g}, ROUND(realised_benefits, 0) AS realised_benefits_usd,
       ROUND(planned_benefits, 0) AS planned_benefits_usd,
       ROUND(realised_benefits / NULLIF(planned_benefits, 0), 3) AS share_of_plan
FROM by_project
WHERE planned_benefits > 0
ORDER BY share_of_plan""",
            "Attainment is realised benefits over Planned Benefits To Date; under 50% is at risk, under 80% "
            "needs watching.",
        ),
        (
            "How solid are this year's benefits: how much is measured, and how much is still waiting for finance?",
            f"""SELECT ROUND(MEASURE(`Realised Benefits`), 0) AS approved_benefits_usd,
       ROUND(MEASURE(`Realised Benefits Floor`), 0) AS approved_metered_or_attested_usd,
       ROUND(MEASURE(`Realised Benefits Pending`), 0) AS pending_review_usd,
       ROUND(MEASURE(`Flagged Benefits`), 0) AS flagged_usd
FROM {mv}
{ytd}""",
            "Only approved claims count. Pending and flagged claims wait for finance's review; never add them in.",
        ),
        (
            "Which benefit claims are flagged, and why?",
            f"""SELECT b.benefit_id, b.period, p.project_name AS {g}, b.business_unit_id, b.benefit_type,
       b.evidence_level, ROUND(b.benefit_amount, 0) AS benefit_usd, b.affected_account,
       ROUND(b.baseline_amount, 0) AS baseline_usd, b.flag_reason, b.validation_status
FROM {schema}.ai_roi_benefits b
LEFT JOIN {schema}.ai_roi_project p ON p.project_code = b.project_code
WHERE b.scenario = 'realised' AND b.flagged
ORDER BY b.benefit_amount DESC""",
            "Claim-level detail comes from ai_roi_benefits; flagged claims never count until finance resolves "
            "them.",
        ),
        (
            f"How much token spend has no {g} code or no business unit?",
            f"""WITH by_bu AS (
  SELECT `Business Unit` AS business_unit, MEASURE(`Token Spend`) AS token_spend,
         MEASURE(`No-project Spend`) AS no_project_spend, MEASURE(`Unallocated Spend`) AS unallocated_spend
  FROM {mv}
  {ytd_cte}
  GROUP BY ALL
)
SELECT business_unit, ROUND(token_spend, 0) AS token_spend_usd,
       ROUND(no_project_spend, 0) AS no_{g}_code_usd,
       ROUND(no_project_spend / NULLIF(token_spend, 0), 3) AS no_{g}_code_share,
       ROUND(unallocated_spend, 0) AS unallocated_usd
FROM by_bu
WHERE no_project_spend > 0 OR unallocated_spend > 0
ORDER BY no_project_spend + unallocated_spend DESC""",
            f"Unallocated spend sits at Corporate (BU-900); spend with no {g} code still counts for its business "
            "unit. Tagging is the fix for both.",
        ),
        (
            "What is the return on token spend by business unit, on measured benefits only?",
            f"""WITH by_bu AS (
  SELECT `Business Unit` AS business_unit, MEASURE(`Token Spend`) AS token_spend,
         MEASURE(`Return on Tokens Used`) AS return_all,
         MEASURE(`Return on Tokens Used Floor`) AS return_floor
  FROM {mv}
  {ytd_cte}
  GROUP BY ALL
)
SELECT business_unit, ROUND(token_spend, 0) AS token_spend_usd,
       ROUND(return_all, 3) AS return_on_token_spend, ROUND(return_floor, 3) AS return_measured_only
FROM by_bu
ORDER BY return_floor""",
            "NULL means n/a (token spend below the materiality threshold); report it as n/a, never as zero.",
        ),
        (
            "Show the monthly AI spend and benefits trend.",
            f"""SELECT `Month` AS month,
       ROUND(MEASURE(`Token Spend`), 0) AS token_spend_usd,
       ROUND(MEASURE(`AI OpEx`) - MEASURE(`Token Spend`), 0) AS other_opex_usd,
       ROUND(MEASURE(`AI CapEx`), 0) AS ai_capex_usd,
       ROUND(MEASURE(`Realised Benefits`), 0) AS realised_benefits_usd
FROM {mv}
WHERE NOT `Forecast Month`
GROUP BY ALL
ORDER BY month""",
            "All-in AI spend is token spend + other OpEx + CapEx. The open period is still in close.",
        ),
        (
            "Which models drive token spend this year?",
            f"""SELECT model_service, source, ROUND(SUM(amount_usd), 0) AS token_spend_usd, SUM(tokens) AS tokens
FROM {schema}.ai_roi_token_ledger
WHERE period BETWEEN {year_start}
  AND {closed_p}
GROUP BY ALL
ORDER BY token_spend_usd DESC""",
            "Model detail is only in ai_roi_token_ledger (the metric view has no model dimension).",
        ),
        (
            f"Which {gs} are still in build or ramp-up?",
            f"""WITH register AS (
  SELECT p.project_code, p.project_name, p.launch_period, p.owner, p.phase,
         coalesce(p.ramp_up_months, {ramp}) AS ramp_up_months,
         (CAST(left(o.value, 4) AS INT) * 12 + CAST(right(o.value, 2) AS INT))
           - (CAST(left(p.launch_period, 4) AS INT) * 12 + CAST(right(p.launch_period, 2) AS INT)) AS months_live
  FROM {schema}.ai_roi_project p
  CROSS JOIN {schema}.ai_roi_settings o
  WHERE o.key = 'open_period'
), phased AS (
  SELECT project_code, project_name, launch_period, owner, phase, ramp_up_months, months_live,
         coalesce(phase, CASE WHEN months_live < 0 THEN 'build'
                              WHEN months_live < ramp_up_months THEN 'ramp_up' ELSE 'run' END) AS current_phase
  FROM register
)
SELECT project_code, project_name AS {g}, launch_period AS go_live, owner, current_phase AS phase,
       CASE WHEN phase IS NULL THEN 'from the go-live month' ELSE 'from the register' END AS phase_source,
       greatest(months_live, 0) AS months_live, ramp_up_months
FROM phased
WHERE current_phase <> 'run'
ORDER BY launch_period""",
            "The register's phase wins; without one, the phase follows from the go-live month and the ramp-up "
            "months (build before go-live, ramp-up until the ramp-up months have passed, then run).",
        ),
        (
            "What will we accrue for AI token spend in the open period?",
            f"""SELECT vendor, account_code, business_unit_id,
       ROUND(SUM(CASE WHEN dr_cr = 'D' THEN amount ELSE -amount END), 0) AS net_debit_usd
FROM {schema}.ai_roi_proposed_journals
WHERE period = {open_p} AND journal_kind = 'accrual'
GROUP BY ALL
ORDER BY net_debit_usd DESC""",
            "Proposed journals are not yet posted; amounts are positive with the sign in dr_cr.",
        ),
    ]


def build_space(industry: str) -> dict:
    if industry not in INDUSTRIES:
        raise ValueError(f"Unsupported industry: {industry}")
    schema = f"{CATALOG}.{industry}_serving"
    mv = f"{schema}.mv_ai_roi"
    label, (g, gs) = profile(industry)["label"], grouping(industry)
    s = load_settings()
    examples = example_sql(industry)
    descriptions = column_descriptions(industry)
    metric_view = {
        "identifier": mv,
        "description": [
            f"Governed AI ROI measures for {label}: AI spend, realised benefits and their return, by month, "
            f"business unit and {g}. Read every measure with MEASURE()."
        ],
        "column_configs": [
            {"column_name": name, "description": [descriptions[name]], "enable_format_assistance": True}
            for name in sorted(n for part in metric_view_names() for n in part)
        ],
    }
    tables = [
        {"identifier": f"{schema}.{name}", "description": [description]}
        for name, description in sorted(table_descriptions(industry).items())
    ]
    text = [
        "## PURPOSE\n",
        f"- Answer CFO questions about AI spend, realised benefits and their return for {label}, using {mv}.\n",
        "\n## MONTHS\n",
        "- `Period` is 'YYYY-MM'. The open period (ai_roi_settings, key 'open_period') is the latest month with "
        "token spend and is still in close; say so when it is in the answer.\n",
        "- 'This year' and 'year to date' end at the last closed month (the month before the open period, which is "
        "still in close and left out of them, as in the app); 'this quarter' and 'last month' are relative to the "
        "open period too, never to current_date().\n",
        "- Months after the open period (`Forecast Month`) hold only budget and plan.\n",
        "\n## REQUIRED SEMANTICS\n",
        "- Read every measure with MEASURE(). Never SUM a measure, never put a measure in WHERE or GROUP BY, and "
        "never recompute a ratio from its parts.\n",
        "- Never join the metric view directly: aggregate it in a CTE with GROUP BY ALL, then join or filter "
        "the CTE.\n",
        "- AI spend (all-in) = AI OpEx + AI CapEx. AI OpEx already includes token spend; other OpEx = AI OpEx - "
        "Token Spend. Net AI return deducts AI OpEx, not CapEx.\n",
        "- Return on Tokens Used is (realised benefits - token spend) / token spend; the app calls it 'Return on "
        "token spend'. Quote it as a percentage (1.5 = +150%).\n",
        f"- NULL means n/a, never zero: return on token spend is n/a below ${s.params.materiality_usd:,.0f} of token "
        f"spend; net AI return is n/a when under {s.params.coverage_threshold:.0%} of token spend belongs "
        f"to {gs} with their other cost recorded.\n",
        "- Realised benefits are the claims finance has approved. Pending and flagged claims wait for review and "
        "never count; rejected claims never count. Hours saved and losses avoided are context only. Revenue "
        "uplift counts at margin.\n",
        "- Compare actuals with Token Budget To Date and Planned Benefits To Date, which stop at the open period. "
        "Token spend above budget is a positive variance.\n",
        f"- A NULL `Project` is token spend with no {g} code; Business Unit Id BU-900 (Corporate) holds "
        "unallocated spend and shared cost. Show them, but never rank them with the "
        f"{gs}.\n",
        "\n## ANSWER STYLE\n",
        "- Lead with the number, then the window and the scope (business unit, region or "
        f"{g}).\n",
        "- Round USD to whole dollars (thousands or millions for totals) and percentages to whole points.\n",
        "- When quoting benefits, say how much is metered or attested (Realised Benefits Floor) and how much is "
        "still pending finance's review.\n",
    ]
    sample_questions = [question for question, _, _ in examples[:6]]
    example_items = [{
        "id": stable_id(industry, "example", question),
        "question": [question], "sql": sql_lines(sql), "usage_guidance": [guidance],
    } for question, sql, guidance in examples]
    benchmarks = []
    for question, sql, _ in examples:
        for prompt in (question, f"For {label}, {question[0].lower() + question[1:]}"):
            benchmarks.append({
                "id": stable_id(industry, "benchmark", prompt),
                "question": [prompt],
                "answer": [{"format": "SQL", "content": sql_lines(sql)}],
            })
    return {
        "version": 2,
        "config": {"sample_questions": [{
            "id": stable_id(industry, "sample", question), "question": [question],
        } for question in sample_questions]},
        "data_sources": {"metric_views": [metric_view], "tables": tables},
        "instructions": {
            "text_instructions": [{
                "id": stable_id(industry, "instruction", "semantic"), "content": text,
            }],
            "example_question_sqls": sorted(example_items, key=lambda item: item["id"]),
        },
        "benchmarks": {"questions": sorted(benchmarks, key=lambda item: item["id"])},
    }


def write_space(industry: str) -> Path:
    output = GENERATED / f"{industry}.serialized_space.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(build_space(industry), indent=2) + "\n")
    sql_dir = GENERATED / industry / "sql"
    sql_dir.mkdir(parents=True, exist_ok=True)
    for old in sql_dir.glob("e*.sql"):
        old.unlink()
    for index, (_, sql, _) in enumerate(example_sql(industry), 1):
        (sql_dir / f"e{index}.sql").write_text(sql.strip() + "\n")
    return output


def main() -> None:
    global CATALOG
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", default=CATALOG, help=f"Catalog name (default: {CATALOG})")
    parser.add_argument("industry", nargs="*", choices=(*INDUSTRIES, "all"),
                        help="industries to process (default: all)")
    args = parser.parse_args()
    CATALOG = args.catalog
    selected = INDUSTRIES if not args.industry or "all" in args.industry else tuple(args.industry)
    for industry in selected:
        print(write_space(industry))


if __name__ == "__main__":
    main()
