"""13-Week Cash accuracy backtest — replay past closes and score them against what
was actually paid.

Pure, like `treasury_engine`: hand it the invoice history and a cutoff (the last day
whose settlements are known) and it re-runs the AI payment-habit forecast from many
past as-of dates, one week apart. Each replay sees only invoices settled on or
before its own as-of date (the engine's no-look-ahead rule), so every replayed
forecast is one we really could have made that day. The invoice's recorded
`paid_date` is the actual.

Scope: the AI-predicted rows (open customer and supplier invoices) — the lines whose
accuracy the confidence chips promise. Every replay is scored against a spreadsheet
baseline that assumes each invoice settles on its due date, so the result reads
"AI vs due date", not just an error number.

What comes back:

* **Error by weeks ahead** — WAPE (|forecast − actual| / actual, summed over replays)
  and timing bias for each of the 13 weeks, per row and net, AI vs due date. The
  open book runs off (most of it settles inside ~9 weeks), so each week also says
  what share of the flow it holds.
* **Cash-at-risk bands** — across replays, the P10 / P50 / P90 of the cumulative
  net error by week: "by week 8 the actual landed inside this range eight times in
  ten".
* **Chip calibration** — for each confidence chip, how often invoices really settled
  within ±3.5 days of the date we showed (the chip's own promise), against the band
  the chip promises.

Payments after `cutoff` are not known yet: an invoice still unpaid at the cutoff is a
miss for its chip, and its days-off counts as at least the days from the expected
date to the cutoff (a lower bound), so the worst misses are never dropped.
"""
from __future__ import annotations

from datetime import date, timedelta

from . import treasury_engine as te

HORIZON = te.WEEKS
STEP_DAYS = 7
# Weeks of history before the first replay, so payment habits have something to
# learn from (the engine shrinks thin histories, but zero history is just the mean).
WARMUP_WEEKS = 13

AI_ROWS = [r for r in te.ROWS if r["method"] == "ai"]
_ROW_OF = {"ar": "receipts_open", "ap": "suppliers_open"}
_SIGN = {"receipts_open": 1.0, "suppliers_open": -1.0}
# The chance each chip promises that the invoice settles within ±3.5 days of the date
# shown (treasury_engine.confidence thresholds). Days are whole, so ±3.5 means ≤ 3.
HIT_DAYS = int(te._CONF_WINDOW)
PROMISE = {"high": (te._HIGH, 1.0), "medium": (te._MEDIUM, te._HIGH), "low": (0.0, te._MEDIUM)}


def origins(first_day: date, cutoff: date, step_days: int = STEP_DAYS,
            warmup_weeks: int = WARMUP_WEEKS) -> list[date]:
    """Weekly as-of dates whose whole 13-week horizon has settled by `cutoff`,
    anchored on the latest possible one and stepping back."""
    last = cutoff - timedelta(days=7 * HORIZON)
    first = first_day + timedelta(days=7 * warmup_weeks)
    out = []
    d = last
    while d >= first:
        out.append(d)
        d -= timedelta(days=step_days)
    return sorted(out)


def _week_of(d: date | None, as_of: date) -> int | None:
    """0-based forecast week holding `d` (weeks start the day after `as_of`)."""
    if d is None:
        return None
    k = (d - as_of).days - 1
    return k // 7 if 0 <= k < 7 * HORIZON else None


def _due_date_guess(inv: te.Invoice, as_of: date) -> date:
    """The spreadsheet baseline: settles on the due date; already overdue → next
    business day after the close."""
    if inv.due_date > as_of:
        return te._roll_forward(inv.due_date)
    return te._roll_forward(as_of + timedelta(days=1))


def _days_off(paid: date | None, guess: date, cutoff: date) -> int:
    """Actual − forecast in days; unpaid by `cutoff` → at least cutoff − forecast."""
    if paid is not None and paid <= cutoff:
        return (paid - guess).days
    return max(0, (cutoff - guess).days)


def replay(invoices: list[te.Invoice], as_of: date, cutoff: date) -> dict:
    """One past forecast vs what happened by `cutoff`: weekly forecast / due-date /
    actual amounts per AI row, plus each open invoice's chip and whether it landed."""
    profiles, _ = te.build_profiles(invoices, as_of)
    grid = {r["id"]: {k: [0.0] * HORIZON for k in ("ai", "due", "actual")} for r in AI_ROWS}
    landed = []
    for inv in invoices:
        if not (inv.invoice_date <= as_of and (inv.paid_date is None or inv.paid_date > as_of)):
            continue
        row = grid[_ROW_OF[inv.ledger]]
        paid = inv.paid_date if inv.paid_date is not None and inv.paid_date <= cutoff else None
        when, conf, _past = te.expected_settlement(inv, profiles[(inv.ledger, inv.counterparty)], as_of)
        pw, dw, aw = (_week_of(when, as_of), _week_of(_due_date_guess(inv, as_of), as_of),
                      _week_of(paid, as_of))
        for key, w in (("ai", pw), ("due", dw), ("actual", aw)):
            if w is not None:
                row[key][w] += inv.amount
        if pw is not None:
            landed.append({"confidence": conf, "amount": inv.amount,
                           "hit": paid is not None and abs((paid - when).days) <= HIT_DAYS,
                           "days_error": _days_off(paid, when, cutoff),
                           "due_days_error": _days_off(paid, _due_date_guess(inv, as_of), cutoff)})
    return {"as_of": as_of, "grid": grid, "landed": landed}


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #
def _r(x: float | None, nd: int = 4) -> float | None:
    return None if x is None else round(x, nd)


def _ratio(num: float, den: float) -> float | None:
    return num / den if den else None


def percentile(xs: list[float], q: float) -> float | None:
    """Linear-interpolated percentile, q in [0, 1]."""
    if not xs:
        return None
    s = sorted(xs)
    pos = q * (len(s) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def _score(pairs: list[tuple[float, float, float]], bias: bool = True) -> dict:
    """WAPE (+ bias) for (ai, due, actual) triples, both methods. Bias is a timing
    measure, so it only means something per week: over the whole horizon the same
    invoices settle either way and it nets to ~0."""
    act = sum(a for _p, _d, a in pairs)
    out = {
        "actual": round(act, 2),
        "wape": _r(_ratio(sum(abs(p - a) for p, _d, a in pairs), act)),
        "due_date_wape": _r(_ratio(sum(abs(d - a) for _p, d, a in pairs), act)),
    }
    if bias:
        out["bias"] = _r(_ratio(sum(p - a for p, _d, a in pairs), act))
        out["due_date_bias"] = _r(_ratio(sum(d - a for _p, d, a in pairs), act))
    return out


def _verdict(rate: float | None, band: tuple[float, float]) -> str | None:
    if rate is None:
        return None
    lo, hi = band
    return "over_confident" if rate < lo else "under_confident" if rate > hi else "calibrated"


def backtest(invoices: list[te.Invoice], cutoff: date, first_day: date | None = None,
             step_days: int = STEP_DAYS) -> dict:
    """Replay every weekly origin up to `cutoff` and score accuracy, cash-at-risk
    bands and confidence-chip calibration."""
    if first_day is None:
        first_day = min((i.invoice_date for i in invoices), default=cutoff)
    runs = [replay(invoices, d, cutoff) for d in origins(first_day, cutoff, step_days)]

    rows = []
    for spec in AI_ROWS:
        g = [run["grid"][spec["id"]] for run in runs]
        overall = _score([(x["ai"][k], x["due"][k], x["actual"][k])
                          for x in g for k in range(HORIZON)], bias=False)
        # share_of_flow: how much of the open book settles that week — the open
        # book runs off, so late weeks score a sliver and their % error is noise.
        by_h = []
        for k in range(HORIZON):
            wk = _score([(x["ai"][k], x["due"][k], x["actual"][k]) for x in g])
            by_h.append({"week": k + 1, **wk,
                         "share_of_flow": _r(_ratio(wk["actual"], overall["actual"]))})
        rows.append({"id": spec["id"], "label": spec["label"], **overall, "by_week": by_h})

    # Net (receipts − payments): error as a share of gross flow, since net can sit
    # near zero; the cumulative error by week is the cash-at-risk band.
    net_by_h = []
    for k in range(HORIZON):
        err = due_err = gross = 0.0
        cum_ai, cum_due = [], []
        for run in runs:
            def net(key: str, upto: int) -> float:
                return sum(_SIGN[rid] * sum(run["grid"][rid][key][:upto + 1]) for rid in _SIGN)

            def wk(key: str) -> float:
                return sum(_SIGN[rid] * run["grid"][rid][key][k] for rid in _SIGN)
            err += abs(wk("ai") - wk("actual"))
            due_err += abs(wk("due") - wk("actual"))
            gross += sum(run["grid"][rid]["actual"][k] for rid in _SIGN)
            cum_ai.append(net("ai", k) - net("actual", k))
            cum_due.append(net("due", k) - net("actual", k))
        net_by_h.append({
            "week": k + 1,
            "error_share": _r(_ratio(err, gross)),
            "due_date_error_share": _r(_ratio(due_err, gross)),
            "cash_error": {q: _r(percentile(cum_ai, v), 2)
                           for q, v in (("p10", 0.1), ("p50", 0.5), ("p90", 0.9))},
            "due_date_cash_error": {q: _r(percentile(cum_due, v), 2)
                                    for q, v in (("p10", 0.1), ("p50", 0.5), ("p90", 0.9))},
        })

    landed = [x for run in runs for x in run["landed"]]
    chips = []
    for chip, band in PROMISE.items():
        xs = [x for x in landed if x["confidence"] == chip]
        amt = sum(x["amount"] for x in xs)
        rate = _ratio(sum(1 for x in xs if x["hit"]), len(xs))
        chips.append({
            "confidence": chip, "promised": {"min": band[0], "max": band[1]},
            "invoices": len(xs), "amount": round(amt, 2),
            "hit_rate": _r(rate),
            "amount_hit_rate": _r(_ratio(sum(x["amount"] for x in xs if x["hit"]), amt)),
            "verdict": _verdict(rate, band),
        })

    days = [x["days_error"] for x in landed]
    due_days = [x["due_days_error"] for x in landed]
    return {
        "cutoff": cutoff.isoformat(),
        "horizon_weeks": HORIZON,
        "replays": {"count": len(runs), "step_days": step_days,
                    "first_as_of": runs[0]["as_of"].isoformat() if runs else None,
                    "last_as_of": runs[-1]["as_of"].isoformat() if runs else None,
                    "invoices_scored": len(landed)},
        "rows": rows,
        "net": net_by_h,
        "confidence": chips,
        "days_error": {
            "mae": _r(_ratio(sum(abs(x) for x in days), len(days)), 2),
            "due_date_mae": _r(_ratio(sum(abs(x) for x in due_days), len(due_days)), 2),
            **{q: _r(percentile([float(x) for x in days], v), 1)
               for q, v in (("p10", 0.1), ("p50", 0.5), ("p90", 0.9))},
        },
    }
