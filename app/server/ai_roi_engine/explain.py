"""The explanations: one entry per figure and term, the n/a reasons, the Methodology sections, the metric-view
measures' descriptions and the Needs attention texts, with the formatters that render them.

Two kinds of placeholder:

- **Parameter placeholders**, ``{name:fmt}``, are filled here with the industry's configured values: ``name`` is a
  ``Params`` field or a value the caller passes (``close_day``, the price multipliers, the targets), ``fmt`` one of
  ``FORMATS``. At the default parameters the texts read word for word as they did in the browser.
- **Copy placeholders** are left for the browser (``fillCopy``), as the overlay owns the copy: ``{group}`` (the
  grouping, lower case), ``{Group}``, ``{groups}``, ``{bucket.<key>}`` (``|lower`` for lower case),
  ``{benefit_type.<key>}`` and ``{customer_facing}``. ``{data.<key>}`` marks a figure of the window the browser
  puts in (Methodology's).

Money and shares are formatted as the app shows them (``fmtUsd`` / ``fmtShare``): rounding follows JavaScript's
(``Math.round`` rounds halves up, ``toFixed`` rounds the exact value of the float half up), not Python's ``round``.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, fields
from decimal import ROUND_HALF_UP, Decimal

from .params import Params

MINUS = "−"


def js_round(x: float) -> int:
    """JavaScript's ``Math.round``: the nearest integer, halves towards +infinity."""
    r = math.floor(x)
    return r + 1 if x - r >= 0.5 else r


def to_fixed(x: float, digits: int) -> str:
    """JavaScript's ``Number.prototype.toFixed``."""
    return str(Decimal(x).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def fmt_usd(v: float | None) -> str:
    """Compact money: "$1.2M", "$404K", "$9.5K", "$750"; "—" for none. Thousands always in $K, so a sentence and
    the tile or table beside it read the same figure the same way."""
    if v is None:
        return "—"
    a, s = abs(v), MINUS if v < 0 else ""
    if a >= 999_500:
        return f"{s}${to_fixed(a / 1_000_000, 1)}M"           # rounds to $1000K: show $1.0M
    if a >= 9_950:
        return f"{s}${js_round(a / 1_000)}K"                  # rounds to $10.0K: show $10K
    if a >= 999.5:
        return f"{s}${to_fixed(a / 1_000, 1)}K"               # rounds to $1,000: show $1.0K
    return f"{s}${js_round(a)}"


def fmt_share(v: float | None) -> str:
    """A share: unsigned, with decimals under 1%; "99.9%" rather than a "100%" that would claim full coverage."""
    if v is None:
        return "n/a"
    pct = v * 100
    if pct != 0 and abs(pct) < 0.005:
        return "<0.01%" if pct > 0 else f"{MINUS}<0.01%"
    if 99.5 <= pct < 100:
        return "99.9%"
    text = to_fixed(pct, 2) if abs(pct) < 1 and pct != 0 else str(js_round(pct))
    return f"{text.replace('-', MINUS)}%"


def fmt_ratio(v: float | None) -> str:
    """A ratio as a signed whole percentage: 2.09 -> "+209%", -0.124 -> "−12%" (``fmtRatio``)."""
    if v is None:
        return "n/a"
    pct = js_round(v * 100)
    return "0%" if pct == 0 else f"{'+' if pct > 0 else MINUS}{abs(pct)}%"


def fmt_target(v: float | None) -> str:
    """A return target: as a ratio, but a target of zero (corporate's) reads as what it asks: "break-even"."""
    return "break-even" if v is not None and js_round(v * 100) == 0 else fmt_ratio(v)


def js_number(v: float) -> str:
    """A number as JavaScript's ``String()`` writes it: 0.8 -> "0.8", 2.0 -> "2"."""
    return str(int(v)) if float(v).is_integer() else repr(float(v))


_WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")
_FRACTIONS = {0.25: "a quarter", 0.5: "half", 0.75: "three quarters"}

FORMATS = {
    "usd": lambda v: f"${v:,.0f}",                                     # whole dollars: "$1,000"
    "cents": lambda v: f"${v:,.2f}",                                   # a price: "$2.00"
    "pct": lambda v: fmt_share(v),                                     # "50%"
    "+pct": fmt_ratio,                                                 # "+200%"
    "int": lambda v: str(int(v)),
    "words": lambda v: _WORDS[int(v)] if 0 <= v <= 12 and float(v).is_integer() else str(int(v)),   # "three"
    "frac": lambda v: _FRACTIONS.get(v) or fmt_share(v),               # "half", "a quarter", else "40%"
    "text": str,
}
_PARAM = re.compile(r"\{(\w+):([+\w]+)\}")
COPY_KEYS = ("group", "Group", "groups", "customer_facing")
COPY_PREFIXES = ("bucket.", "benefit_type.", "data.")
_COPY = re.compile(r"\{([A-Za-z_]+(?:\.[^{}]+)?)\}")


def render(text: str, values: dict) -> str:
    """Fill the parameter placeholders (copy placeholders are left for the browser)."""
    def one(m: re.Match) -> str:
        name, fmt = m.group(1), m.group(2)
        return FORMATS[fmt](values[name])
    return _PARAM.sub(one, text)


def placeholders(text: str) -> tuple[list[tuple[str, str]], list[str]]:
    """The parameter placeholders (name, format) and the copy placeholders in a text, for the registry's tests."""
    params = _PARAM.findall(text)
    return params, [c for c in _COPY.findall(_PARAM.sub("", text))]


def fill_copy(text: str, copy: dict) -> str:
    """The copy placeholders filled from ``copy`` (``groupingLabel``, ``groupingNoun``, ``bucketLabels``,
    ``benefitTypeLabels``, ``customerFacingLabel``, as the overlay names them): ``fillCopy`` in the browser."""
    def one(m: re.Match) -> str:
        key = m.group(1)
        kind, _, rest = key.partition(".")
        sub, _, mod = rest.partition("|")
        if key == "group":
            return copy["groupingLabel"].lower()
        if key == "Group":
            return copy["groupingLabel"]
        if key == "groups":
            return copy["groupingNoun"]
        if key == "customer_facing":
            return copy["customerFacingLabel"]
        if kind in ("bucket", "benefit_type") and sub:
            labels = copy["bucketLabels" if kind == "bucket" else "benefitTypeLabels"]
            out = labels.get(sub, sub)
            return out.lower() if mod == "lower" else out
        return m.group(0)
    return _COPY.sub(one, text)


# --- the terms ----------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Term:
    """A figure or term: its tip in the app, and its entry in the calculation reference. ``params``: the parameters
    it depends on; ``na``: the n/a reasons it can show; ``fn``: the engine function that computes it;
    ``metric_view``: its measure in the metric view; ``sql``: the serving view or table it reads."""
    id: str
    section: str
    title: str
    body: str
    formula: str | None = None
    params: tuple[str, ...] = ()
    na: tuple[str, ...] = ()
    fn: str | None = None
    metric_view: str | None = None
    sql: str | None = None


TERMS: tuple[Term, ...] = (
    # --- returns
    Term("rotu", "Returns", "Return on token spend",
         ("What each dollar spent on AI models returns, net of that spend. Token spend only: other project cost "
          "(people, licences, platform) and CapEx are not in it; net AI return and the breakeven chart cover those,"
          " so cost moved from tokens into the project register does not show here: read it with net AI return. n/a"
          " below the materiality threshold, where a ratio on a small spend would mislead."),
         formula="(approved benefits − token spend) ÷ token spend",
         params=("materiality_usd", "low_base_share", "change_materiality"),
         na=("no_data", "below_materiality", "negative_spend", "no_token_spend", "pending_validation"),
         fn="measures.rotu",
         metric_view="Return on Tokens Used"),
    Term("rotu_floor", "Returns", "Measured or signed off",
         ("The same figure counting only benefits measured in the books or source systems (metered) or signed off "
          "by the business owner (attested). Model estimates are left out: this is the defensible floor."),
         params=("materiality_usd",),
         fn="measures.rotu_floor",
         metric_view="Return on Tokens Used Floor"),
    Term("rotu_with_pending", "Returns", "If pending claims are approved",
         ("The same return if every claim still waiting for finance's review were approved as submitted. It is "
          "upside, not the figure: only approved claims count."),
         params=("materiality_usd",),
         fn="headline.summary"),
    Term("rotu_target", "Returns", "Target",
         ("The return on token spend the targets ask of this spend. Each entity sets one (+200% asks $3 of "
          "approved benefits for every $1 of token spend), and a {group} can have its own, which replaces its "
          "units' for its spend. Any wider view, up to the consolidated one, is the roll-up: each unit's target "
          "weighted by its token spend. In run, a return under target is Watch."),
         formula="Σ (token spend × its target) ÷ Σ token spend: a spend-weighted average of the units' targets",
         na=("no_target",),
         fn="measures.rotu_target",
         metric_view="Target Return on Tokens Used",
         sql="ai_roi_targets"),
    Term("net_ai_return", "Returns", "Net AI return",
         ("Realised benefits less all AI operating cost: token spend plus other project OpEx (people, licences, "
          "platform). CapEx is not deducted (it is counted as incurred in the breakeven chart, not amortised). n/a "
          "when less than {coverage_threshold:frac} of the token spend belongs to projects with their other cost "
          "recorded, since tokens alone would flatter it."),
         formula="approved benefits − (token spend + other project OpEx)",
         params=("coverage_threshold", "untagged_share", "change_materiality"),
         na=("no_project_cost", "low_project_cost_coverage", "untagged_spend", "pending_validation"),
         fn="measures.net_ai_return",
         metric_view="Net AI Return"),
    Term("net_ai_return_floor", "Returns", "Measured or signed off",
         "Net AI return counting only metered or attested benefits; model estimates left out.",
         params=("coverage_threshold",),
         fn="measures.net_ai_return_floor",
         metric_view="Net AI Return Floor"),
    Term("net_token_return", "Returns", "Net token return",
         "Realised benefits less token spend, in dollars, so it adds up across rows.",
         fn="spend.contribution_row"),
    Term("comparison", "Returns", "Change",
         ("The change against the comparison chosen above: the same months a year earlier, the previous period, or "
          "the budget and business-case plan. Against budget, the return is compared with the return the plan "
          "implied; that is not the target, which is set separately."),
         params=("change_materiality",),
         fn="tones.change"),
    Term("needs_attention", "Returns", "Needs attention",
         ("The few things to look at first on each tab: At risk (red) before Watch (amber), then by the money at "
          "stake. A {group}, bucket or benefit type that is off plan by a Watch margin is listed when at least "
          "{attention_min_usd:usd} is at stake; an At risk one always is. The Overview adds the {groups} the "
          "portfolio card puts in Review."),
         params=("attention_min_usd", "build_watch_overrun", "build_at_risk_overrun", "max_pending_share",
                 "max_modelled_share"),
         fn="attention.rank"),
    # --- ai spend
    Term("token_spend", "AI spend", "Token spend",
         ("Spend on AI models: Databricks model serving at list price times your configured multiplier, and "
          "external model providers at their own cost estimate. A late charge counts in the month it arrives after "
          "the close day, so it does not change a closed month; a change to settings or tags does restate history "
          "(there is no period lock yet)."),
         fn="measures.token_spend",
         metric_view="Token Spend",
         sql="ai_roi_token_ledger"),
    Term("pct_of_revenue", "AI spend", "% of revenue",
         ("Token spend as a share of revenue for the same entity and months. Not applicable to a {group} selection,"
          " since {groups} have no revenue of their own."),
         na=("not_applicable", "no_revenue"),
         fn="headline.pct_of_revenue"),
    Term("ai_opex", "AI spend", "AI OpEx",
         "Token spend plus other project spend classed as running cost (people, licences, platform).",
         fn="measures.ai_opex",
         metric_view="AI OpEx"),
    Term("other_opex", "AI spend", "Other {group} OpEx",
         "Running cost of {groups} other than tokens (people, licences, platform), from the project cost register.",
         fn="spend.spend_vs_plan"),
    Term("ai_capex", "AI spend", "AI CapEx",
         "Project spend classed as setup and development in the project cost register, counted as incurred.",
         fn="measures.ai_capex",
         metric_view="AI CapEx"),
    Term("ai_spend", "AI spend", "AI spend (all-in)",
         "Everything spent on AI: token spend, other project OpEx and AI CapEx.",
         formula="token spend + other project OpEx + AI CapEx",
         fn="spend.spend_vs_plan"),
    Term("token_budget", "AI spend", "Token spend vs budget",
         ("Token spend against the AI token budget for the same months and entity. A positive variance is over "
          "budget."),
         formula="token spend − token budget",
         params=("build_watch_overrun", "build_at_risk_overrun"),
         na=("no_budget",),
         fn="measures.token_budget",
         metric_view="Token Budget"),
    Term("fy_forecast", "AI spend", "Full-year forecast",
         ("All-in AI spend for the year: actuals to the latest month plus a forecast to December, against the "
          "full-year budget and plan. Token spend follows each entity, line and {group}'s last "
          "{trend_base_months:words} closed months' trend for {trend_months:words} months, then flat, floored at "
          "zero (fixed-capacity endpoints stay flat; a {group} not live yet follows its budget); other project "
          "spend follows the remaining plan."),
         params=("trend_base_months", "trend_months", "build_watch_overrun", "build_at_risk_overrun"),
         fn="headline.full_year"),
    Term("project_spend", "AI spend", "Other project spend vs plan",
         ("Spend on {groups} other than tokens (people, contractors, licences, platform) from the project cost "
          "register, split into running cost (OpEx) and setup and development (CapEx), against the business cases' "
          "plan for the same months."),
         params=("build_watch_overrun", "build_at_risk_overrun"),
         fn="spend.ai_spend"),
    Term("spend_by_month", "AI spend", "AI spend vs plan by month",
         ("All-in AI spend each month (token spend, other project OpEx, CapEx) against the token budget plus the "
          "project cost plan for the month: actuals to the latest month, then the forecast. Shows whether the run "
          "rate is drifting away from plan."),
         params=("trend_base_months", "trend_months", "build_watch_overrun", "build_at_risk_overrun"),
         fn="spend.spend_by_month"),
    Term("spend_by_project", "AI spend", "Variance by {group}",
         ("All-in AI spend for the window against plan, per {group}: token spend vs its token budget plus other "
          "project spend vs its plan. The biggest overspend first; spend with no {group} code is shown last."),
         params=("build_watch_overrun", "build_at_risk_overrun"),
         fn="spend.spend_by_project"),
    # --- model mix
    Term("spend_by_provider", "AI spend", "Token spend by provider",
         ("Token spend for the window by the company that makes the model (OpenAI, Anthropic, Google, Meta, …), "
          "whoever serves it. Each provider is split by who bills it, the view to read against provider contracts. "
          "The price per million tokens is pay-per-token only: dedicated capacity is paid by the hour."),
         fn="mix.by_provider", sql="ai_roi_token_ledger.provider"),
    Term("billed_via", "AI spend", "Billed via",
         ("Databricks: models served on Databricks, pay-per-token or on dedicated capacity, billed in DBUs on the "
          "Databricks contract. Direct: external models called through the AI gateway and billed by their provider; "
          "their spend is the provider's estimate until the invoice."),
         fn="mix.channel", sql="ai_roi_token_ledger.source"),
    Term("spend_by_tier", "AI spend", "Model mix",
         ("Token spend by model tier, with each tier's share of it and its price per million tokens. A premium "
          "tier that takes a large share of the spend is where moving work to a cheaper model saves most. "
          "Dedicated-capacity spend counts in its model's tier."),
         params=("mix_economy_max", "mix_premium_min"),
         fn="mix.by_tier"),
    Term("model_tier", "AI spend", "Model tier",
         ("Each model's tier comes from what it costs, not its name: its blended price per million tokens (input "
          "and output together, as used) over all closed months. Economy is at or under {mix_economy_max:cents} per "
          "million tokens, premium at or above {mix_premium_min:cents}, mid-range in between. A model keeps its tier "
          "whatever window or scope is shown."),
         formula="blended price = pay-per-token spend ÷ tokens × 1,000,000",
         params=("mix_economy_max", "mix_premium_min"),
         fn="mix.tier", sql="ai_roi_token_ledger.model"),
    Term("mix_rate", "AI spend", "Price per million tokens",
         ("Pay-per-token spend divided by its tokens, in USD per million. Rows that carry no tokens (late "
          "corrections) are left out of it."),
         formula="pay-per-token spend ÷ tokens × 1,000,000",
         fn="mix.rates"),
    Term("mix_simulation", "AI spend", "What if the mix changed",
         ("Move the window's pay-per-token tokens between tiers and see the token spend and the return on it. Each "
          "tier is priced at what it cost in the window. It is a what-if, not a forecast or a recommendation. "
          "Not shown below {materiality_usd:usd} of pay-per-token spend."),
         formula=("scenario token spend = Σ tier (tokens × tier share × tier price) + dedicated capacity "
                  "+ spend without tokens"),
         params=("materiality_usd", "mix_economy_max", "mix_premium_min", "change_materiality"),
         na=("below_materiality", "no_data"),
         fn="mix.simulate_mix"),
    Term("mix_assumption_prices", "AI spend", "Prices",
         "Each tier at its blended price in the window (or over all closed months if the window has none).",
         fn="mix.simulate_mix"),
    Term("mix_assumption_quality", "AI spend", "Same benefits",
         ("Approved benefits stay as they are: the work is assumed to be done as well on the other tier. That is the "
          "assumption to test before moving a workload."),
         fn="mix.simulate_mix"),
    Term("mix_assumption_pt", "AI spend", "Dedicated capacity",
         ("Spend on dedicated (provisioned-throughput) endpoints stays the same: capacity costs the same whether "
          "traffic moves or not."),
         fn="mix.simulate_mix"),
    Term("mix_assumption_volume", "AI spend", "Same volume",
         "The total number of pay-per-token tokens stays the same; only how they split across tiers changes.",
         fn="mix.simulate_mix"),
    # --- benefits
    Term("realised_benefits", "Benefits", "Approved benefits",
         ("Benefits realised in the window that finance has approved: revenue uplift (at margin), cost reduction, "
          "headcount reduction (in the ledger) and hiring avoided (an avoided cost: never in the ledger, so "
          "attested or modelled, never metered). Claims still pending review, flagged and declined claims are left "
          "out; hours saved and losses avoided are context only and never counted."),
         params=("on_track_min_plan_ratio", "at_risk_max_plan_ratio", "change_materiality"),
         fn="measures.realised",
         metric_view="Realised Benefits",
         sql="ai_roi_claims"),
    Term("benefits_floor", "Benefits", "Measured or signed off",
         ("The part of approved benefits that is metered (measured in the books or source systems) or attested "
          "(signed off by the business owner); the rest is model estimates."),
         fn="measures.realised_floor",
         metric_view="Realised Benefits Floor"),
    Term("benefits_vs_plan", "Benefits", "Benefits vs plan",
         "Approved benefits against the business cases' plan for the same months.",
         formula="approved benefits ÷ planned benefits",
         params=("on_track_min_plan_ratio", "at_risk_max_plan_ratio"),
         fn="measures.planned",
         metric_view="Planned Benefits"),
    Term("validated", "Benefits", "Approved",
         ("Claims finance has reviewed and approved: the only ones that count. The data and Genie call this "
          "validated (and declined, rejected)."),
         fn="measures.realised",
         sql="ai_roi_claims"),
    Term("pending", "Benefits", "Pending review",
         ("Claims of the window's months waiting for finance's review. A window of closed months leaves out the month "
          "in close, so its claims are shown beside the figure and on the Claims tab. They do not count until "
          "approved."),
         params=("max_pending_share",),
         fn="measures.realised_pending",
         metric_view="Realised Benefits Pending",
         sql="ai_roi_claims"),
    Term("forecast_benefits", "Benefits", "Forecast",
         ("Full-year windows only: the remaining plan scaled by each project's realisation over the last "
          "{rate_months:int} months. Never part of the measured floor or the approved figure."),
         params=("rate_months", "rate_cap"),
         fn="forecast.benefits"),
    Term("flagged", "Benefits", "Flagged (not counted)",
         ("Claims that failed a check (for example more than the measured change in the GL account). They are kept "
          "out of every total until finance changes and approves, or declines, them."),
         params=("gl_tolerance_usd",),
         fn="measures.flagged_benefits",
         metric_view="Flagged Benefits",
         sql="ai_roi_claims"),
    Term("measured_share", "Benefits", "Measured share",
         "Share of realised benefits that is metered or attested rather than a model estimate.",
         params=("max_modelled_share",),
         fn="measures.realised_floor"),
    Term("benefits_by_type", "Benefits", "Realised vs plan by benefit type",
         ("Counted benefits by type against the business cases' plan for the same months: revenue uplift (at "
          "margin), cost reduction, and productivity split into headcount reduction and hiring avoided. Sorted by "
          "the shortfall."),
         params=("on_track_min_plan_ratio", "at_risk_max_plan_ratio"),
         fn="benefits.by"),
    Term("benefits_by_project", "Benefits", "Realised vs plan by {group}",
         "Counted benefits per {group} against its plan for the same months, the biggest shortfall first.",
         params=("on_track_min_plan_ratio", "at_risk_max_plan_ratio"),
         fn="benefits.by"),
    Term("benefits_by_month", "Benefits", "Realised vs plan by month",
         ("Approved benefits each month against the plan for that month (the latest month is still in close, so "
          "some of its claims may still be waiting for review). Dots mark months under "
          "{on_track_min_plan_ratio:pct} of plan (amber) or under {at_risk_max_plan_ratio:pct} (red)."),
         params=("on_track_min_plan_ratio", "at_risk_max_plan_ratio"),
         fn="benefits.by_month"),
    Term("evidence", "Benefits", "Evidence",
         ("Metered: measured in the books or source systems. Attested: signed off by the business owner. Modelled: "
          "an estimate from a model or assumption. Metered and attested together are the defensible floor."),
         params=("max_modelled_share",),
         fn="benefits.figures"),
    Term("validation", "Benefits", "Finance sign-off",
         ("Approved: reviewed and accepted by finance; only these count. Pending: waiting for review, shown apart. "
          "Declined: never counted."),
         params=("max_pending_share",),
         fn="benefits.figures",
         sql="ai_roi_claims"),
    Term("revenue_uplift", "Benefits", "Revenue uplift",
         ("Extra revenue attributed to AI in approved claims, and the margin on it. Only the margin counts as a "
          "benefit, so a revenue gain is never compared with cost at its full value. Pending claims are left out."),
         formula="counted benefit = uplift revenue × margin rate",
         fn="benefits.figures",
         sql="ai_roi_claims"),
    Term("context_benefits", "Benefits", "Context, not counted",
         ("Hours saved and losses avoided in approved claims are reported for context. They do not reach the P&L "
          "directly, so they are never added to benefits or returns."),
         fn="benefits.figures",
         sql="ai_roi_claims"),
    Term("flagged_claims", "Benefits", "Flagged claims",
         ("Claims above the measured change in their GL account (or above what the accounts show for revenue). They"
          " are left out of every total until finance resolves them."),
         params=("gl_tolerance_usd",),
         fn="checks.checks",
         sql="ai_roi_claims"),
    # --- breakeven and portfolio
    Term("breakeven", "Breakeven and portfolio", "Breakeven",
         ("Cumulative benefits against cumulative AI spend (CapEx and OpEx, as incurred, undiscounted), from the "
          "first spend through the forecast. Breakeven is the month from which benefits stay ahead."),
         params=("coverage_threshold",),
         na=("no_project_cost", "low_project_cost_coverage"),
         fn="breakeven.build"),
    Term("payback", "Breakeven and portfolio", "Payback period",
         ("Months from the first month of data to the breakeven month, undiscounted (no cost of capital, no NPV); "
          "earlier investment before the data starts is not included."),
         fn="breakeven.build"),
    Term("evolution", "Breakeven and portfolio", "AI spend and benefits by month",
         ("All-in AI spend (token spend, other project OpEx, CapEx) against realised benefits each month, actuals "
          "then forecast. Spend comes first; benefits follow as projects go live and ramp up."),
         fn="headline.month_point"),
    Term("portfolio", "Breakeven and portfolio", "{Group} portfolio",
         ("Every {group} with activity in the selected entity, looking ahead: what it is forecast to return and to "
          "cost over the coming months if it carries on (token spend on its trend for {trend_months:words} months, "
          "then flat, other cost on plan, benefits at plan scaled by how much of plan it has delivered). Up or "
          "down: that return against its target. Left or right: its forecast AI spend against the median {group}'s."
          " The names suggest a decision, under target with a lot at stake first; the CFO decides. Beside the "
          "position, each project carries caveats (ramping up, no project cost, benefits mostly modelled, behind "
          "plan, net return negative); a project too early to judge is listed apart, not placed. Phase and caveats "
          "are as at the latest month."),
         params=("trend_months", "forward_months", "trend_base_months"),
         fn="portfolio.positions"),
    Term("phase", "Breakeven and portfolio", "Phase",
         ("Build: before go-live, spending on setup; no return expected. Ramp-up: live, benefits building to full "
          "over the business case's ramp-up months; negative returns are expected. Run: benefits at full and judged"
          " on return. From the project register when the PMO sets it, otherwise from the dates."),
         params=("ramp_up_months", "min_months_live"),
         fn="status.project_phase"),
    Term("status", "Breakeven and portfolio", "Status",
         ("A rule-based signal judged by phase, as at the latest month. Build: spend to date against plan. Ramp-up:"
          " benefits against the business case. Run: on track needs breakeven reached or forecast, benefits on plan"
          " and the return at or above its target; a negative net AI return run rate is at risk. On track also "
          "needs at least {min_evidence_share:frac} of benefits metered or attested. Insufficient data when no "
          "project cost is recorded or it is too early to judge. The CFO decides."),
         params=("on_track_min_plan_ratio", "at_risk_max_plan_ratio", "at_risk_net_return_months", "min_months_live", "build_watch_overrun", "build_at_risk_overrun", "min_evidence_share"),
         fn="status.project_status"),
    # --- contribution and coverage
    Term("contribution", "Contribution and coverage", "Contribution",
         ("Where the return comes from, by entity, by {group} or both. Rows add up to the total; the return "
          "is recomputed at each row."),
         params=("low_base_share",),
         fn="spend.contribution"),
    Term("not_covered", "Contribution and coverage", "Rows with net AI return n/a",
         "Benefits less AI OpEx of the rows whose net AI return is n/a, so the rows add up to the total.",
         fn="spend.contribution"),
    Term("buckets", "Contribution and coverage", "Buckets",
         ("Spend that is not a {group}: {bucket.NO_PROJECT|lower} (no valid {group} code), "
          "{bucket.UNALLOCATED|lower} (no entity resolved) and {bucket.SHARED_PROJECT_COST|lower} (not "
          "attributed to one entity). Shown in totals, never ranked."),
         fn="portfolio.buckets"),
    Term("code_coverage_tokens", "Contribution and coverage", "{Group}-code coverage of token spend",
         ("Share of token spend whose usage carries a valid {group} code. The rest sits in \"{bucket.NO_PROJECT}\" "
          "per entity, or in corporate unallocated when no entity is known either."),
         params=("coverage_threshold", "coverage_warn"),
         fn="spend.code_coverage_tokens"),
    Term("code_coverage_other", "Contribution and coverage", "{Group}-code coverage of other spend",
         "Share of other project spend in the cost register booked to a {group} code.",
         params=("coverage_threshold", "coverage_warn"),
         fn="spend.code_coverage_other"),
    Term("cost_coverage", "Contribution and coverage", "Project-cost coverage",
         ("Share of token spend on {groups} that have their other cost recorded in the cost register. Below "
          "{coverage_threshold:pct}, net AI return and breakeven show n/a rather than a token-only figure that "
          "would flatter them. Breakeven tests it over the lifetime, net AI return over the selected window."),
         params=("coverage_threshold", "coverage_warn"),
         fn="measures.coverage",
         metric_view="Project Cost Coverage"),
    Term("no_project", "Contribution and coverage", "{bucket.NO_PROJECT} by entity",
         ("Token spend an entity used without a valid {group} code. It counts in the entity's figures "
          "but in no {group}'s; tagging it is the fix."),
         params=("untagged_share", "coverage_warn"),
         fn="measures.no_project_spend",
         metric_view="No-project Spend"),
    Term("unallocated", "Contribution and coverage", "Corporate unallocated",
         ("Token spend with no entity resolved from its tags, held at Corporate, whatever project code it "
          "carries; the budget plans it as one level. Only shown where the selection contains Corporate. In the "
          "variance by project it is one row, so that row agrees with this card."),
         fn="measures.unallocated_spend",
         metric_view="Unallocated Spend"),
    Term("expected_unallocated", "Contribution and coverage", "Expected (budgeted)",
         "The leakage the budget allows for; the excess above it is the tagging gap to chase.",
         fn="spend.unallocated"),
    # --- claims and export
    Term("claims", "Claims and export", "Claims sign-off",
         ("What {group} owners claim each month, and finance's sign-off. Only approved claims count towards the "
          "return. The Controller or the CFO reviews each open claim against its checks, then approves, changes or "
          "declines it; decisions are final and every step is kept."),
         fn="checks.checks",
         sql="ai_roi_claims"),
    Term("claim_checks", "Claims and export", "Checks",
         ("Run when a claim is opened. Measured change: the claim fits what the GL shows for the account (or "
          "revenue, at margin) after the other claims on it. Business case: the claim against its plan for the "
          "month. Evidence: metered or attested, or a model estimate. Duplicates: no second claim for the same "
          "owner, unit, month, type and evidence."),
         params=("plan_tolerance", "gl_tolerance_usd"),
         fn="checks.checks",
         sql="ai_roi_claims"),
    Term("claim_history", "Claims and export", "History",
         "Every step on the claim, oldest first: reviews, changes (with the note), and the decision.",
         sql="ai_roi_benefit_decisions"),
    Term("claims_open", "Claims and export", "Waiting for review",
         ("Claims not yet approved or declined, of every month, including the month in close. They do not count "
          "until approved."),
         sql="ai_roi_claims"),
    Term("export", "Claims and export", "Export",
         ("Proposed journals for review (entity × business line × account, in the GL's layout; never posted "
          "by the app) and the token spend ledger behind them, for the selection and window."),
         sql="ai_roi_proposed_journals"),
)
TERM = {t.id: t for t in TERMS}
SECTIONS = tuple(dict.fromkeys(t.section for t in TERMS))

NA_REASONS: dict[str, tuple[str, str]] = {      # reason -> (short label, sentence)
    "no_data": ("No data", "No AI spend or benefits recorded for this selection and window."),
    "below_materiality": ("Below materiality",
                          "Token spend is under the materiality threshold, so a return on it would mislead."),
    "negative_spend": ("Negative spend",
                       "Credits and corrections exceed the spend in this window, so there is no return to show."),
    "no_project_cost": ("No project cost", "No project cost (CapEx or OpEx) is recorded for this selection, so the "
                                           "full return is unknown."),
    "low_project_cost_coverage": ("Low cost coverage", "Less than {coverage_threshold:frac} of the token spend belongs "
                                                       "to projects with their other cost recorded, so a full return "
                                                       "would flatter them."),
    "untagged_spend": ("Untagged spend", "Most of this token spend carries no project code, so it cannot be matched to "
                                         "project cost. Tagging the usage is the fix."),
    "pending_validation": ("Not yet reviewed", "Finance has not reviewed any of these claims yet (they are pending), "
                                               "so there is no validated figure."),
    "no_budget": ("No budget", "No token budget is recorded for this selection and window."),
    "no_target": ("No target", "No return targets are set yet: the module needs reseeding with them."),
    "not_applicable": ("Not applicable", "This figure does not apply to a project selection."),
    "no_revenue": ("No revenue", "No revenue is recorded for this selection and window."),
    "no_token_spend": ("No token spend", "Benefits are recorded here but the token spend behind them sits in another "
                                         "entity or line, so there is no return to compute for this selection."),
}


# --- Methodology ----------------------------------------------------------------------------------------------------
METHOD_HEAD = {
    "title": "How these numbers are built",
    "lead": "Cut-off, pricing, attribution, bookings, evidence, status rules and forecasts. Definitions of each "
            "figure are in its ⓘ.",
    "open": "Latest month: {data.open_period} (close in progress: its accruals and claims are provisional).",
}
# each section: id, title, paragraphs; ``slot``: what the browser draws after them (a window's data, the palette);
# ``needs``: a window figure without which the section is left out
METHOD: tuple[dict, ...] = (
    {"id": "token_spend", "title": "Token spend", "paragraphs": (
        "Read from the platform's billing and usage tables and the external model providers' spend, priced at list "
        "price{price_multipliers:text}.",
        "A month closes on day {close_day:int} of the next month. Charges arriving later count in the open month, "
        "so a closed month never moves; corrections of earlier months are shown as prior-period lines.")},
    {"id": "attribution", "title": "Attribution to entities and {groups}", "paragraphs": (
        "Each request's tags carry the entity, business line and {group} code. Shared endpoints are split "
        "by token share. Spend with no valid {group} code stays with its entity as \"{bucket.NO_PROJECT}\"; "
        "spend with no entity is held at Corporate as unallocated.",)},
    {"id": "bookings", "title": "Proposed bookings", "paragraphs": (
        "Monthly accruals by entity × business line × account, reversing on the first of the next month: "
        "{customer_facing} for customer-facing {groups}, internal AI to operating expense. They are proposals for "
        "the GL, never posted by the app; see the export.",)},
    {"id": "benefits", "title": "Benefits", "paragraphs": (
        "Each claim has one type, one {group} and one entity, with an evidence level: metered (in the books "
        "or source systems), attested (signed off by the business owner) or modelled (an estimate). \"Measured or "
        "signed off\" counts only the first two.",
        "Revenue uplift, cost reductions and headcount reductions are checked against the measured change in the "
        "ledger; claims above it are flagged and kept out of every total. Hiring avoided cannot be checked (an "
        "avoided cost never reaches the ledger), so it is attested or modelled. Only claims finance has approved "
        "count; those still pending review are shown apart. A claim decided after its month's close deadline (day "
        "{close_day:int} of the next month) counts in the month it is decided in, as late billing does for cost, so "
        "a closed month does not change.")},
    {"id": "status", "title": "Status by phase", "paragraphs": (
        "Build: spend to date over plan by more than {build_watch_overrun:pct} is Watch, by more than "
        "{build_at_risk_overrun:pct} At risk.",
        "Ramp-up (default {ramp_up_months:int} months from go-live): YTD benefits under {at_risk_max_plan_ratio:pct} "
        "of plan is At risk, at least {on_track_min_plan_ratio:pct} On track; a negative return alone is expected.",
        "Run: a negative net AI return over the last {at_risk_net_return_months:int} months, or benefits under "
        "{at_risk_max_plan_ratio:pct} of plan, is At risk. Too early to judge in the first {min_months_live:int} "
        "months.")},
    {"id": "targets", "title": "Return targets", "paragraphs": (
        "Set as a return on token spend, like the headline: {default_target:+pct} unless an entity sets its "
        "own{unit_targets:text}.{project_targets:text}",
        "Any wider view, up to the consolidated one, rolls the units' targets up, weighted by their token spend. In "
        "run, a return on token spend under its target is Watch; a target is an expectation, never a stop rule."),
     "slot": "target_mix",
     "slot_lead": "Where the consolidated target comes from in this window. It moves with this mix as well as with "
                  "the targets themselves."},
    {"id": "forecasts", "title": "Forecasts", "paragraphs": (
        "Token spend: each entity, business line and {group} carries on its last {trend_base_months:words} "
        "closed months' trend for {trend_months:words} months, then holds flat (never below zero; provisioned "
        "throughput stays flat); a {group} not live yet follows its budget. Corrections of earlier months are left "
        "out.",
        "Other project spend: remaining plan.",
        "Benefits: remaining plan x realisation over the last {rate_months:int} closed months, capped at "
        "{rate_cap:pct}. They follow the business case, so they can keep growing while spend holds flat: the "
        "breakeven and the forward return lean on that plan.")},
    {"id": "colours", "title": "Colours", "paragraphs": (
        "Seven colours, each with one meaning. Green, amber and red are only ever a judgement.",), "slot": "palette"},
    {"id": "rotu_scope", "title": "What return on token spend leaves out", "needs": "token_share", "paragraphs": (
        "Token spend is {data.token_share} of all-in AI spend in this window. Return on token spend, the headline "
        "the targets are set on, covers that part only; other project OpEx and CapEx are in net AI return and the "
        "breakeven. Cost moved from tokens into the project register does not show in it, so read the two "
        "together.",)},
    {"id": "about", "title": "About this data", "paragraphs": (
        "In this demo every AI ROI figure is synthetic, generated in the shape of the platform's system tables and "
        "of a customer's project and benefit registers. No customer data.",)},
)
# the target mix's rows, by what sets the target
MIX_LABELS = {
    "unit": "{Group} spend at its entity's target",
    "project": "{Group} spend at the {group}'s own target",
    "untagged": "Spend with no {group} code, at its entity's target",
    "unallocated": "Corporate unallocated spend, at the corporate target",
}


# --- the metric view's measures (Genie's descriptions) ------------------------------------------------------------
MEASURE_TEXT: dict[str, str] = {
    "Token Spend": "Spend on AI models (Databricks list price x the configured multiplier, plus external "
                   "providers' estimate). A late charge counts in the month it arrives.",
    "PT Spend": "The provisioned-throughput part of token spend.",
    "Pay-per-token Spend": "The pay-per-token part of token spend (hosted and external).",
    "Unallocated Spend": "Token spend with no business unit resolved from its tags, held at Corporate.",
    "No-project Spend": "Token spend with no valid {group} code. It counts for its business unit but no {group}.",
    "Token Budget": "AI token budget for the months selected, including forecast months.",
    "Token Budget To Date": "Token budget up to the open period only: compare token spend with this.",
    "Realised Benefits": "Counted benefits: the claims finance has approved (revenue uplift at margin, cost "
                         "reduction, headcount reduction and hiring avoided). Pending, flagged and rejected "
                         "claims are left out; hours saved and losses avoided never count.",
    "Realised Benefits Floor": "The metered or attested part of realised benefits (the defensible floor).",
    "Realised Benefits Pending": "Claims waiting for finance's review: not counted until approved.",
    "Flagged Benefits": "Claims that failed a check (e.g. more than the measured change in the GL account); "
                        "kept out of every total until finance resolves them.",
    "Planned Benefits": "Benefits in the business cases for the months selected, including forecast months.",
    "Planned Benefits To Date": "Planned benefits up to the open period only: compare realised benefits "
                                "with this.",
    "AI OpEx": "All AI operating cost: token spend plus other {group} OpEx (people, licences, platform).",
    "AI CapEx": "{Group} spend capitalised (setup and development), counted as incurred.",
    "Project Cost Coverage": "Share of token spend whose {group} has its other cost recorded. Net AI return is "
                             "n/a below {coverage_threshold:pct}.",
    "Return on Tokens Used": "Shown in the app as 'Return on token spend': (realised benefits - token spend) / "
                             "token spend. NULL (n/a) below {materiality_usd:usd} of token spend or on "
                             "negative spend.",
    "Return on Tokens Used Floor": "Return on token spend on the metered and attested benefits only.",
    "Net AI Return": "Realised benefits less AI OpEx (CapEx is not deducted). NULL (n/a) when project cost "
                     "coverage is below {coverage_threshold:pct}.",
    "Net AI Return Floor": "Net AI return on the metered and attested benefits only.",
    "Total Tokens": "Tokens behind the token spend.",
    "Target Benefits": "The approved benefits the return targets ask of the token spend: each dollar at its "
                       "project's target, else its business unit's, else the default (ai_roi_targets).",
    "Target Return on Tokens Used": "The target for Return on Tokens Used on the same spend; any scope above a "
                                    "business unit is its units' targets weighted by token spend. NULL (n/a) "
                                    "below {materiality_usd:usd} of token spend.",
}


# --- Needs attention (``attention.py`` fills the fields; the copy placeholders are doubled for ``str.format``) -----
ATTENTION: dict[str, dict[str, str]] = {
    "summary": {
        "net_negative": "Net AI return is negative: {net}",
        "flagged": "{amount} of flagged claims are left out until finance resolves them",
        "pending": "{amount} of claims are waiting for finance's review and not counted",
        "pending_backlog": ", {amount} of them from closed months",
        "cost_coverage": "Only {share} of token spend belongs to projects with their cost recorded, so net AI return "
                         "shows n/a",
    },
    "portfolio": {
        "project": "{name}: {reasons}",
        "review": "Review, {attainment} of target on {spend} forecast AI spend",
    },
    "spend": {
        "over": "{amount} ({share})",
        "fy_over": "Full-year AI spend is forecast {over} over plan",
        "fy_token_over": "Full-year token spend is forecast {over} over budget",
        "token_over": "Token spend is {over} over budget so far",
        "project_over": "{label} is {over} over plan",
        "unallocated_over": "{{bucket.UNALLOCATED}} is {amount} above what the budget allows",
        "untagged": "{share} of token spend carries no {{group}} code",
        "cost_coverage": "Project cost is recorded for only {share} of token spend",
    },
    "benefits": {
        "short": "{label} {share} of plan, {short} short",
        "total": "Approved benefits are",
        "group": "{label} is",
        "flagged": "{amount} of flagged claims are left out until finance resolves them",     # as the summary's
        "pending": "Claims worth {share} of approved benefits are still waiting for finance's review",
        "modelled": "{share} of approved benefits are model estimates",
    },
}

# what to do about each kind of line: shown at the panel a "Needs attention" line leads to (copy placeholders single,
# as the browser fills them; no figures, so none is formatted here)
ATTENTION_NEXT: dict[str, str] = {
    "net_negative": "Find the {groups} that cost more than they return in Contribution, and ask their owners for the "
                    "plan to break even.",
    "benefits_short": "See which benefit types and {groups} are behind plan, and whether their claims are still "
                      "waiting for finance.",
    "flagged": "Open the flagged claims: cut each to the measured change in its GL account, or approve it with a note.",
    "pending": "Open the claims waiting for review and approve, change or decline them: until then they don't count.",
    "cost_coverage": "Ask the owners of the {groups} without cost recorded to add it to the project register: net AI "
                     "return needs it.",
    "project_review": "Ask the owner why the return is under target, and whether the spend should go on at this level.",
    "project_flag": "Read the caveats beside the chart, and ask the owner for the plan to catch up.",
    "fy_over": "See which {groups} drive the overrun, and whether the plan or the spend should move.",
    "fy_token_over": "See which {groups} and models drive the overrun; the mix simulator shows what a cheaper model "
                     "would save.",
    "token_over": "See which {groups} and models drive the overrun; the mix simulator shows what a cheaper model "
                  "would save.",
    "project_over": "Ask the owner whether the overrun is volume or price; the mix simulator shows what a cheaper "
                    "model would save.",
    "unallocated_over": "Ask the teams behind the untagged requests to tag them with an entity, so the spend leaves "
                        "Corporate.",
    "untagged": "Ask the teams behind the spend without a {group} code to tag their requests, so it counts for a "
                "{group}.",
    "type_short": "See which {groups} are behind on this benefit type, and whether their claims are still waiting "
                  "for review.",
    "project_short": "Ask the owner for the missing claims, or for a revised plan if the benefits won't come.",
    "modelled": "Ask the owners of modelled claims for measured evidence: metered or attested benefits are the "
                "defensible floor.",
    # a bucket over plan has no owner to ask: what moves the spend out of it
    "UNALLOCATED_over": "Ask the teams behind the untagged requests to tag them with an entity, so the spend leaves "
                        "Corporate.",
    "NO_PROJECT_over": "Ask the teams behind the spend without a {group} code to tag their requests, so it counts "
                       "for a {group}.",
    "SHARED_PROJECT_COST_over": "Ask finance to attribute the shared cost to the {groups} that use it.",
}


# --- rendering ------------------------------------------------------------------------------------------------------
def values(p: Params, *, close_day: int = 5, price_multiplier: dict | None = None, targets: dict | None = None) -> dict:
    """Every value a placeholder can name: the parameters, the close day, and the multipliers and targets as text."""
    out = {f.name: getattr(p, f.name) for f in fields(Params)}
    off = [(k, v) for k, v in (price_multiplier or {}).items() if v != 1]
    out["price_multipliers"] = (" with your negotiated multipliers (" + ", ".join(f"{k} {js_number(v)}" for k, v in off)
                                + ")") if off else " (no discount configured)"
    out["close_day"] = close_day
    t = targets or {}
    listed = lambda xs: ", ".join(f"{x['name']} {fmt_target(x['return'])}" for x in xs)
    out["default_target"] = t.get("default_return")
    out["unit_targets"] = f" ({listed(t['business_units'])})" if t.get("business_units") else ""
    out["project_targets"] = (" A {group}'s own target replaces its units' for its spend ("
                              + listed(t["projects"]) + ").") if t.get("projects") else ""
    return out


def render_definitions(p: Params, *, close_day: int = 5, price_multiplier: dict | None = None,
                       targets: dict | None = None) -> dict:
    """The tips, n/a reasons and Methodology for an industry's parameters (copy placeholders kept)."""
    v = values(p, close_day=close_day, price_multiplier=price_multiplier, targets=targets)
    terms = {t.id: {"title": render(t.title, v), "body": render(t.body, v),
                    **({"formula": render(t.formula, v)} if t.formula else {})} for t in TERMS}
    method = [{**{k: x[k] for k in ("id", "slot", "slot_lead", "needs") if k in x},
               "title": render(x["title"], v), "paragraphs": [render(s, v) for s in x["paragraphs"]]}
              for x in METHOD if x["id"] != "targets" or v["default_target"] is not None]
    return {"terms": terms,
            "na_reasons": {k: {"label": label, "title": render(title, v)} for k, (label, title) in NA_REASONS.items()},
            "method": {**METHOD_HEAD, "sections": method, "mix_labels": MIX_LABELS}}


def _param(p: Params, name: str) -> dict:
    f = next(f for f in fields(Params) if f.name == name)
    return {"key": f.metadata["key"], "value": getattr(p, name), "unit": f.metadata["unit"],
            "meaning": f.metadata["meaning"]}


def reference_sections(p: Params, **kw) -> list[dict]:
    """The calculation reference: every figure with its formula, the parameters it depends on (value and meaning),
    its n/a reasons and where it is computed; then the metric view's measures."""
    v = values(p, **kw)
    out = []
    for section in SECTIONS:
        items = []
        for t in (t for t in TERMS if t.section == section):
            items.append({"term": t.id, "title": render(t.title, v), "body": render(t.body, v),
                          "formula": render(t.formula, v) if t.formula else None,
                          "params": [_param(p, n) for n in t.params],
                          "na": [{"reason": r, "label": NA_REASONS[r][0], "title": render(NA_REASONS[r][1], v)}
                                 for r in t.na],
                          "computed_in": {"python": f"ai_roi_engine.{t.fn}" if t.fn else None,
                                          "metric_view": t.metric_view, "sql": t.sql}})
        out.append({"title": section, "items": items})
    out.append({"title": "Metric view measures", "items": [
        {"term": None, "title": name, "body": render(text, v), "formula": None, "params": [], "na": [],
         "computed_in": {"python": None, "metric_view": name, "sql": "ai_roi_facts"}}
        for name, text in MEASURE_TEXT.items()]})
    out.append({"title": "Parameters", "items": [
        {"term": None, "title": _param(p, f.name)["key"], "body": f.metadata["meaning"], "formula": None,
         "params": [_param(p, f.name)], "na": [], "computed_in": {"python": None, "metric_view": None, "sql": None}}
        for f in fields(Params)]})
    return out


def _value(x: dict) -> str:
    v, unit = x["value"], x["unit"]
    if unit == "USD":
        return f"${v:,.2f}".replace(".00", "")
    if unit == "share":
        return fmt_share(v)
    return f"{js_number(v)} {unit}"


def reference_markdown(sections: list[dict], *, applied_at: str | None = None) -> str:
    """The reference as Markdown (the download and ``docs/ai_roi/calculations.md``); copy placeholders kept."""
    lines = ["# AI ROI: how each figure is calculated", ""]
    if applied_at:
        lines += [f"Parameters as applied {applied_at}.", ""]
    for s in sections:
        lines += [f"## {s['title']}", ""]
        for it in s["items"]:
            lines += [f"### {it['title']}", "", it["body"], ""]
            if it["formula"]:
                lines += [f"Formula: `{it['formula']}`", ""]
            if it["params"] and s["title"] != "Parameters":
                lines += ["Parameters:", ""] + [f"- `{x['key']}` = {_value(x)}: {x['meaning']}" for x in it["params"]] + [""]
            elif it["params"]:
                lines += [f"Value: {_value(it['params'][0])}. Set in `config/ai_roi.yaml` at deploy time, stored in "
                          "`ai_roi_settings`.", ""]
            if it["na"]:
                lines += ["Shows n/a when:", ""] + [f"- {x['label']}: {x['title']}" for x in it["na"]] + [""]
            names = {"python": "Python", "metric_view": "metric view", "sql": "SQL"}
            where = [f"{names[k]} `{v}`" for k, v in it["computed_in"].items() if v]
            if where:
                lines += ["Computed in: " + "; ".join(where) + ".", ""]
    return "\n".join(lines).rstrip() + "\n"
