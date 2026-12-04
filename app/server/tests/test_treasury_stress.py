"""Tests for 13-Week Cash stress (treasury_stress). Pure: hand-built TreasuryInputs."""
from __future__ import annotations

import pathlib
import sys
from datetime import date, timedelta

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server import treasury_engine as te
from server import treasury_stress as ts

AS_OF = date(2026, 6, 30)  # Tuesday


def _inv(ledger, i, cp, amount, inv_date, terms=30, lag=0, region="AMER", open_=False):
    due = inv_date + timedelta(days=terms)
    paid = None if open_ else due + timedelta(days=lag)
    return te.Invoice(ledger, f"{ledger}-{cp}-{i}", cp, amount, terms, inv_date, due, paid, region)


def _book():
    """Settled history for two customers and one supplier, plus open items."""
    out = []
    for k in range(30):
        d = date(2025, 10, 1) + timedelta(days=7 * k)
        if d + timedelta(days=30) < AS_OF:
            out += [_inv("ar", k, "Big Co", 1000.0, d, lag=2),
                    _inv("ar", k, "Small Co", 300.0, d, lag=0, region="APAC"),
                    _inv("ap", k, "Vendor", 400.0, d, lag=0, region="APAC")]
    out += [_inv("ar", "o1", "Big Co", 50_000.0, date(2026, 6, 10), open_=True),
            _inv("ar", "o2", "Small Co", 20_000.0, date(2026, 6, 20), region="APAC", open_=True),
            _inv("ap", "o3", "Vendor", 30_000.0, date(2026, 6, 25), region="APAC", open_=True)]
    return out


def _inputs(**kw):
    base = dict(as_of=AS_OF, opening_cash=100_000.0, invoices=_book(), fixed=[],
                other_daily={}, revenue_forecast={}, min_cash=60_000.0)
    base.update(kw)
    return te.TreasuryInputs(**base)


def _row(out, rid):
    return next(r for r in out["rows"] if r["id"] == rid)


# ---------------------------------------------------------------- applying shocks
def test_customer_default_drops_only_that_customers_open_invoices():
    inp = _inputs()
    shocked = ts.apply_inputs(inp, [{"kind": "customer_delay", "counterparty": "Big Co", "default": True}])
    ids = {i.invoice_id for i in shocked.invoices}
    assert "ar-Big Co-o1" not in ids and "ar-Small Co-o2" in ids
    assert sum(1 for i in shocked.invoices if i.counterparty == "Big Co") == \
        sum(1 for i in inp.invoices if i.counterparty == "Big Co") - 1      # history kept


def test_customer_delay_moves_its_receipt_later():
    inp = _inputs()
    base = te.forecast(inp)
    out = ts.run(inp, [{"kind": "customer_delay", "counterparty": "Big Co", "days": 21}])
    b, s = _row(base, "receipts_open")["values"], _row(out, "receipts_open")["values"]
    first = lambda v: next(k for k, x in enumerate(v) if x >= 50_000.0)  # noqa: E731
    assert first(s) == first(b) + 3


def test_collections_slowdown_shifts_open_ar_and_new_sales_lag():
    inp = _inputs()
    shocked = ts.apply_inputs(inp, [{"kind": "collections_slowdown", "days": 10}])
    assert shocked.receipts_lag_shift == 10
    o1 = next(i for i in shocked.invoices if i.invoice_id == "ar-Big Co-o1")
    assert o1.settle_shift == 10 and o1.due_date == date(2026, 6, 10) + timedelta(days=30)
    settled = [i for i in shocked.invoices if i.paid_date and i.paid_date <= AS_OF]
    assert settled == [i for i in inp.invoices if i.paid_date and i.paid_date <= AS_OF]


def test_regional_disruption_pulls_only_that_regions_supplier_payments_forward():
    inp = _inputs(invoices=_book() + [_inv("ap", "o4", "Vendor", 10_000.0, date(2026, 6, 25),
                                           region="EMEA", open_=True)])
    shocked = ts.apply_inputs(inp, [{"kind": "regional_disruption", "region": "APAC",
                                     "supplier_days_earlier": 14}])
    by = {i.invoice_id: i.settle_shift for i in shocked.invoices}
    assert by["ap-Vendor-o3"] == -14 and by["ap-Vendor-o4"] == 0


def _overdue_book():
    """One customer with a wide payment habit (sd ~12) and one invoice 5 days overdue."""
    out = []
    for k, lag in enumerate([-15, -5, 0, 5, 15, -10, 10, 0, -20, 20] * 2):
        out.append(_inv("ar", k, "Wobbly Co", 100.0, date(2025, 9, 1) + timedelta(days=7 * k), lag=lag))
    out.append(_inv("ar", "late", "Wobbly Co", 80_000.0, AS_OF - timedelta(days=35), open_=True))
    return out


def test_delay_on_an_overdue_invoice_never_brings_cash_earlier():
    inp = _inputs(invoices=_overdue_book())
    def expected(days):
        out = ts.run(inp, [{"kind": "customer_delay", "counterparty": "Wobbly Co", "days": days}])
        return date.fromisoformat(next(i for i in out["items"] if i["invoice_id"] == "ar-Wobbly Co-late")["expected_date"])
    dates = [expected(d) for d in range(0, 31)]
    assert all(b >= a for a, b in zip(dates, dates[1:]))
    assert dates[5] > dates[0] and (dates[21] - dates[0]).days >= 21


def test_delay_never_lowers_the_simulated_breach_chance():
    inp = _inputs(invoices=_overdue_book(), opening_cash=50_000.0)
    probs = [ts.breach_probability(inp, [{"kind": "customer_delay", "counterparty": "Wobbly Co",
                                          "days": d}], 60_000.0, sims=300)["probability"]
             for d in (0, 3, 7, 14, 30)]
    assert all(b >= a for a, b in zip(probs, probs[1:]))


def test_regional_sales_cut_reaches_cash_after_the_collection_lag():
    inp = _inputs(revenue_forecast={"2026-07": 31_000.0, "2026-08": 31_000.0, "2026-09": 30_000.0,
                                    "2026-10": 31_000.0})
    shares = ts.region_sales_share(inp.invoices, AS_OF)
    assert sum(shares.values()) == pytest.approx(1.0) and shares["APAC"] > 0
    base = ts.run(inp, [])
    out = ts.run(inp, [{"kind": "regional_disruption", "region": "APAC", "sales_cut_pct": 50,
                        "from_week": 3}])
    b, s = _row(base, "receipts_new")["values"], _row(out, "receipts_new")["values"]
    lag = out["assumptions"]["receipts_lag_days"]
    cut_start = date.fromisoformat(out["weeks"][2]["start"])
    first_hit = te._roll_forward(cut_start + timedelta(days=lag))
    hit_week = next(k for k, w in enumerate(out["weeks"]) if date.fromisoformat(w["end"]) >= first_hit)
    assert hit_week > 2                                  # sales cut in W3 are not collected in W3
    assert s[:hit_week] == b[:hit_week]
    assert s[12] == pytest.approx(b[12] * (1 - 0.5 * shares["APAC"]), abs=0.05)


def test_one_off_adds_a_row_and_lowers_cash_from_its_week():
    inp = _inputs()
    base = ts.run(inp, [])
    out = ts.run(inp, [{"kind": "one_off", "amount": 25_000.0, "week": 4}])
    assert _row(out, "stress_one_off")["values"][3] == 25_000.0
    b, s = base["path"]["closing_cash"], out["path"]["closing_cash"]
    assert s[:3] == b[:3] and all(x == pytest.approx(y - 25_000.0) for x, y in zip(s[3:], b[3:]))


def test_unknown_shocks_are_ignored():
    inp = _inputs()
    assert ts.run(inp, [{"kind": "asteroid"}])["path"] == ts.run(inp, [])["path"]


# ---------------------------------------------------------------- path + breaking point
def test_path_reports_breach_and_funding_needed():
    rows = [{"direction": "out", "values": [10.0] * te.WEEKS}]
    p = ts.path(rows, 100.0, 50.0)
    assert p["closing_cash"][-1] == -30.0 and p["first_breach_week"] == 5
    assert p["funding_needed"] == 80.0 and p["headroom"] == -80.0


def test_one_off_breaking_point_is_exact_headroom():
    inp = _inputs()
    bp = ts.breaking_point(inp, [{"kind": "one_off", "amount": 1.0, "week": 2}], 0, 60_000.0)
    assert bp["value"] > 0 and not bp["already_breached"]
    def breach(a):
        return ts.run(inp, [{"kind": "one_off", "amount": a, "week": 2}], 60_000.0)["path"]["first_breach_week"]
    assert breach(bp["value"] - 1.0) is None and breach(bp["value"] + 1.0) is not None


def test_slowdown_breaking_point_is_the_first_breaching_day():
    inp = _inputs()
    floor = ts.run(inp, [])["path"]["lowest_cash"] - 1.0      # base case just clears it
    shocks = [{"kind": "collections_slowdown", "days": 0}]
    bp = ts.breaking_point(inp, shocks, 0, floor)
    assert bp["parameter"] == "days" and bp["value"] is not None and not bp["already_breached"]
    def breach(d):
        return ts.run(inp, [{"kind": "collections_slowdown", "days": d}], floor)["path"]["first_breach_week"]
    assert breach(bp["value"]) is not None and breach(bp["value"] - 1) is None


def test_breaking_point_none_when_never_breached_and_flag_when_already():
    inp = _inputs()
    never = ts.breaking_point(inp, [{"kind": "regional_disruption", "region": "APAC"}], 0, 0.0)
    assert never["value"] is None and never["max_tested"] == 100
    already = ts.breaking_point(inp, [{"kind": "collections_slowdown"}], 0, 10_000_000.0)
    assert already["already_breached"] and already["value"] == 0


# ---------------------------------------------------------------- chance of a breach
def test_breach_probability_bounds_and_determinism():
    inp = _inputs()
    assert ts.breach_probability(inp, [], 0.0, sims=200)["probability"] == 0.0
    assert ts.breach_probability(inp, [], 10_000_000.0, sims=200)["probability"] == 1.0
    a = ts.breach_probability(inp, [], 150_000.0, sims=300)
    assert a == ts.breach_probability(inp, [], 150_000.0, sims=300)
    lc = a["lowest_cash"]
    assert lc["p10"] <= lc["p50"] <= lc["p90"]


def test_stress_bundles_paths_changes_and_options():
    inp = _inputs()
    out = ts.stress(inp, [{"kind": "customer_delay", "counterparty": "Big Co", "default": True}], sims=100)
    assert out["stressed"]["lowest_cash"] < out["base"]["lowest_cash"]
    ch = {c["id"]: c for c in out["changes"]}
    assert ch["receipts_open"]["total"] == pytest.approx(-50_000.0)
    assert out["options"]["customers"][0] == {"counterparty": "Big Co", "open_amount": 50_000.0}
    assert {r["region"] for r in out["options"]["regions"]} == {"AMER", "APAC"}
    assert out["probability"]["stressed"] is not None and len(out["breaking_points"]) == 1
    # Breaking points are per shock on its own, not masked by the others.
    two = ts.stress(inp, [{"kind": "one_off", "amount": 10_000_000.0, "week": 1},
                          {"kind": "one_off", "amount": 1.0, "week": 2}], sims=0)
    assert not two["breaking_points"][1]["already_breached"]
    assert ts.stress(inp, [], sims=100)["probability"]["stressed"] is None


def test_route_runs_shocks_and_shifts_display_weeks(monkeypatch):
    from server.routes import treasury as route

    monkeypatch.setattr(route, "get_inputs", lambda as_of, min_cash=None: _inputs(
        min_cash=min_cash if min_cash is not None else 60_000.0))
    monkeypatch.setattr(route, "month_offset", lambda: 4)
    out = route.thirteen_week_stress(route.StressIn(
        shocks=[{"kind": "one_off", "amount": 1000.0, "week": 1}], min_cash=50_000.0, simulations=50))
    assert out["min_cash"] == 50_000.0 and out["display_as_of"] == "2026-10-31"
    starts = [date.fromisoformat(w["display_start"]) for w in out["weeks"]]
    assert all((b - a).days == 7 for a, b in zip(starts, starts[1:]))
    assert out["stressed"]["closing_cash"][0] == pytest.approx(out["base"]["closing_cash"][0] - 1000.0)
