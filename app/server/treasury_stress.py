"""13-Week Cash stress — what happens to the next 13 weeks when something goes wrong.

Pure, like `treasury_engine`: takes the same `TreasuryInputs`, applies named shocks,
re-runs `treasury_engine.forecast` and reads the result against minimum cash. Three
answers per request:

* **Stressed path** — the weekly cash line under the chosen shocks: lowest week,
  first week below minimum, funding needed, and what changed line by line.
* **Breaking point** — per shock on its own, the smallest severity (days late, % of
  sales, amount) at which cash first drops below minimum inside the 13 weeks. Found
  by bisection on the same engine (one-offs exactly).
* **Chance of a breach** — simulations that draw each open invoice's settlement
  date from its counterparty's own payment habit (mean ± spread), base and stressed.
  Counterparties are drawn independently, so this is the "normal noise" view; the
  named shocks are there for correlated, event-driven stress.

Shocks (dicts, `kind` + parameters):

* ``customer_delay``       — one customer's open invoices land `days` later, or
  never (`default: true`). New sales from that customer are not split out.
* ``collections_slowdown`` — every customer pays `days` later: open invoices and
  the collection lag on sales not yet invoiced.
* ``regional_disruption``  — a region's suppliers want paying `supplier_days_earlier`
  days sooner, and its share of sales invoiced from `from_week` on falls `sales_cut_pct` %
  (reaching cash after the usual collection lag). Region = the booking entity's
  region (AMER / EMEA / APAC).

Day shifts are added to each open invoice's *expected* settlement date (after the
engine has applied the counterparty's habit), so a bigger shock never helps cash.
* ``one_off``              — a single `amount` paid out in `week` (1–13).
"""
from __future__ import annotations

import random
from dataclasses import replace
from datetime import date, timedelta

from . import treasury_engine as te

KINDS = ("customer_delay", "collections_slowdown", "regional_disruption", "one_off")
ONE_OFF_ROW = {"id": "stress_one_off", "label": "Stress: one-off payment",
               "direction": "out", "method": "rule"}
# Severity searched for each kind's breaking point: (parameter, lowest, highest).
SEVERITY = {
    "customer_delay": ("days", 0, 180),
    "collections_slowdown": ("days", 0, 180),
    "regional_disruption": ("sales_cut_pct", 0, 100),
}
SIMULATIONS = 1000


def _open(inv: te.Invoice, as_of: date) -> bool:
    return inv.invoice_date <= as_of and (inv.paid_date is None or inv.paid_date > as_of)


def _shift(inv: te.Invoice, days: int) -> te.Invoice:
    return replace(inv, settle_shift=inv.settle_shift + days)


def _clean(shocks: list[dict]) -> list[dict]:
    return [s for s in shocks or [] if s.get("kind") in KINDS]


# --------------------------------------------------------------------------- #
# Applying shocks
# --------------------------------------------------------------------------- #
def apply_inputs(inp: te.TreasuryInputs, shocks: list[dict],
                 shares: dict[str, float] | None = None) -> te.TreasuryInputs:
    """Shocks that change invoices, lags or future invoicing, applied before the engine runs."""
    as_of = inp.as_of
    invoices = list(inp.invoices)
    lag = inp.receipts_lag_shift
    cuts = list(inp.sales_cuts)
    for s in _clean(shocks):
        kind = s["kind"]
        if kind == "customer_delay":
            cp, days, gone = s.get("counterparty"), int(s.get("days") or 0), bool(s.get("default"))
            out = []
            for inv in invoices:
                if inv.ledger == "ar" and inv.counterparty == cp and _open(inv, as_of):
                    if gone:
                        continue
                    inv = _shift(inv, days)
                out.append(inv)
            invoices = out
        elif kind == "collections_slowdown":
            days = int(s.get("days") or 0)
            invoices = [_shift(i, days) if i.ledger == "ar" and _open(i, as_of) else i
                        for i in invoices]
            lag += days
        elif kind == "regional_disruption":
            region, days = s.get("region"), int(s.get("supplier_days_earlier") or 0)
            invoices = [_shift(i, -days) if i.ledger == "ap" and i.region == region
                        and _open(i, as_of) else i for i in invoices]
            if s.get("sales_cut_pct"):
                if shares is None:
                    shares = region_sales_share(inp.invoices, as_of)
                week = min(te.WEEKS, max(1, int(s.get("from_week") or 1))) - 1
                cuts.append((te.week_windows(as_of)[week][0],
                             float(s["sales_cut_pct"]) / 100.0 * shares.get(region, 0.0)))
    return replace(inp, invoices=invoices, receipts_lag_shift=lag, sales_cuts=cuts)


def region_sales_share(invoices: list[te.Invoice], as_of: date) -> dict[str, float]:
    """Each region's share of trailing-3-month customer invoicing (what 'sales not
    yet invoiced' is made of)."""
    months = {te._period(date(*te._add_months(as_of.year, as_of.month, -k), 1))
              for k in range(te.RUN_RATE_MONTHS)}
    by: dict[str, float] = {}
    for i in invoices:
        if i.ledger == "ar" and i.region and te._period(i.invoice_date) in months:
            by[i.region] = by.get(i.region, 0.0) + i.amount
    total = sum(by.values())
    return {k: v / total for k, v in sorted(by.items())} if total else {}


def _apply_grid(out: dict, shocks: list[dict]) -> None:
    """Shocks that act on the weekly grid: one-off payments."""
    rows = {r["id"]: r for r in out["rows"]}
    for s in _clean(shocks):
        if s["kind"] == "one_off" and s.get("amount"):
            k = min(te.WEEKS, max(1, int(s.get("week") or 1))) - 1
            r = rows.get(ONE_OFF_ROW["id"])
            if r is None:
                r = {**ONE_OFF_ROW, "values": [0.0] * te.WEEKS}
                out["rows"].append(r)
                rows[r["id"]] = r
            r["values"][k] = te._r(r["values"][k] + float(s["amount"]))
    for r in out["rows"]:
        r["total"] = te._r(sum(r["values"]))


def path(rows: list[dict], opening: float, min_cash: float | None) -> dict:
    """Weekly cash from grid rows + its read against minimum cash."""
    net = [sum((1 if r["direction"] == "in" else -1) * r["values"][k] for r in rows)
           for k in range(te.WEEKS)]
    closing, cash = [], opening
    for n in net:
        cash += n
        closing.append(te._r(cash))
    low_k = min(range(te.WEEKS), key=lambda k: closing[k])
    breach = (next((k for k, c in enumerate(closing) if c < min_cash), None)
              if min_cash is not None else None)
    return {
        "closing_cash": closing, "net_flow": [te._r(n) for n in net],
        "lowest_cash": closing[low_k], "lowest_week": low_k,
        "first_breach_week": breach,
        "funding_needed": te._r(max(0.0, min_cash - closing[low_k])) if min_cash is not None else None,
        "headroom": te._r(closing[low_k] - min_cash) if min_cash is not None else None,
    }


def run(inp: te.TreasuryInputs, shocks: list[dict], min_cash: float | None = None,
        shares: dict[str, float] | None = None) -> dict:
    """The forecast under `shocks`, plus its weekly cash path against minimum cash."""
    min_cash = inp.min_cash if min_cash is None else min_cash
    if shares is None:
        shares = region_sales_share(inp.invoices, inp.as_of)
    out = te.forecast(apply_inputs(inp, shocks, shares))
    _apply_grid(out, shocks)
    out["path"] = path(out["rows"], inp.opening_cash, min_cash)
    return out


# --------------------------------------------------------------------------- #
# Breaking point
# --------------------------------------------------------------------------- #
def breaking_point(inp: te.TreasuryInputs, shocks: list[dict], index: int,
                   min_cash: float, shares: dict[str, float] | None = None) -> dict:
    """Smallest severity of shocks[index] that breaches minimum cash in 13 weeks,
    the other shocks held as chosen. `value` None = no breach even at the maximum."""
    shocks = _clean(shocks)
    s = shocks[index]
    kind = s["kind"]
    if shares is None:
        shares = region_sales_share(inp.invoices, inp.as_of)

    if kind == "one_off":
        others = shocks[:index] + shocks[index + 1:]
        closing = run(inp, others, min_cash, shares)["path"]["closing_cash"]
        k = min(te.WEEKS, max(1, int(s.get("week") or 1))) - 1
        room = min(closing[k:]) - min_cash
        return {"kind": kind, "parameter": "amount", "value": te._r(max(0.0, room)),
                "already_breached": room <= 0 or any(c < min_cash for c in closing[:k])}
    if kind == "customer_delay" and s.get("default"):
        breached = run(inp, shocks, min_cash, shares)["path"]["first_breach_week"] is not None
        return {"kind": kind, "parameter": "default", "value": None, "breaches": breached}

    param, lo, hi = SEVERITY[kind]

    def breaches(v: int) -> bool:
        trial = [dict(x, **{param: v}) if i == index else x for i, x in enumerate(shocks)]
        return run(inp, trial, min_cash, shares)["path"]["first_breach_week"] is not None

    if breaches(lo):
        return {"kind": kind, "parameter": param, "value": lo, "already_breached": True}
    if not breaches(hi):
        return {"kind": kind, "parameter": param, "value": None, "max_tested": hi,
                "already_breached": False}
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if breaches(mid):
            hi = mid
        else:
            lo = mid
    return {"kind": kind, "parameter": param, "value": hi, "already_breached": False}


# --------------------------------------------------------------------------- #
# Chance of a breach
# --------------------------------------------------------------------------- #
def _week(d: date, as_of: date) -> int | None:
    k = (d - as_of).days - 1
    return k // 7 if 0 <= k < 7 * te.WEEKS else None


def breach_probability(inp: te.TreasuryInputs, shocks: list[dict], min_cash: float,
                       sims: int = SIMULATIONS, seed: int = 7,
                       shares: dict[str, float] | None = None) -> dict:
    """Share of simulated 13-week paths that dip below minimum cash. Open invoices
    settle on a draw from their counterparty's habit (already past it → a draw just
    after the close), plus any shock's day shift; every other line stays as forecast."""
    base = run(inp, shocks, min_cash, shares)
    shocked = apply_inputs(inp, shocks, shares)
    as_of = shocked.as_of
    profiles, _ = te.build_profiles(shocked.invoices, as_of)
    fixed = [0.0] * te.WEEKS
    for r in base["rows"]:
        if r["method"] != "ai":
            sign = 1 if r["direction"] == "in" else -1
            for k in range(te.WEEKS):
                fixed[k] += sign * r["values"][k]
    open_inv = [(1.0 if i.ledger == "ar" else -1.0, i.amount, i.due_date, i.settle_shift,
                 profiles[(i.ledger, i.counterparty)])
                for i in shocked.invoices if _open(i, as_of)]

    rng = random.Random(seed)
    lows, breached = [], 0
    for _ in range(sims):
        net = list(fixed)
        for sign, amount, due, shift, p in open_inv:
            d = due + timedelta(days=round(rng.gauss(p.mean, p.sd)))
            if d <= as_of:
                d = as_of + timedelta(days=1 + round(abs(rng.gauss(0.0, p.sd))))
            if shift:
                d = max(d + timedelta(days=shift), as_of + timedelta(days=1))
            k = _week(te._roll_forward(d), as_of)
            if k is not None:
                net[k] += sign * amount
        cash, low = inp.opening_cash, float("inf")
        for n in net:
            cash += n
            low = min(low, cash)
        lows.append(low)
        breached += low < min_cash
    lows.sort()
    q = lambda f: te._r(lows[min(len(lows) - 1, int(f * (len(lows) - 1)))]) if lows else None  # noqa: E731
    return {"probability": round(breached / sims, 4) if sims else None, "simulations": sims,
            "lowest_cash": {"p10": q(0.1), "p50": q(0.5), "p90": q(0.9)}}


# --------------------------------------------------------------------------- #
# One request
# --------------------------------------------------------------------------- #
def stress(inp: te.TreasuryInputs, shocks: list[dict], min_cash: float | None = None,
           sims: int = SIMULATIONS) -> dict:
    """Base vs stressed path, line-by-line change, breaking points, breach chance,
    and the pick-lists (largest customers, regions) the UI offers."""
    shocks = _clean(shocks)
    min_cash = inp.min_cash if min_cash is None else min_cash
    shares = region_sales_share(inp.invoices, inp.as_of)
    base = run(inp, [], min_cash, shares)
    hit = run(inp, shocks, min_cash, shares) if shocks else base

    base_rows = {r["id"]: r for r in base["rows"]}
    changes = []
    for r in hit["rows"]:
        b = base_rows.get(r["id"], {"values": [0.0] * te.WEEKS})
        sign = 1 if r["direction"] == "in" else -1
        delta = [te._r(sign * (v - bv)) for v, bv in zip(r["values"], b["values"])]
        if any(abs(x) >= 0.5 for x in delta):
            changes.append({"id": r["id"], "label": r["label"], "direction": r["direction"],
                            "cash_effect": delta, "total": te._r(sum(delta))})

    open_ar: dict[str, float] = {}
    for i in inp.invoices:
        if i.ledger == "ar" and _open(i, inp.as_of):
            open_ar[i.counterparty] = open_ar.get(i.counterparty, 0.0) + i.amount
    ap_open: dict[str, float] = {}
    for i in inp.invoices:
        if i.ledger == "ap" and i.region and _open(i, inp.as_of):
            ap_open[i.region] = ap_open.get(i.region, 0.0) + i.amount

    return {
        "as_of": inp.as_of.isoformat(),
        "min_cash": te._r(min_cash) if min_cash is not None else None,
        "weeks": base["weeks"],
        "shocks": shocks,
        "base": base["path"],
        "stressed": hit["path"],
        "changes": changes,
        # Each shock on its own: combined, one breach would mask every other answer.
        "breaking_points": ([breaking_point(inp, [s], 0, min_cash, shares) for s in shocks]
                            if min_cash is not None else []),
        "probability": ({"base": breach_probability(inp, [], min_cash, sims, shares=shares),
                         "stressed": (breach_probability(inp, shocks, min_cash, sims, shares=shares)
                                      if shocks else None)}
                        if min_cash is not None and sims else None),
        "options": {
            "customers": [{"counterparty": k, "open_amount": te._r(v)}
                          for k, v in sorted(open_ar.items(), key=lambda kv: -kv[1])[:10]],
            "regions": [{"region": r, "sales_share": round(sh, 4),
                         "supplier_open": te._r(ap_open.get(r, 0.0))} for r, sh in shares.items()],
        },
    }
