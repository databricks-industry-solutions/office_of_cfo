"""Build valid, reproducible AI/BI dashboard JSON for one or all industries (the CFO lens, on v2's ``mv_ai_roi``).

Builders never call workspace APIs; ``deploy.py`` does.

Run:  python3 aibi/ai_roi/build.py [--catalog CATALOG] [all|industry ...]

Environment: CFO_CATALOG (default: office_of_cfo); CFO_GENERATED_DIR (default: generated/).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE.parents[1] / "data_generation") not in sys.path:
    sys.path.insert(0, str(HERE.parents[1] / "data_generation"))

from industry_profiles import INDUSTRIES, profile  # noqa: E402  (the one industry list)

CATALOG = os.environ.get("CFO_CATALOG", "office_of_cfo")
# Where the built artifacts go. Defaults to the committed generated/ folder (built
# for the default catalog); scripts/setup.py points CFO_GENERATED_DIR at the bundle
# target's state directory so an install never rewrites committed files.
GENERATED = Path(os.environ["CFO_GENERATED_DIR"]) / "aibi" if os.environ.get("CFO_GENERATED_DIR") \
    else HERE / "generated"
# what a project is called, as in the Overlay's groupingLabel (a test keeps it in step)
GROUPING = {"capmarkets": "Desk"}

USD = {"type": "number-currency", "currencyCode": "USD", "abbreviation": "compact",
       "decimalPlaces": {"type": "max", "places": 1}}
USD0 = {"type": "number-currency", "currencyCode": "USD", "decimalPlaces": {"type": "exact", "places": 0}}
PCT = {"type": "number-percent", "decimalPlaces": {"type": "max", "places": 0}}

# The app's AI ROI series colours (lib/aiRoiPalette.ts), in the order the charts use them:
# token spend, other OpEx, CapEx, then benefits (ink) and plan (grey).
PALETTE = ["#3179C9", "#9DBDE8", "#6E5BC7", "#1F2937", "#64748B", "#5B6676", "#C3C9D2"]
DS = "ds_ai_roi"


def field(name: str, expression: str) -> dict:
    return {"name": name, "expression": expression}


def m(name: str) -> str:
    return f"MEASURE(`{name}`)"


# every figure the dashboard shows: field name -> (expression, display name, format)
FIGURES: dict[str, tuple[str, str, dict]] = {
    "ai_spend": (f"{m('AI OpEx')} + {m('AI CapEx')}", "AI spend (all-in)", USD),
    "token_spend": (m("Token Spend"), "Token spend", USD),
    "token_spend_actual": (f"NULLIF({m('Token Spend')}, 0)", "Token spend", USD),
    "other_opex": (f"{m('AI OpEx')} - {m('Token Spend')}", "Other OpEx", USD),
    "ai_capex": (m("AI CapEx"), "AI CapEx", USD),
    "token_budget": (m("Token Budget"), "Token budget", USD),
    "token_budget_to_date": (m("Token Budget To Date"), "Token budget (to date)", USD),
    "budget_variance": (f"{m('Token Spend')} - {m('Token Budget To Date')}", "Over (+) / under budget", USD),
    "budget_variance_share": (f"({m('Token Spend')} - {m('Token Budget To Date')}) / "
                              f"NULLIF({m('Token Budget To Date')}, 0)", "Token spend vs budget", PCT),
    "realised": (m("Realised Benefits"), "Approved benefits", USD),
    "realised_actual": (f"CASE WHEN {m('Token Spend')} <> 0 THEN {m('Realised Benefits')} END",
                        "Approved benefits", USD),
    "planned": (m("Planned Benefits"), "Planned benefits", USD),
    "planned_to_date": (m("Planned Benefits To Date"), "Planned benefits (to date)", USD),
    "plan_share": (f"{m('Realised Benefits')} / NULLIF({m('Planned Benefits To Date')}, 0)", "Of plan", PCT),
    "floor_share": (f"{m('Realised Benefits Floor')} / NULLIF({m('Realised Benefits')}, 0)",
                    "Measured or signed off", PCT),
    "awaiting_review": (f"{m('Realised Benefits Pending')} + {m('Flagged Benefits')}", "Awaiting finance review", USD),
    "net_ai_return": (m("Net AI Return"), "Net AI return", USD),
    "rotu": (m("Return on Tokens Used"), "Return on token spend", PCT),
    "no_project": (m("No-project Spend"), "No project code", USD),
    "unallocated": (m("Unallocated Spend"), "Unallocated", USD),
}


def fig(name: str) -> dict:
    return field(name, FIGURES[name][0])


def query(fields: list[dict], order: str | None = None, direction: str = "ASC") -> list[dict]:
    q = {"datasetName": DS, "fields": fields, "disaggregated": False}
    if order:
        q["orders"] = [{"direction": direction, "expression": FIGURES[order][0] if order in FIGURES else order}]
    return [{"name": "main_query", "query": q}]


def frame(title: str, description: str) -> dict:
    return {"showTitle": True, "title": title, "showDescription": True, "description": description}


def counter(name: str, figure: str, description: str) -> dict:
    _, title, fmt = FIGURES[figure]
    return {
        "name": name,
        "queries": query([fig(figure)]),
        "spec": {"version": 2, "widgetType": "counter",
                 "encodings": {"value": {"fieldName": figure, "displayName": title, "format": fmt}},
                 "frame": frame(title, description)},
    }


MONTH = field("monthly(Month)", 'DATE_TRUNC("MONTH", `Month`)')
MONTH_X = {"fieldName": "monthly(Month)", "displayName": "Month", "scale": {"type": "temporal"},
           "axis": {"title": "Month"}}


def series(names: list[str]) -> list[dict]:
    return [{"fieldName": n, "displayName": FIGURES[n][1]} for n in names]


def monthly_chart(name: str, widget_type: str, names: list[str], title: str, description: str,
                  stacked: bool = False) -> dict:
    spec = {
        "version": 3, "widgetType": widget_type,
        "encodings": {"x": MONTH_X, "y": {"scale": {"type": "quantitative"}, "format": USD,
                                          "axis": {"title": "USD"}, "fields": series(names)}},
        "frame": frame(title, description),
    }
    if stacked:
        spec["mark"] = {"layout": "stack"}
    return {"name": name, "queries": query([MONTH] + [fig(n) for n in names], 'DATE_TRUNC("MONTH", `Month`)'),
            "spec": spec}


def table(name: str, key: tuple[str, str], names: list[str], order: str, title: str, description: str,
          direction: str = "ASC") -> dict:
    column, label = key
    columns = [{"fieldName": column, "displayName": label}] + [
        {"fieldName": n, "displayName": FIGURES[n][1], "format": FIGURES[n][2]} for n in names]
    return {"name": name,
            "queries": query([field(column, f"`{column}`")] + [fig(n) for n in names], order, direction),
            "spec": {"version": 2, "widgetType": "table", "encodings": {"columns": columns},
                     "frame": frame(title, description)}}


def build_dashboard(industry: str) -> dict:
    if industry not in INDUSTRIES:
        raise ValueError(f"Unsupported industry: {industry}")
    metric_view = f"{CATALOG}.{industry}_serving.mv_ai_roi"
    label = profile(industry)["label"]
    grouping = GROUPING.get(industry, "Project")
    g = grouping.lower()
    layout: list[dict] = []

    def add(widget: dict, x: int, y: int, width: int, height: int) -> None:
        layout.append({"widget": widget, "position": {"x": x, "y": y, "width": width, "height": height}})

    add({"name": "header", "multilineTextboxSpec": {"lines": [
        f"# AI ROI — {label}\n", "\n",
        f"AI spend, realised benefits and their return, from `{metric_view}`. ",
        "Only claims finance has **approved** count as benefits; pending and flagged claims wait for review. "
        "The latest month with spend is still in close. Budget and plan are compared **to date** (up to that "
        "month); later months show the forward plan only. ",
        "n/a (blank) means a figure would mislead: return on token spend below the materiality threshold, net "
        f"AI return where too little spend has its {g} cost recorded.",
    ]}}, 0, 0, 12, 3)

    for i, (name, column, title, kind) in enumerate((
        ("filter-business-unit", "Business Unit", "Business unit", "filter-multi-select"),
        ("filter-region", "Region", "Region", "filter-multi-select"),
        ("filter-project", "Project", grouping, "filter-multi-select"),
        ("filter-month", "Month", "Months", "filter-date-range-picker"),
    )):
        query_name = f"q_{column.lower().replace(' ', '_')}"
        add({
            "name": name,
            "queries": [{"name": query_name, "query": {
                "datasetName": DS, "fields": [field(column, f"`{column}`")], "disaggregated": False}}],
            "spec": {"version": 2, "widgetType": kind,
                     "encodings": {"fields": [{"fieldName": column, "displayName": title,
                                               "queryName": query_name}]},
                     "frame": {"showTitle": True, "title": title}},
        }, 3 * i, 3, 3, 2)

    for i, (name, figure, description) in enumerate((
        ("kpi-ai-spend", "ai_spend", "Token spend + other OpEx + AI CapEx"),
        ("kpi-realised-benefits", "realised", "Claims finance has approved: uplift at margin, cost reduction, "
                                              "headcount and hiring"),
        ("kpi-net-ai-return", "net_ai_return", "Realised benefits − AI OpEx (CapEx not deducted)"),
        ("kpi-return-on-token-spend", "rotu", "(Realised benefits − token spend) ÷ token spend"),
    )):
        add(counter(name, figure, description), 3 * i, 5, 3, 3)
    for i, (name, figure, description) in enumerate((
        ("kpi-budget-variance", "budget_variance_share", "Token spend against the budget to date; "
                                                         "positive is over budget"),
        ("kpi-plan-attainment", "plan_share", "Realised benefits ÷ planned benefits to date"),
        ("kpi-measured-share", "floor_share", "Share of realised benefits metered or attested"),
        ("kpi-awaiting-review", "awaiting_review", "Pending and flagged claims: not counted until finance "
                                                   "approves them"),
    )):
        add(counter(name, figure, description), 3 * i, 8, 3, 3)

    add(monthly_chart("spend-by-month", "bar", ["token_spend", "other_opex", "ai_capex"], "AI spend by month",
                      "All-in AI spend, stacked: token spend, other OpEx and AI CapEx.", stacked=True), 0, 11, 6, 6)
    add(monthly_chart("benefits-vs-plan", "line", ["realised_actual", "planned"], "Benefits against plan by month",
                      "Realised benefits up to the month in close; the plan runs on through the forecast."),
        6, 11, 6, 6)
    add(monthly_chart("token-spend-vs-budget", "line", ["token_spend_actual", "token_budget"],
                      "Token spend against budget by month",
                      "Spend up to the month in close; the budget runs on through the forecast."), 0, 17, 6, 6)
    add({
        "name": "benefits-by-type",
        "queries": query([field("Benefit Type", "`Benefit Type`"), fig("realised"), fig("planned_to_date")],
                         "realised", "DESC"),
        "spec": {"version": 3, "widgetType": "bar", "mark": {"layout": "group"},
                 "encodings": {
                     "x": {"scale": {"type": "quantitative"}, "format": USD, "axis": {"title": "USD"},
                           "fields": series(["realised", "planned_to_date"])},
                     "y": {"fieldName": "Benefit Type", "displayName": "Benefit type",
                           "scale": {"type": "categorical", "sort": {"by": "query-order"}},
                           "axis": {"title": "Benefit type"}}},
                 "frame": frame("Benefits by type against plan",
                                "Hours saved and losses avoided are context only and never counted.")},
    }, 6, 17, 6, 6)

    add(table("project-detail", ("Project", grouping),
              ["ai_spend", "token_spend", "realised", "planned_to_date", "plan_share", "net_ai_return", "rotu",
               "floor_share"], "net_ai_return", f"By {g}",
              f"Worst net AI return first. A blank {g} is token spend with no {g} code; a {g} still in build "
              "is expected to be negative."), 0, 23, 12, 8)
    add(table("business-unit-detail", ("Business Unit", "Business unit"),
              ["token_spend", "token_budget_to_date", "budget_variance", "no_project", "unallocated", "realised",
               "net_ai_return", "rotu"], "budget_variance", "By business unit",
              "Largest overspend first. Unallocated spend sits at Corporate; tagging is the fix.", "DESC"),
        0, 31, 12, 7)

    return {
        "datasets": [{"name": DS, "displayName": f"AI ROI ({label})", "asset_name": metric_view}],
        "pages": [{"name": "overview", "displayName": "Overview", "pageType": "PAGE_TYPE_CANVAS",
                   "layoutVersion": "GRID_V1", "layout": layout}],
        "uiSettings": {"theme": {
            "canvasBackgroundColor": {"light": "#F6F5F2", "dark": "#101217"},
            "widgetBackgroundColor": {"light": "#FFFFFF", "dark": "#1E232B"},
            "fontColor": {"light": "#1E232B", "dark": "#F6F5F2"},
            "selectionColor": {"light": "#3179C9", "dark": "#9DBDE8"},
            "visualizationColors": PALETTE,
            "widgetHeaderAlignment": "LEFT", "widgetCornerRadius": 8,
        }},
    }


def write_dashboard(industry: str) -> Path:
    out = GENERATED / f"{industry}.dashboard.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(build_dashboard(industry), indent=2) + "\n")
    return out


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
        print(write_dashboard(industry))


if __name__ == "__main__":
    main()
