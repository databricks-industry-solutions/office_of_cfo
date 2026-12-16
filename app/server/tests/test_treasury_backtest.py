"""Tests for the 13-Week Cash accuracy backtest (treasury_backtest). Pure: hand-built
invoice histories, no warehouse."""
from __future__ import annotations

import pathlib
import sys
from datetime import date, timedelta

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server import treasury_backtest as tb
from server import treasury_engine as te

START = date(2025, 1, 6)        # Monday
CUTOFF = date(2025, 12, 31)


def _inv(ledger, i, cp, amount, inv_date, terms=30, lag=0):
    due = inv_date + timedelta(days=terms)
    return te.Invoice(ledger, f"{ledger}-{cp}-{i}", cp, amount, terms, inv_date, due,
                      due + timedelta(days=lag))


def _stream(ledger, cp, lag, every=3, amount=1000.0, terms=30, until=CUTOFF):
    """An invoice every `every` days for `cp`, always paid `lag` days vs due."""
    out, d, i = [], START, 0
    while d <= until:
        out.append(_inv(ledger, i, cp, amount, d, terms, lag))
        d += timedelta(days=every)
        i += 1
    return out


def test_origins_keep_full_horizon_inside_cutoff_and_skip_warmup():
    o = tb.origins(START, CUTOFF)
    assert o == sorted(o) and all(b - a == timedelta(days=7) for a, b in zip(o, o[1:]))
    assert o[-1] == CUTOFF - timedelta(days=7 * te.WEEKS)        # latest possible
    assert o[0] >= START + timedelta(days=7 * tb.WARMUP_WEEKS)


def test_week_of_matches_engine_week_windows():
    as_of = date(2025, 6, 30)
    for k, (s, e) in enumerate(te.week_windows(as_of)):
        assert tb._week_of(s, as_of) == k and tb._week_of(e, as_of) == k
    assert tb._week_of(as_of, as_of) is None
    assert tb._week_of(as_of + timedelta(days=7 * te.WEEKS + 1), as_of) is None


def test_replay_never_learns_from_settlements_after_its_as_of():
    """A customer whose habit flips from on-time to 20 days late *after* the as-of:
    the replay must still forecast on-time (it can't know yet)."""
    as_of = date(2025, 6, 30)
    early = [i for i in _stream("ar", "Flip", 0) if i.paid_date <= as_of]
    late = [_inv("ar", f"L{k}", "Flip", 1000.0, as_of - timedelta(days=25 - k), 30, 20)
            for k in range(5)]
    run = tb.replay(early + late, as_of, CUTOFF)
    assert run["grid"]["receipts_open"]["ai"] != run["grid"]["receipts_open"]["actual"]
    profiles, _ = te.build_profiles(early + late, as_of)
    assert abs(profiles[("ar", "Flip")].mean) < 1.0


def test_ai_beats_due_date_for_a_consistently_late_payer():
    invs = _stream("ar", "Late Co", 14) + _stream("ap", "Prompt Ltd", 0)
    out = tb.backtest(invs, CUTOFF)
    ar = next(r for r in out["rows"] if r["id"] == "receipts_open")
    assert out["replays"]["count"] > 20
    assert ar["wape"] < ar["due_date_wape"]
    assert "bias" not in ar                                   # nets to ~0 over the horizon
    assert out["days_error"]["mae"] < out["days_error"]["due_date_mae"]
    shares = [w["share_of_flow"] for w in ar["by_week"] if w["share_of_flow"] is not None]
    assert sum(shares) == pytest.approx(1.0, abs=1e-3)


def test_perfectly_regular_payer_scores_near_zero_error_and_tight_bands():
    out = tb.backtest(_stream("ar", "Clockwork", 0, every=7), CUTOFF)
    ar = next(r for r in out["rows"] if r["id"] == "receipts_open")
    assert ar["wape"] == pytest.approx(0.0, abs=0.05)
    last = out["net"][-1]["cash_error"]
    assert last["p10"] == pytest.approx(0.0, abs=1.0) and last["p90"] == pytest.approx(0.0, abs=1.0)


def test_net_bands_are_ordered_and_signed_receipts_minus_payments():
    invs = _stream("ar", "A", 5) + _stream("ap", "B", -3)
    out = tb.backtest(invs, CUTOFF)
    for w in out["net"]:
        c = w["cash_error"]
        assert c["p10"] <= c["p50"] <= c["p90"]
    assert [w["week"] for w in out["net"]] == list(range(1, te.WEEKS + 1))


def test_chip_calibration_reports_hit_rate_against_promise():
    out = tb.backtest(_stream("ar", "Clockwork", 0, every=7), CUTOFF)
    chips = {c["confidence"]: c for c in out["confidence"]}
    assert set(chips) == {"high", "medium", "low"}
    hi = chips["high"]
    assert hi["invoices"] > 0 and hi["hit_rate"] >= 0.9
    assert hi["verdict"] in ("calibrated", "under_confident")
    assert hi["promised"] == {"min": te._HIGH, "max": 1.0}


def _open_one(as_of, due, paid):
    """Clockwork on-time history + one open invoice due `due`, settled `paid`."""
    hist = [i for i in _stream("ar", "Clockwork", 0, every=7) if i.paid_date <= as_of]
    inv = te.Invoice("ar", "ar-open", "Clockwork", 5000.0, 30, due - timedelta(days=30), due, paid)
    return hist + [inv]


def test_chip_hit_is_the_chips_own_three_day_window_not_the_week():
    """Expected on the last day of W1, paid the next day (W2): inside ±3.5 days, so a hit."""
    as_of = date(2025, 6, 30)
    due = as_of + timedelta(days=7)                         # Mon 7 Jul = last day of W1
    one_late = tb.replay(_open_one(as_of, due, due + timedelta(days=1)), as_of, CUTOFF)["landed"]
    assert one_late[-1]["hit"] and one_late[-1]["days_error"] == 1
    far = tb.replay(_open_one(as_of, due, due + timedelta(days=4)), as_of, CUTOFF)["landed"]
    assert not far[-1]["hit"]


def test_payment_after_cutoff_is_unknown_but_still_counts_as_a_late_miss():
    """Demo data (paid after the cutoff) and a real ledger (not paid yet) score the same:
    a miss, with days-off at least expected → cutoff."""
    as_of, cutoff = date(2025, 6, 30), date(2025, 7, 31)
    due = date(2025, 7, 15)
    demo = tb.replay(_open_one(as_of, due, cutoff + timedelta(days=40)), as_of, cutoff)["landed"][-1]
    real = tb.replay(_open_one(as_of, due, None), as_of, cutoff)["landed"][-1]
    assert demo == real
    assert not demo["hit"] and demo["days_error"] == (cutoff - due).days


def test_verdict_bands():
    band = tb.PROMISE["medium"]
    assert tb._verdict(0.2, band) == "over_confident"
    assert tb._verdict(0.5, band) == "calibrated"
    assert tb._verdict(0.8, band) == "under_confident"
    assert tb._verdict(None, band) is None


def test_percentile_interpolates():
    assert tb.percentile([], 0.5) is None
    assert tb.percentile([5.0], 0.9) == 5.0
    assert tb.percentile([0.0, 10.0], 0.5) == 5.0
    assert tb.percentile([1.0, 2.0, 3.0, 4.0, 5.0], 0.1) == pytest.approx(1.4)


def test_empty_history_returns_zero_replays():
    out = tb.backtest([], CUTOFF)
    assert out["replays"]["count"] == 0 and out["confidence"][0]["hit_rate"] is None


def test_route_scores_history_and_shifts_display_dates(monkeypatch):
    from server.routes import treasury as route

    invs = _stream("ar", "A", 4) + _stream("ap", "B", 0)
    monkeypatch.setattr(route, "history", lambda as_of: (CUTOFF, invs))
    monkeypatch.setattr(route, "month_offset", lambda: 4)
    out = route.thirteen_week_backtest(as_of=None)
    rep = out["replays"]
    assert rep["count"] > 0
    first, disp = date.fromisoformat(rep["first_as_of"]), date.fromisoformat(rep["display_first_as_of"])
    assert (disp - first).days == (date.fromisoformat(out["display_cutoff"]) - CUTOFF).days > 0
