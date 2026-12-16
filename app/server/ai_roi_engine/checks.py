"""A benefit claim's automatic checks ("validate"), and the margin rate uplift is counted at.

The measured change itself (``measured_headroom``) comes from the claims view (``claims_view.sql``): the GL baseline
less the month's actual, less the other approved claims on the same cell.
"""
from __future__ import annotations

from .params import Params

WORST = {"fail": 3, "warn": 2, "pass": 1, "na": 0}


def key(r: dict) -> tuple:
    """The cell a claim and its business case share: project, unit, month, type and subtype."""
    return (r["project_code"], r["business_unit_id"], r["period"], r["benefit_type"], r["benefit_subtype"])


def plans(rows: list[dict]) -> dict[tuple, float]:
    """The business case's plan per cell, from the claims view's plan rows."""
    out: dict[tuple, float] = {}
    for r in rows:
        if r["scenario"] == "plan":
            out[key(r)] = out.get(key(r), 0.0) + float(r["benefit_amount"] or 0)
    return out


def checks(claim: dict, amount: float, evidence: str, plans: dict, rows: list[dict], p: Params) -> list[dict]:
    """The checks on a claim of ``amount`` with ``evidence`` (a proposed change's, if any): GL, business case,
    evidence, duplicates. ``rows``: every realised claim, for the duplicate check. A claim within
    ``gl_tolerance_usd`` of the measured change fits it (rounding); above ``plan_tolerance`` times its business
    case, it is questioned."""
    out = []
    room = claim.get("measured_headroom")
    acct = claim.get("affected_account")
    if room is None:
        out.append({"id": "gl", "label": "Measured change", "state": "na",
                    "detail": "No GL check applies to this type of benefit"})
    else:
        where = f"account {acct}" if acct else "revenue (at margin)"
        ok = amount <= room + p.gl_tolerance_usd
        out.append({"id": "gl", "label": "Measured change", "state": "pass" if ok else "fail",
                    "detail": (f"Within the measured change in {where}: ${room:,.0f} available" if ok else
                               f"Above the measured change in {where}: ${amount:,.0f} claimed, ${room:,.0f} available")})
    plan = plans.get(key(claim), 0.0)
    if plan <= 0:
        out.append({"id": "plan", "label": "Business case", "state": "warn",
                    "detail": "No business-case plan for this month"})
    else:
        share = amount / plan
        out.append({"id": "plan", "label": "Business case", "state": "pass" if share <= p.plan_tolerance else "warn",
                    "detail": (f"{share:.0f}x the business case (${plan:,.0f})" if share >= 3
                               else f"{share:.0%} of the business case (${plan:,.0f})")})
    out.append({"id": "evidence", "label": "Evidence", "state": "warn" if evidence == "modelled" else "pass",
                "detail": {"metered": "Metered: measured in the books or source systems",
                           "attested": "Attested: signed off by the business owner",
                           "modelled": "Model estimate: ask the owner for measured evidence"}.get(evidence, evidence)})
    dupes = [r for r in rows if r["benefit_id"] != claim["benefit_id"] and r["scenario"] == "realised"
             and r["validation_status"] != "rejected" and key(r) == key(claim)
             and r.get("affected_account") == acct and r["evidence_level"] == claim["evidence_level"]]
    # one stream may be claimed in parts by evidence level (some metered, some modelled): not a duplicate
    out.append({"id": "duplicate", "label": "Duplicates", "state": "fail" if dupes else "pass",
                "detail": f"{len(dupes)} other claim(s) with the same owner, unit, month, type and evidence" if dupes
                else "No other claim with the same owner, unit, month, type and evidence"})
    return out


def worst(items: list[dict]) -> str:
    """The worst state of a claim's checks (na without any)."""
    return max((c["state"] for c in items), key=lambda st: WORST[st], default="na")


def margins(rows: list[dict]) -> dict[str, float]:
    """The margin rate uplift is counted at, per BU: the BU's latest uplift claim's (the GL's gross margin,
    capped by the industry's contribution margin, at seed time)."""
    out: dict[str, tuple[str, float]] = {}
    for r in rows:
        if r["benefit_type"] == "revenue_uplift" and r.get("margin_rate"):
            bu = r["business_unit_id"]
            if bu not in out or r["period"] > out[bu][0]:
                out[bu] = (r["period"], float(r["margin_rate"]))
    return {bu: rate for bu, (_, rate) in out.items()}


def at_margin(revenue: float, margin: float) -> float:
    """Revenue uplift counts at margin: a revenue gain is never compared with cost at its full value."""
    return revenue * margin


def totals(claims: list[dict]) -> dict[str, dict]:
    """Count and amount of claims open (pending or in review), approved, declined, and flagged (any of them)."""
    out = {k: {"count": 0, "amount": 0.0} for k in ("open", "approved", "declined", "flagged")}
    for c in claims:
        bucket = {"pending": "open", "in_review": "open"}.get(c["workflow"], c["workflow"])
        out[bucket]["count"] += 1
        out[bucket]["amount"] = round(out[bucket]["amount"] + c["amount"], 2)
        if c["flagged"]:
            out["flagged"]["count"] += 1
            out["flagged"]["amount"] = round(out["flagged"]["amount"] + c["amount"], 2)
    return out
