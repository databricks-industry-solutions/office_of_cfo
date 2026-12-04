"""AI ROI engine model mix: tiers from price bands, spend by maker and by tier, the mix simulator."""
from __future__ import annotations

import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine import mix as MX  # noqa: E402
from server.tests.test_ai_roi_engine_measures import B, benefit, token  # noqa: E402

# defaults: economy at or under $2 per million tokens, premium at or above $10


def tok(amount, model, provider, source="hosted", tokens=None, rate=None, **kw):
    """A token fact; ``rate`` (USD per million tokens) sets the tokens."""
    if rate is not None:
        tokens = int(amount / rate * 1e6)
    return token(amount, model=model, provider=provider, source=source, tokens=tokens, **kw)


CHEAP = dict(model="llama", provider="meta")
MID = dict(model="sonnet", provider="anthropic")
TOP = dict(model="fable", provider="anthropic")


def _rows():
    return [tok(2000, **CHEAP, rate=0.5), tok(3000, **MID, rate=4.0), tok(5000, **TOP, rate=20.0, source="external"),
            tok(1000, **CHEAP, source="pt", tokens=1_000_000_000)]


def test_a_tier_comes_from_the_price_band_and_a_price_on_a_line_takes_the_cheaper_side():
    assert MX.tier(2.0, B) == "economy" and MX.tier(2.0001, B) == "mid"
    assert MX.tier(9.999, B) == "mid" and MX.tier(10.0, B) == "premium"
    assert MX.tier(None, B) == "unknown"


def test_a_model_s_price_is_its_pay_per_token_one_and_pt_only_models_use_their_pt_price():
    rows = [tok(100, **CHEAP, rate=0.5), tok(900, **CHEAP, source="pt", tokens=10_000_000),
            tok(500, model="gemma", provider="google", source="pt", tokens=1_000_000_000),
            tok(50, **MID)]                                                         # no tokens: no price
    rates = MX.rates(rows)
    assert rates["llama"] == pytest.approx(0.5)                # PT's $90/Mtok on llama doesn't count
    assert rates["gemma"] == pytest.approx(0.5) and rates["sonnet"] is None
    assert MX.tiers(rows, B) == {"llama": "economy", "gemma": "economy", "sonnet": "unknown"}


def test_a_window_s_price_is_metered_only_and_history_counts_every_dollar():
    """In a window a late row's spend can sit apart from its tokens, so the window's price is metered only; over the
    whole history the same late spend belongs with its usage month's tokens."""
    window = [tok(400, **MID, rate=4.0), tok(1000, **MID)]          # a late row: spend, no tokens
    shown = next(t for t in MX.by_tier(window, window, B) if t["models"])
    assert shown["usd_per_mtok"] == pytest.approx(4.0)
    assert MX.rates(window)["sonnet"] == pytest.approx(14.0)        # $1,400 over 100M tokens


def test_the_tier_comes_from_history_not_the_window():
    history = [tok(1000, **MID, rate=4.0, period="2026-01")]
    window = [tok(100, **MID, rate=30.0)]                       # a dear month alone would be premium
    assert MX.by_tier(window, history, B)[1]["spend"] == 100.0   # still mid-range


def test_spend_by_maker_reconciles_and_splits_by_who_bills_it():
    rows = _rows()
    out = MX.by_provider(rows, rows, B)
    assert [p["provider"] for p in out] == ["anthropic", "meta"]
    anthropic, meta = out
    assert anthropic["spend"] == 8000 and meta["spend"] == 3000
    assert sum(p["spend"] for p in out) == 11000
    assert {c["channel"]: c["spend"] for c in anthropic["billed_via"]} == {"direct": 5000, "databricks": 3000}
    assert [m["model"] for m in anthropic["models"]] == ["fable", "sonnet"]
    assert anthropic["models"][0]["tier"] == "premium"
    assert meta["usd_per_mtok"] == pytest.approx(0.5)           # pay-per-token only: PT capacity is not a price
    assert anthropic["share"] == {"value": round(8000 / 11000, 4)}


def test_spend_by_tier_shows_spend_against_tokens_and_pt_in_its_model_s_tier():
    rows = _rows()
    out = {t["tier"]: t for t in MX.by_tier(rows, rows, B)}
    assert list(out) == ["economy", "mid", "premium"]            # no unknown: every row has a model
    assert out["economy"]["spend"] == 3000 and out["economy"]["pt_spend"] == 1000
    assert out["premium"]["spend"] == 5000
    assert sum(t["spend"] for t in out.values()) == 11000
    ppt_tokens = 4e9 + 0.75e9 + 0.25e9
    assert out["premium"]["token_share"]["value"] == pytest.approx(0.25e9 / ppt_tokens, abs=1e-4)
    assert out["premium"]["share"]["value"] == pytest.approx(5000 / 11000, abs=1e-4)
    assert out["economy"]["usd_per_mtok"] == pytest.approx(0.5)


def test_pt_with_no_model_is_an_unknown_tier_and_maker_shown_only_when_there_is_some():
    rows = _rows() + [token(700, model=None, provider=None, source="pt", tokens=None)]
    tiers = MX.by_tier(rows, rows, B)
    assert tiers[-1]["tier"] == "unknown" and tiers[-1]["spend"] == 700
    assert MX.by_provider(rows, rows, B)[-1]["provider"] == "unknown"


def test_simulating_today_s_mix_gives_today_s_spend():
    rows = _rows() + [benefit(30000)]
    out = MX.simulate_mix(rows, rows, None, B)
    assert out["token_spend"]["baseline"] == out["token_spend"]["scenario"] == 11000
    assert out["token_spend"]["delta"] == 0
    assert out["rotu"]["baseline"] == out["rotu"]["scenario"] == {"value": round((30000 - 11000) / 11000, 4)}
    assert out["token_spend"]["tone"] == out["rotu"]["tone"] == "neutral"       # no change, no judgement
    assert out["assumptions"] == list(MX.ASSUMPTIONS)


def test_moving_premium_tokens_down_saves_at_the_tiers_prices_and_holds_pt_and_benefits():
    rows = _rows() + [benefit(30000)]
    base = MX.baseline_mix(rows, rows, B)
    target = {"economy": base["economy"], "mid": base["mid"] + base["premium"], "premium": 0.0}
    out = MX.simulate_mix(rows, rows, target, B)
    # the premium tier's 250M tokens move to mid-range: $5,000 at $20/Mtok becomes $1,000 at $4/Mtok
    assert out["token_spend"]["delta"] == pytest.approx(-4000, abs=1)
    assert out["held_spend"] == 1000                             # PT capacity
    assert out["benefits"] == 30000
    assert out["rotu"]["scenario"]["value"] == pytest.approx((30000 - 7000) / 7000, abs=1e-3)
    assert out["token_spend"]["tone"] == "good" and out["rotu"]["tone"] == "good"   # lower spend, higher return
    net = out["net_ai_return"]                                   # the headline's net AI return, tokens moved
    if net["baseline"]["value"] is None:
        assert net["scenario"] == net["baseline"]                # n/a stays n/a, with its reason
    else:
        assert net["scenario"]["value"] == pytest.approx(net["baseline"]["value"] + 4000, abs=1)
    # the other way: premium takes the mid-range's tokens, spend rises and the return falls
    up = MX.simulate_mix(rows, rows, {"economy": base["economy"], "mid": 0.0, "premium": base["mid"] + base["premium"]}, B)
    assert up["token_spend"]["tone"] == "bad" and up["rotu"]["tone"] == "bad"


def test_a_bad_target_is_refused():
    rows = _rows()
    for bad, why in (({"economy": 0.5, "luxury": 0.5}, "not a tier"), ({"economy": 0.7, "mid": 0.7}, "add up"),
                     ({"economy": 1.5, "mid": -0.5}, "0 to 1"), ({"economy": float("nan"), "mid": 1.0}, "0 to 1")):
        with pytest.raises(MX.MixError, match=why):
            MX.simulate_mix(rows, rows, bad, B)


def test_a_tier_without_a_price_cannot_take_tokens():
    rows = [tok(2000, **CHEAP, rate=0.5), tok(3000, **MID, rate=4.0)]           # no premium model at all
    with pytest.raises(MX.MixError, match="no price for premium"):
        MX.simulate_mix(rows, rows, {"economy": 0.5, "premium": 0.5}, B)
    assert MX.simulate_mix(rows, rows, {"economy": 1.0, "premium": 0.0}, B)["tiers"][2]["usd_per_mtok"] is None


def test_too_little_metered_spend_cannot_be_simulated():
    small = [tok(999, **CHEAP, rate=0.5)]
    assert MX.unavailable(small, small, B) == "below_materiality"
    pt_only = [tok(5000, **CHEAP, source="pt", tokens=10)]
    assert MX.unavailable(pt_only, pt_only, B) == "no_data"                     # nothing pay-per-token to move
    assert MX.unavailable(_rows(), _rows(), B) is None


def test_tokens_with_no_model_are_held_not_moved():
    """Review finding: they have no tier to move from, so they stay with what is held, and today's mix is today."""
    rows = [tok(2000, **CHEAP, rate=0.5), tok(3000, **MID, rate=4.0),
            tok(1000, model=None, provider=None, tokens=1_000_000_000)]          # hosted, no model, $1/Mtok
    out = MX.simulate_mix(rows, rows, None, B)
    assert out["token_spend"]["baseline"] == out["token_spend"]["scenario"] == 6000
    assert out["held_spend"] == 1000 and out["token_spend"]["tone"] == "neutral"
    assert sum(t["baseline"]["tokens"] for t in out["tiers"]) == 4_000_000_000 + 750_000_000
    nothing = [tok(5000, model=None, provider=None, tokens=10**9)]               # no model anywhere: can't move
    assert MX.unavailable(nothing, nothing, B) == "no_data"


def test_a_model_s_price_over_its_history_nets_its_corrections():
    """Review finding: an erroneous charge on the on-time row and its retraction (no tokens) cancel over history,
    so a billing error later corrected doesn't push a model up a tier."""
    rows = [tok(4000 + 6500, **MID, tokens=1_000_000_000),                     # $4/Mtok plus an erroneous $6,500
            tok(-6500, **MID, period="2026-06", prior_period_correction=True)]   # its retraction: spend, no tokens
    assert MX.rates(rows)["sonnet"] == pytest.approx(4.0)
    assert MX.tiers(rows, B)["sonnet"] == "mid"                                 # not premium at $10.50


def test_the_scenario_return_keeps_the_headline_s_rules():
    """Review finding: low base against the programme, and "not yet reviewed" while only pending claims exist."""
    rows = _rows() + [benefit(30000)]
    out = MX.simulate_mix(rows, rows, None, B, programme_spend=lambda: 10_000_000)
    assert out["rotu"]["baseline"]["low_base"] is True and out["rotu"]["scenario"]["low_base"] is True
    pending = _rows() + [benefit(30000, status="pending")]
    out = MX.simulate_mix(pending, pending, None, B)
    assert out["rotu"]["baseline"] == {"value": None, "na": "pending_validation"}
    assert out["rotu"]["scenario"]["na"] == "pending_validation"


def test_the_return_keeps_its_na_rules_in_the_scenario():
    rows = [tok(1200, **TOP, rate=20.0), benefit(500)]
    out = MX.simulate_mix(rows, rows, None, B)
    assert out["rotu"]["baseline"]["value"] is not None
    cheap = [tok(1200, **TOP, rate=20.0), tok(10, **CHEAP, rate=0.5), benefit(500)]
    out = MX.simulate_mix(cheap, cheap, {"economy": 1.0, "premium": 0.0}, B)
    assert out["rotu"]["scenario"] == {"value": None, "na": "below_materiality"}   # $1,200 of premium -> ~$30


def test_the_suggested_move_is_the_one_step_that_saves_most_and_matches_the_simulator():
    rows = _rows() + [benefit(30000)]
    move = MX.cheaper_move(rows, rows, B)
    sim = MX.simulate_mix(rows, rows, move["mix"], B)
    assert move["saving"] == pytest.approx(-sim["token_spend"]["delta"], abs=1)       # the simulator agrees
    assert move["mix"][move["from"]] == 0 and abs(sum(move["mix"].values()) - 1) < 0.001
    others = [(s, d) for s, d in (("premium", "mid"), ("mid", "economy")) if (s, d) != (move["from"], move["to"])]
    for s, d in others:                                            # no other one-step move saves more
        base = MX.baseline_mix(rows, rows, B)
        if base[s] > 0:
            alt = {**base, d: base[d] + base[s], s: 0.0}
            assert -MX.simulate_mix(rows, rows, alt, B)["token_spend"]["delta"] <= move["saving"] + 1
    import dataclasses
    high = dataclasses.replace(B, params=dataclasses.replace(B.params, materiality_usd=1e9))
    assert MX.cheaper_move(rows, rows, high) is None              # under the materiality line: no suggestion
