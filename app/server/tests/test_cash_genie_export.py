"""Tests for the Cash Flow Forecasting Genie tables (cash_genie_export). Pure:
hand-built treasury inputs, same shapes the app's engines return."""
from __future__ import annotations

import pathlib
import sys
from datetime import date, timedelta

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server import cash_genie_export as cge  # noqa: E402
from server import treasury_backtest as tb  # noqa: E402
from server import treasury_engine as te  # noqa: E402
from server.tests.test_treasury_stress import AS_OF, _inputs  # noqa: E402


@pytest.fixture(scope="module")
def built():
    inp = _inputs()
    fc = te.forecast(inp)
    bt = tb.backtest(inp.invoices, AS_OF)
    return inp, fc, bt


def _cols(t):
    return [c[0] for c in t.columns]


def test_every_row_matches_its_columns(built):
    inp, fc, bt = built
    tables = [cge.weekly(fc), cge.lines(fc), cge.invoices(fc, inp), cge.drivers(fc),
              cge.accuracy(bt, AS_OF), cge.stress_limits(inp, fc)]
    for t in tables:
        assert t.rows and all(len(r) == len(t.columns) for r in t.rows), t.name
        assert t.name.startswith("cash_") and t.comment


def test_weekly_matches_the_forecast_summary(built):
    _inp, fc, _bt = built
    t = cge.weekly(fc)
    c = _cols(t)
    rows = [dict(zip(c, r)) for r in t.rows]
    assert [r["week"] for r in rows] == list(range(1, te.WEEKS + 1))
    assert [r["closing_cash"] for r in rows] == fc["summary"]["closing_cash"]
    assert sum(r["is_lowest_week"] for r in rows) == 1
    assert all(r["headroom_vs_min"] == pytest.approx(r["closing_cash"] - r["min_cash"], abs=0.01) for r in rows)


def test_lines_sum_to_each_weeks_net_flow(built):
    _inp, fc, _bt = built
    t = cge.lines(fc)
    c = _cols(t)
    by_week: dict[int, float] = {}
    for r in t.rows:
        d = dict(zip(c, r))
        by_week[d["week"]] = by_week.get(d["week"], 0.0) + d["cash_effect"]
    assert [round(by_week[k + 1], 2) for k in range(te.WEEKS)] == pytest.approx(fc["summary"]["net_flow"], abs=0.05)


def test_invoices_carry_region_week_and_overdue_days(built):
    inp, fc, _bt = built
    t = cge.invoices(fc, inp)
    c = _cols(t)
    rows = {r[c.index("invoice_id")]: dict(zip(c, r)) for r in t.rows}
    big = rows["ar-Big Co-o1"]
    assert big["ledger"] == "customer" and big["region"] == "AMER" and big["days_past_due"] == 0
    assert 1 <= big["week"] <= te.WEEKS
    assert rows["ap-Vendor-o3"]["ledger"] == "supplier"


def test_stress_limits_cover_each_shock_kind(built):
    inp, fc, _bt = built
    t = cge.stress_limits(inp, fc)
    c = _cols(t)
    shocks = {r[c.index("shock")] for r in t.rows}
    assert shocks == {"collections_slowdown", "customer_late", "customer_default",
                      "regional_sales_cut", "one_off_payment"}
    one_offs = [dict(zip(c, r)) for r in t.rows if r[c.index("shock")] == "one_off_payment"]
    assert [o["subject"] for o in one_offs] == [f"W{k}" for k in range(1, te.WEEKS + 1)]
    assert all(o["summary"] for o in one_offs)


def test_accuracy_has_chip_rows_and_days_off(built):
    _inp, _fc, bt = built
    t = cge.accuracy(bt, AS_OF)
    c = _cols(t)
    metrics = [dict(zip(c, r)) for r in t.rows]
    chips = [m for m in metrics if m["metric"] == "confidence_hit_rate"]
    assert {m["confidence"] for m in chips} == {"high", "medium", "low"}
    assert any(m["metric"] == "avg_days_off" for m in metrics)


def test_cash_band_matches_the_page():
    net = [{"cash_error": {"p10": -100.0, "p50": 0.0, "p90": 300.0}},
           {"cash_error": {"p10": None, "p50": 0.0, "p90": None}}]
    assert cge.cash_band([1000.0, 2000.0, 3000.0], net) == [{"lo": 700.0, "hi": 1100.0}, None, None]


def test_monthly_marks_actuals_and_ties_out_months_1_to_3():
    from server.scenario_engine import BaselineSeries, project
    periods = [f"2026-{m:02d}" for m in range(1, 13)]
    n = len(periods)
    b = BaselineSeries(periods=periods, hinge_index=5, revenue=[100.0] * n, cogs=[40.0] * n,
                       opex=[30.0] * n, interest_income=[0.0] * n, interest_expense=[0.0] * n,
                       dna=[1.0] * n, tax_rate=0.25, dso=30, dpo=30, dio=20, capex_pct=5.0,
                       opening_cash=500.0, opening_ar=100.0, opening_inventory=50.0, opening_ap=40.0,
                       revenue_source="ai")
    ss = project(b, {})
    fc = {"as_of": "2026-06-30", "reconciliation": [
        {"period": "2026-07", "treasury": {"receipts": 1.0, "operating_payments": 2.0, "capex": 0.0,
                                           "net_change": 3.0, "ending_cash": 4.0},
         "difference": {"ending_cash": 0.5}}]}
    t = cge.monthly(b, ss, fc)
    c = _cols(t)
    rows = [dict(zip(c, r)) for r in t.rows]
    assert [r["is_actual"] for r in rows] == [True] * 6 + [False] * 6
    assert rows[6]["revenue_source"] == "ai" and rows[0]["revenue_source"] is None
    assert rows[6]["treasury_ending_cash"] == 4.0 and rows[6]["tieout_ending_cash_diff"] == 0.5
    assert rows[7]["treasury_ending_cash"] is None
    assert rows[-1]["ending_cash"] == pytest.approx(ss.lines["ending_cash"][-1], abs=0.01)
