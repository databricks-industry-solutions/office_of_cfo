"""The portfolio: each project's year to date, last three months and forward view, its phase, status and caveats.

Status and caveats are as at the close, whatever window is selected: benefits against plan are judged up to the
last closed month (``closed_ytd``), as only approved claims count and the month in close is still being approved.
The forward view is what a project is forecast to cost and return over the coming months if it carries on.
"""
from __future__ import annotations

from . import breakeven as BE
from . import forecast as F
from . import measures as M
from . import status
from . import tones as T
from .basis import Basis
from .periods import shift_period
from .spend import NO_PROJECT, UNALLOCATED, is_unallocated

def closed_ytd(close_ytd: list[str], as_at: str) -> list[str]:
    """The year to date up to the last closed month (the month in close, if it is the only one)."""
    return [m for m in close_ytd if m < as_at] or close_ytd


def run_rate_net(rows: list[dict], b: Basis, has_cost: bool) -> float | None:
    """Net AI return over the last N closed months (the run rate), for a project with project cost."""
    if not has_cost:
        return None
    last = [shift_period(b.as_at, -k) for k in range(1, b.params.at_risk_net_return_months + 1)]   # closed months
    cut = M.in_months(rows, last)
    return M.realised(cut) - M.ai_opex(cut)


def build_cost(rows: list[dict], b: Basis) -> tuple[float, float]:
    """Project spend (CapEx + OpEx) to the close: actual, and the plan for the same months."""
    to_date = [r for r in rows if r["fact_kind"] == "project_cost" and r["period"] <= b.as_at]
    actual = sum(r["amount"] or 0 for r in to_date if r["scenario"] == "actual")
    return actual, sum(r["amount"] or 0 for r in to_date if r["scenario"] == "plan")


def project_status(p: dict, rows: list[dict], breakeven_state: str, b: Basis, months: list[str]) -> dict:
    """Phase, status and caveats as at the close, over ``months`` (``closed_ytd``); the reason carries the evidence
    share. ``p``: the register's ``launch_period``, ``phase``, ``ramp_up_months`` and ``has_project_cost``."""
    y = M.in_months(rows, months)
    phase = status.project_phase(launch_period=p["launch_period"], register_phase=p.get("phase"),
                                 ramp_up_months=p.get("ramp_up_months"), b=b)
    spend, plan = build_cost(rows, b)
    has_cost = bool(p["has_project_cost"])
    st = status.project_status(phase=phase, has_project_cost=has_cost,
                               breakeven_state=breakeven_state, ytd_realised=M.realised(y), ytd_plan=M.planned(y),
                               run_rate_net=run_rate_net(rows, b, has_cost),
                               build_spend=spend, build_plan=plan, b=b,
                               evidence_share=M.realised_floor(y) / M.realised(y) if M.realised(y) > 0 else None,
                               rotu=M.rotu(y, b)["value"], rotu_target=M.rotu_target(y, b)["value"])
    real = M.realised(y)
    flags = status.project_flags(phase=phase, has_project_cost=has_cost, ytd_realised=real,
                                 ytd_plan=M.planned(y), run_rate_net=run_rate_net(rows, b, has_cost),
                                 evidence_share=M.realised_floor(y) / real if real > 0 else None, b=b)
    if real > 0 and "metered or attested" not in st["reason"]:
        st = {**st, "reason": f"{st['reason']}; {M.realised_floor(y) / real:.0%} metered or attested"}
    vs_plan = M.share(real, M.planned(y))
    return {**st, **phase, "flags": flags, "ytd_benefits": M.money(real),
            "ytd_plan": M.money(M.planned(y)), "ytd_vs_plan": {**vs_plan, "tone": T.attainment(vs_plan["value"], b)},
            "ytd_return": {"rotu": M.rotu(y, b), "rotu_target": M.rotu_target(y, b)},
            "project_spend_to_date": {"actual": M.money(spend), "plan": M.money(plan)}}


def recent(rows: list[dict], b: Basis) -> dict:
    """The return over the trend's base months (three by default), the stretch the forecast's trend is read from: between the
    year to date and the forecast, so a project falling from one to the other can be seen doing so."""
    n = b.params.trend_base_months
    last = M.in_months(rows, [shift_period(b.as_at, -k) for k in range(n, 0, -1)])
    return {"rotu": M.rotu(last, b), "rotu_target": M.rotu_target(last, b)}


def attainment(rotu: dict | None, target: dict | None) -> float | None:
    """Return on token spend as a share of what its target asks (1 = on target)."""
    if not rotu or rotu.get("value") is None:
        return None
    t = ((target or {}).get("value") or 0) + 1
    return (rotu["value"] + 1) / t if t > 0 else None


def diverges(item: dict) -> list[dict]:
    """A run project whose year to date and forecast fall on opposite sides of its target: say so, as the card's
    position is the forecast and the other cards judge the actuals. Always the closed year to date, so the flag does
    not come and go with the selected window."""
    if item["phase"] != "run" or not item.get("forward"):
        return []
    ytd = item["ytd_return"]
    a, f = attainment(ytd["rotu"], ytd["rotu_target"]), attainment(item["forward"]["rotu"],
                                                                  item["forward"]["rotu_target"])
    if a is None or f is None or (a >= 1) == (f >= 1):
        return []
    return [{"kind": "diverges", "severity": "warn",
             "label": f"Year to date {a:.0%} of target, forecast {f:.0%}"}]


def attainments(item: dict) -> dict:
    """The return as a share of target, for the window (actual), the trend's base months (recent) and the forward
    view, each with whether it reaches the target (the project's pop-up draws them as bars)."""
    def one(x: dict | None) -> dict:
        a = attainment(x["rotu"], x["rotu_target"]) if x else None
        return {"value": a, "tone": T.reached(a)}
    return {"actual": one(item), "recent": one(item.get("recent")), "forward": one(item.get("forward"))}


def quadrant(att: float, spend: float, split: float) -> str:
    """Above or under target, and forecast AI spend above or below the split (the typical project's)."""
    up, big = att >= 1 - T.EPS, spend > split
    return ("scale" if big else "grow") if up else ("review" if big else "watch")


def median(xs: list[float]) -> float:
    """The middle value (the mean of the two middle ones for an even count): one large project doesn't move it."""
    v = sorted(xs)
    n = len(v)
    return v[(n - 1) // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def placement(item: dict) -> tuple[str, float | None, float | None]:
    """Where a project goes on the portfolio card, with the attainment and spend that place it: its forward view
    (the decision is about the months ahead), or the window's figures without one.

    ``build``: no return expected yet; ``too_early``: no history to forecast from; ``no_forecast``: its forecast
    return or spend is n/a; else ``placed``."""
    f = item.get("forward")
    att, spend = (attainment(f["rotu"], f["rotu_target"]), f["ai_spend"]) if f else \
        (attainment(item["rotu"], item.get("rotu_target")), item["ai_spend"])
    if item["phase"] == "build":
        return "build", att, spend
    if any(x["kind"] == "too_early" for x in item.get("flags") or []):
        return "too_early", att, spend
    if att is None or (spend or 0) <= 0:
        return "no_forecast", att, spend
    return "placed", att, spend


def positions(items: list[dict]) -> tuple[list[dict], dict]:
    """Each project's ``position`` (attainment, quadrant, placement) and the spend split between the quadrants: the
    median forecast AI spend of the placed projects. Fewer than two placed: no card, so no quadrants."""
    placed = [placement(it) for it in items]
    spends = [s for kind, _, s in placed if kind == "placed"]
    split = median(spends) if len(spends) >= 2 else None
    out = [{"attainment": a, "placement": kind,
            "quadrant": quadrant(a, s, split) if kind == "placed" and split is not None else None}
           for kind, a, s in placed]
    return out, {"rule": "median", "value": split}


def ahead(rows: list[dict], b: Basis) -> list[str]:
    """Months after the close that the forward view covers: up to ``forward_months``, within the plans' horizon."""
    end = BE.horizon(rows, b.as_at)
    return [m for m in (shift_period(b.as_at, k) for k in range(1, b.params.forward_months + 1)) if m <= end]


def forward(rows: list[dict], b: Basis, months: list[str]) -> dict:
    """What a project is forecast to cost and return over ``months`` if it carries on: token spend on its trend for
    three months, then flat; other project cost on plan; benefits at plan x its realisation rate (``forecast.py``)."""
    f = F.rows_for(rows, b, months)
    spend = M.token_spend(f)
    r = M.money
    benefits, target = r(M.realised(f)), r(M.target_benefits(f)) if M.has_targets(f) else None
    return {"token_spend": r(spend), "ai_spend": r(M.ai_capex(f) + M.ai_opex(f)), "benefits": benefits,
            "target_benefits": target,
            # the benefits against what the target asks of the same spend: on it to the dollar shown
            "benefits_tone": T.NEUTRAL if benefits is None or target is None
            else T.GOOD if benefits >= target - T.ROUNDING_USD else T.BAD,
            "rotu": M.rotu(f, b), "rotu_target": M.rotu_target(f, b)}


def project_figures(a: list[dict], b: Basis, programme_spend) -> dict:
    """A project's figures for the window (``a``: its window rows)."""
    spend, realised = M.token_spend(a), M.realised(a)
    r = M.money
    return {"rotu": M.low_base(M.rotu(a, b), spend, programme_spend, b), "rotu_target": M.rotu_target(a, b),
            "token_spend": r(spend), "ai_spend": r(M.ai_capex(a) + M.ai_opex(a)), "benefits": r(realised),
            "net_ai_return": M.net_ai_return(a, b),
            "evidence_floor_share": M.share(M.realised_floor(a), realised)}


def buckets(none: list[dict]) -> list[dict]:
    """The window's spend with no project code: at a business unit, or unallocated (no business unit)."""
    out = []
    for key, part in ((NO_PROJECT, [r for r in none if not is_unallocated(r)]),
                      (UNALLOCATED, [r for r in none if is_unallocated(r)])):
        if M.token_spend(part) or M.ai_opex(part) or M.realised(part):
            out.append({"key": key, "bucket": True, "token_spend": M.money(M.token_spend(part)),
                        "ai_spend": M.money(M.ai_capex(part) + M.ai_opex(part)),
                        "benefits": M.money(M.realised(part))})
    return out


def programme(act: list[dict], scope: list[dict], b: Basis, months: list[str]) -> dict:
    """The selection as a whole (``act``: its window rows; ``scope``: every period, for the forward view)."""
    r = M.money
    return {"token_spend": r(M.token_spend(act)), "ai_spend": r(M.ai_capex(act) + M.ai_opex(act)),
            "benefits": r(M.realised(act)), "rotu": M.rotu(act, b),
            "rotu_target": M.rotu_target(act, b), "forward": forward(scope, b, months)}
