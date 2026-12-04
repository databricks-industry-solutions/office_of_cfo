"""The benefits tab: approved benefits against plan by type, project and month, evidence, sign-off, uplift and the
context figures that are never counted.

``act``: fact rows of the window's actual months (no forecast here); ``claims``: the claims view's realised rows for
the same months, by the period they count in (a late decision counts in the month it was made).
"""
from __future__ import annotations

from collections import defaultdict

from . import measures as M
from . import tones as T
from .basis import Basis
from .periods import shift_period


def of_plan(realised: float | None, planned: float | None, b: Basis) -> dict:
    """Approved benefits as a share of plan (none without a plan), with its tone."""
    ratio = (realised or 0) / planned if (planned or 0) > 0 else None
    return {"value": ratio, "tone": T.attainment(ratio, b)}


def by(act: list[dict], key, b: Basis) -> list[dict]:
    """Approved benefits and plan per ``key(row)``, sorted by key, with the attainment's tone."""
    out: dict = defaultdict(lambda: {"realised": 0.0, "planned": 0.0})
    for r in act:
        if M.is_counted_realised(r):
            out[key(r)]["realised"] += r["amount"] or 0
        elif M.is_counted_plan(r):
            out[key(r)]["planned"] += r["amount"] or 0
    rows = [{"key": k, "realised": M.money(v["realised"]), "planned": M.money(v["planned"])}
            for k, v in sorted(out.items(), key=lambda kv: str(kv[0]))]
    return [{**x, "tone": of_plan(x["realised"], x["planned"], b)["tone"]} for x in rows]


def benefit_kind(r: dict) -> str:
    """A benefit's type, with productivity split by subtype (headcount reduction, hiring avoided)."""
    return r["benefit_type"] if r["benefit_type"] != "productivity" else f"productivity:{r['benefit_subtype']}"


def figures(act: list[dict], claims: list[dict], b: Basis) -> dict:
    """Approved claims only, as everywhere: uplift and the context figures leave out pending ones. ``of_plan``:
    the types' approved benefits against their plan, added as the tiles add them."""
    counted = [r for r in claims if r["validation_status"] == "validated" and not r["flagged"]]
    uplift = [r for r in counted if r["benefit_type"] == "revenue_uplift"]
    r2 = M.money
    types = by(act, benefit_kind, b)
    return {"by_type": types,
            "of_plan": of_plan(M.added(t["realised"] for t in types), M.added(t["planned"] for t in types), b),
            "by_project": by(act, lambda r: r["project_code"], b),
            "by_evidence": {e: r2(sum(r["amount"] or 0 for r in act if M.is_counted_realised(r)
                                      and r["evidence_level"] == e)) for e in ("metered", "attested", "modelled")},
            "validation": {"validated": r2(M.realised(act)), "pending": r2(M.realised_pending(act)),
                           "rejected": r2(sum(r["benefit_amount"] or 0 for r in claims
                                              if r["validation_status"] == "rejected"))},
            "revenue_uplift": {"revenue": r2(sum(r["revenue_amount"] or 0 for r in uplift)),
                               "margin": r2(sum(r["benefit_amount"] or 0 for r in uplift))},
            "context": {"losses_avoided": r2(sum(r["benefit_amount"] or 0 for r in counted
                                                 if r["benefit_type"] == "losses_avoided")),
                        "hours_saved": r2(sum(r["hours"] or 0 for r in counted
                                              if r["benefit_subtype"] == "time_saved"))}}


def pending_in_close(rows: list[dict], b: Basis, months: list[str]) -> float | None:
    """The month in close's claims waiting for review, when the window runs to the last closed month (the month the
    chart shows after it); None otherwise. Beside the window's pending figure, so it does not read as an empty queue."""
    if not months or months[-1] != shift_period(b.as_at, -1):
        return None
    return M.money(M.realised_pending(M.in_months(rows, [b.as_at])))


def by_month(rows: list[dict], act: list[dict], b: Basis, months: list[str]) -> list[dict]:
    """The window's months, and the month in close after them when the window runs to the last closed month: the
    chart shows it as an estimate (approved and pending claims), though no headline figure counts it, nor judges
    it: its tone is None."""
    months, cut = list(months), list(act)
    if months and months[-1] == shift_period(b.as_at, -1):
        months.append(b.as_at)
        cut += M.in_months(rows, [b.as_at])
    out = []
    for m in months:
        x = M.in_months(cut, [m])
        real, planned = M.money(M.realised(x)), M.money(M.planned(x))
        out.append({"period": m, "realised": real, "pending": M.money(M.realised_pending(x)), "planned": planned,
                    "tone": None if m == b.as_at else of_plan(real, planned, b)["tone"]})
    return out
