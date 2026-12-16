"""Needs attention: the few things a CFO should look at first on each tab, with the money at stake to rank them.

Each item is ``{kind, tone, amount, target, key, text, next}``: ``tone`` is ``bad`` or ``warn``, ``amount`` the money
at stake, ``target`` the data-testid of the panel with the detail, ``key`` the row in it (a project, bucket or benefit
type; None: the panel as a whole), ``next`` what to do about it. Lists come back ranked (bad first, then the most money);
Overview merges the summary's and the portfolio's lists and ranks them again.

The texts carry copy placeholders the browser fills from the industry's labels: ``{group}`` (the grouping, lower
case: "project", "desk"), ``{bucket.<key>}`` and ``{benefit_type.<key>}`` (falling back to the key). Inputs are the
payloads the API serves (seed or display months alike: no month is read here). The wording is the registry's
(``explain.ATTENTION``).
"""
from __future__ import annotations

from . import measures as M
from . import tones as T
from .basis import Basis
from .explain import ATTENTION, ATTENTION_NEXT, fmt_share, fmt_usd

SUMMARY, PORTFOLIO, SPEND, BENEFITS = (ATTENTION[k] for k in ("summary", "portfolio", "spend", "benefits"))


def item(kind: str, tone: str, amount: float, target: str, text: str, key: str | None = None,
         next_step: str | None = None) -> dict:
    return {"kind": kind, "tone": tone, "amount": amount, "target": target, "key": key, "text": text,
            "next": next_step or ATTENTION_NEXT[kind]}


def rank(items: list[dict]) -> list[dict]:
    """Bad before warn, then the most money at stake first (stable, as the browser's sort is)."""
    return sorted(items, key=lambda x: (x["tone"] != T.BAD, -x["amount"]))


# one project, bucket or benefit type: a Watch line for one needs the floor's money at stake (At risk always shows)
GROUP_KINDS = ("project_over", "project_short", "type_short")


def _small(tone: str, amount: float, b: Basis) -> bool:
    return tone == T.WARN and amount < b.params.attention_min_usd


def _short(out: list, kind: str, realised: float, planned: float, label: str, target: str, b: Basis,
           key: str | None = None) -> None:
    """Benefits under the On track line of their plan: amber, red under the At risk line."""
    if planned <= 0:
        return
    tone = T.attainment(realised / planned, b)
    if tone == T.GOOD or (kind in GROUP_KINDS and _small(tone, planned - realised, b)):
        return
    out.append(item(kind, tone, planned - realised, target,
                    BENEFITS["short"].format(label=label, share=fmt_share(realised / planned),
                                             short=fmt_usd(planned - realised)), key))


# --- overview -------------------------------------------------------------------------------------------------
def summary(s: dict, b: Basis) -> list[dict]:
    """The headline's: a negative net AI return, benefits behind plan, flagged and pending claims, low coverage."""
    p, out = b.params, []
    net = s["net_ai_return"]["value"]
    if net is not None and net < 0:
        out.append(item("net_negative", T.BAD, -net, "ai-roi-net", SUMMARY["net_negative"].format(net=fmt_usd(net))))
    ben = s["benefits"]
    real, plan = ben["realised"] or 0, ben["planned"] or 0
    _short(out, "benefits_short", real, plan, BENEFITS["total"], "ai-roi-benefits", b)
    flagged = ben["flagged"] or 0
    if flagged > 0:
        out.append(item("flagged", T.WARN, flagged, "ai-roi-benefits",
                        SUMMARY["flagged"].format(amount=fmt_usd(flagged))))
    # only approved claims count: what waits for review is upside the board can't see yet
    pending = ben["pending"] or 0
    backlog = pending - (ben.get("pending_latest") or 0)            # older than the month in close
    if pending > 0:
        out.append(item("pending", T.WARN, pending, "ai-roi-benefits",
                        SUMMARY["pending"].format(amount=fmt_usd(pending))
                        + (SUMMARY["pending_backlog"].format(amount=fmt_usd(backlog)) if backlog > 0 else "")))
    cov = s["context"]["project_cost_coverage"]["value"]
    if cov is not None and cov < p.coverage_threshold:
        out.append(item("cost_coverage", T.BAD, s["token_spend"]["value"] or 0, "ai-roi-net",
                        SUMMARY["cost_coverage"].format(share=fmt_share(cov))))
    return rank(out)


def portfolio(projects: list[dict]) -> list[dict]:
    """What the portfolio card says to look at: projects in Review (under target, spend above the median) and run
    projects with a red caveat (behind plan under the At risk line, net return negative). One line each: the
    quadrant, then the red caveats; at stake, the shortfall against plan or the AI spend, whichever is larger.

    Run projects only: one ramping up is drawn grey on the card, not judged against a full-benefit target yet, and
    one too early to judge or in build has no place on it."""
    out = []
    for x in projects:
        if x["phase"] != "run":
            continue
        review = (x.get("position") or {}).get("quadrant") == "review"
        bad = [f["label"] for f in x.get("flags") or [] if f["severity"] == "bad"]
        if not review and not bad:
            continue
        stake = max((x["ytd_plan"] or 0) - (x["ytd_benefits"] or 0), x["ai_spend"] or 0)
        # why it is in Review, in the card's own figures: its forecast return against target and forecast spend
        why = PORTFOLIO["review"].format(attainment=fmt_share(x["position"].get("attainment")),
                                         spend=fmt_usd((x.get("forward") or x).get("ai_spend")))
        out.append(item("project_review" if review else "project_flag", T.BAD, stake, "ai-roi-portfolio",
                        PORTFOLIO["project"].format(name=x["project_name"],
                                                    reasons="; ".join(([why] if review else []) + bad)),
                        x.get("project_code")))
    return rank(out)


# --- AI spend -------------------------------------------------------------------------------------------------
def spend(s: dict, b: Basis) -> list[dict]:
    """Overspend (full year, else the window), projects over plan, unallocated above its allowance (unless it is
    listed over plan already), coverage."""
    p, out = b.params, []
    project = s["selection"]["project"]
    every = project == "all"
    buckets = every or project == "none"            # coverage and buckets describe the programme

    def over(kind: str, actual: float, plan: float, target: str, label: str = "", key: str | None = None,
             next_step: str | None = None) -> None:
        if actual is None or not plan:
            return
        by = actual / plan - 1
        tone = T.BAD if by > p.build_at_risk_overrun else T.WARN
        if by > p.build_watch_overrun and not (kind in GROUP_KINDS and _small(tone, actual - plan, b)):
            out.append(item(kind, tone, actual - plan, target,
                            SPEND[kind].format(label=label, over=SPEND["over"].format(
                                amount=fmt_usd(actual - plan), share=fmt_share(by))), key, next_step))

    # one line per overspend: the all-in full-year figure covers its token part, the year covers the year to date
    fy = s["full_year"]
    before = len(out)
    over("fy_over", fy["all_in"]["actual"], fy["all_in"]["plan"], "ai-roi-fy")
    if len(out) == before:
        over("fy_token_over", fy["token_spend"] or 0, fy["token_budget"] or 0, "ai-roi-fy")
    if len(out) == before:
        t = s["token_spend"]
        over("token_over", t["value"] or 0, t["budget"] or 0, "ai-roi-token-budget")
    unallocated_listed = False
    for x in s["by_project"] if every else []:
        label = "{bucket." + x["project_code"] + "}" if x["bucket"] else x["project_name"]
        before = len(out)
        over("project_over", x["total"] or 0, x["plan"] or 0, "ai-roi-spend-by-project", label, x["project_code"],
             ATTENTION_NEXT.get(x["project_code"] + "_over") if x["bucket"] else None)
        unallocated_listed |= x["project_code"] == "UNALLOCATED" and len(out) > before
    # the unallocated bucket's plan is its allowance: once it is listed over plan, its excess says the same again
    excess = (s.get("unallocated") or {}).get("excess") or 0
    if buckets and excess > 0 and not unallocated_listed:
        out.append(item("unallocated_over", T.WARN, excess, "ai-roi-unallocated",
                        SPEND["unallocated_over"].format(amount=fmt_usd(excess))))
    token = s["token_spend"]["value"] or 0
    code = s["coverage"]["project_code"]["token_spend"]["value"]
    if every and code is not None and code < p.coverage_warn:
        out.append(item("untagged", T.WARN, token * (1 - code), "ai-roi-no-project",
                        SPEND["untagged"].format(share=fmt_share(1 - code))))
    cost = s["coverage"]["project_cost"]["value"]
    if every and cost is not None and cost < p.coverage_threshold:
        out.append(item("cost_coverage", T.BAD, token, "ai-roi-coverage",
                        SPEND["cost_coverage"].format(share=fmt_share(cost))))
    return rank(out)


# --- benefits -------------------------------------------------------------------------------------------------
def benefits(x: dict, names: dict[str, str], b: Basis) -> list[dict]:
    """Shortfalls against plan (total, per type, per project), flagged claims, validation and evidence.
    ``names``: project names by code."""
    p, out = b.params, []
    real = M.added(t["realised"] for t in x["by_type"])
    plan = M.added(t["planned"] for t in x["by_type"])
    _short(out, "benefits_short", real, plan, BENEFITS["total"], "ai-roi-benefits-tiles", b)
    for t in x["by_type"]:
        label = "{benefit_type." + t["key"] + "}" if t["key"] else ""
        _short(out, "type_short", t["realised"] or 0, t["planned"] or 0, BENEFITS["group"].format(label=label),
               "ai-roi-benefits-by-type", b, t["key"])
    if x["selection"]["project"] == "all":
        for g in x["by_project"]:
            _short(out, "project_short", g["realised"] or 0, g["planned"] or 0,
                   BENEFITS["group"].format(label=names.get(g["key"] or "", g["key"])), "ai-roi-benefits-by-project", b,
                   g["key"])
    n = len(x["flagged"])
    if n:
        flagged = M.added(f["benefit_amount"] for f in x["flagged"])
        out.append(item("flagged", T.WARN, flagged, "ai-roi-flagged",
                        BENEFITS["flagged"].format(amount=fmt_usd(flagged))))
    pending = x["validation"]["pending"] or 0
    if real > 0 and pending / real > p.max_pending_share:
        out.append(item("pending", T.WARN, pending, "ai-roi-validation",
                        BENEFITS["pending"].format(share=fmt_share(pending / real))))
    modelled = x["by_evidence"]["modelled"] or 0
    if real > 0 and modelled / real > p.max_modelled_share:
        out.append(item("modelled", T.WARN, modelled, "ai-roi-evidence",
                        BENEFITS["modelled"].format(share=fmt_share(modelled / real))))
    return rank(out)
