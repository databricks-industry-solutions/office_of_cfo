"""The model mix: token spend by model maker and by model tier, and what a different mix would cost.

Rows are fact rows; ``act`` is the window's actual months, ``history`` the programme's actual token rows up to the
month in close. A model's tier comes from its blended price over ``history``, so it holds whatever window or scope
is shown. Pay-per-token (hosted, external) is priced per token; PT is capacity, so its price per token says how
busy the endpoint was, not what the model costs: PT spend takes its model's tier, and the simulator holds it fixed.
"""
from __future__ import annotations

import math
from collections import defaultdict

from . import measures as M
from . import tones as T
from .basis import Basis
from .facts import is_token

PPT = ("hosted", "external")
TIERS = ("economy", "mid", "premium")
UNKNOWN = "unknown"                 # a PT row with no model: capacity no traffic used that month
EPS = T.EPS                         # a price exactly on a line takes the cheaper tier
ASSUMPTIONS = ("mix_assumption_prices", "mix_assumption_quality", "mix_assumption_pt", "mix_assumption_volume")


class MixError(ValueError):
    """A target mix that is not shares of the tiers that have a price."""


def channel(r: dict) -> str:
    """Who bills it: Databricks (hosted pay-per-token and PT), or the maker directly (external)."""
    return "direct" if r["source"] == "external" else "databricks"


def _metered(r: dict) -> bool:
    """Pay-per-token spend that carries its tokens (a correction or a late row carries none)."""
    return is_token(r) and r["source"] in PPT and bool(r.get("tokens"))


def _per_mtok(amount: float, tokens: float) -> float | None:
    return amount / tokens * 1e6 if tokens else None


def rates(history: list[dict]) -> dict[str, float | None]:
    """Each model's blended USD per million tokens over ``history``: all its pay-per-token spend over its tokens (a
    late row or a correction carries spend but no tokens: over the whole history it belongs with the tokens of its
    usage month, and a retraction cancels the charge it corrects), or its PT price for a model only ever on PT;
    None for a model with no tokens."""
    ppt: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    pt: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for r in history:
        if not is_token(r) or r.get("model") is None:
            continue
        acc = ppt if r["source"] in PPT else pt
        acc[r["model"]][0] += r["amount"] or 0.0
        acc[r["model"]][1] += r.get("tokens") or 0
    models = {r["model"] for r in history if is_token(r) and r.get("model") is not None}

    def price(acc: dict, m: str) -> float | None:
        return _per_mtok(*acc[m]) if m in acc and acc[m][1] > 0 else None
    return {m: price(ppt, m) if price(ppt, m) is not None else price(pt, m) for m in models}


def tier(rate: float | None, b: Basis) -> str:
    """Economy at or under ``mix_economy_max``, premium at or above ``mix_premium_min``, mid-range between."""
    if rate is None:
        return UNKNOWN
    p = b.params
    if rate <= p.mix_economy_max + EPS:
        return "economy"
    return "premium" if rate >= p.mix_premium_min - EPS else "mid"


def bands(b: Basis) -> dict[str, float]:
    """The price lines between the tiers, USD per million tokens, as set at deploy time."""
    return {"economy_max": b.params.mix_economy_max, "premium_min": b.params.mix_premium_min}


def tiers(history: list[dict], b: Basis) -> dict[str, str]:
    return {m: tier(rate, b) for m, rate in rates(history).items()}


def _tier_of(r: dict, model_tiers: dict[str, str]) -> str:
    model = r.get("model")
    return UNKNOWN if model is None else model_tiers.get(model, UNKNOWN)


def _models(rows: list[dict], rate: dict, model_tiers: dict) -> list[dict]:
    spend: dict[str, float] = defaultdict(float)
    for r in rows:
        if r.get("model") is not None:
            spend[r["model"]] += r["amount"] or 0.0
    return [{"model": m, "provider": next(r["provider"] for r in rows if r.get("model") == m),
             "tier": model_tiers.get(m, UNKNOWN), "spend": M.money(v), "usd_per_mtok": M.money(rate.get(m))}
            for m, v in sorted(spend.items(), key=lambda x: -x[1])]


def by_provider(act: list[dict], history: list[dict], b: Basis) -> list[dict]:
    """Token spend per model maker, largest first (unknown last), split by who bills it, with its models."""
    rows = [r for r in act if is_token(r)]
    total = M.token_spend(rows)
    rate, model_tiers = rates(history), tiers(history, b)
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[r.get("provider") or UNKNOWN].append(r)
    out = []
    for provider, g in groups.items():
        spend = M.token_spend(g)
        metered = [r for r in g if _metered(r)]
        by_channel: dict[str, float] = defaultdict(float)
        for r in g:
            by_channel[channel(r)] += r["amount"] or 0.0
        out.append({"provider": provider, "spend": M.money(spend), "share": M.share(spend, total),
                    "tokens": int(sum(r.get("tokens") or 0 for r in g)),
                    "usd_per_mtok": M.money(_per_mtok(M.token_spend(metered), sum(r["tokens"] for r in metered))),
                    "billed_via": [{"channel": c, "spend": M.money(v), "share": M.share(v, spend)}
                                   for c, v in sorted(by_channel.items(), key=lambda x: -x[1])],
                    "models": _models(g, rate, model_tiers)})
    return sorted(out, key=lambda x: (x["provider"] == UNKNOWN, -(x["spend"] or 0)))


def by_tier(act: list[dict], history: list[dict], b: Basis) -> list[dict]:
    """Token spend and pay-per-token tokens per tier, in tier order (unknown only when there is some): the share of
    spend against the share of tokens is the point of the view."""
    rows = [r for r in act if is_token(r)]
    total, ppt_tokens = M.token_spend(rows), sum(r.get("tokens") or 0 for r in rows if r["source"] in PPT)
    rate, model_tiers = rates(history), tiers(history, b)
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[_tier_of(r, model_tiers)].append(r)
    out = []
    for t in TIERS + ((UNKNOWN,) if groups.get(UNKNOWN) else ()):
        g = groups.get(t, [])
        spend, metered = M.token_spend(g), [r for r in g if _metered(r)]
        tokens = sum(r.get("tokens") or 0 for r in g if r["source"] in PPT)
        out.append({"tier": t, "spend": M.money(spend), "share": M.share(spend, total),
                    "tokens": int(tokens), "token_share": M.share(tokens, ppt_tokens),
                    "usd_per_mtok": M.money(_per_mtok(M.token_spend(metered), sum(r["tokens"] for r in metered))),
                    "pt_spend": M.money(M.pt_spend(g)), "models": _models(g, rate, model_tiers)})
    return out


# --- the simulator ----------------------------------------------------------------------------------------
# It moves the movable tokens only: metered pay-per-token tokens of a model with a tier. Tokens with no model have
# no tier to move from, so they are held with PT and the spend that carries no tokens.
def _movable(r: dict, model_tiers: dict[str, str]) -> bool:
    return _metered(r) and _tier_of(r, model_tiers) in TIERS


def _tier_rates(act: list[dict], history: list[dict], model_tiers: dict) -> dict[str, float | None]:
    """Each tier's price per million tokens: the window's metered pay-per-token spend, else its history's (metered
    in the window: there a late row's spend can sit apart from its tokens)."""
    def blended(rows):
        metered = [r for r in rows if _metered(r)]
        return _per_mtok(M.token_spend(metered), sum(r["tokens"] for r in metered))
    out = {}
    for t in TIERS:
        out[t] = blended([r for r in act if _tier_of(r, model_tiers) == t])
        if out[t] is None:
            out[t] = blended([r for r in history if _tier_of(r, model_tiers) == t])
    return out


def _baseline_mix(act: list[dict], model_tiers: dict[str, str]) -> dict[str, float]:
    tokens = {t: float(sum(r["tokens"] for r in act if _movable(r, model_tiers) and _tier_of(r, model_tiers) == t))
              for t in TIERS}
    total = sum(tokens.values())
    return {t: v / total if total else 0.0 for t, v in tokens.items()}


def baseline_mix(act: list[dict], history: list[dict], b: Basis) -> dict[str, float]:
    """Today's shares of the movable tokens by tier (the simulator's starting point)."""
    return {t: round(v, 4) for t, v in _baseline_mix(act, tiers(history, b)).items()}


def cheaper_move(act: list[dict], history: list[dict], b: Basis) -> dict | None:
    """The one-step move that saves most: a tier's tokens all moved to the next cheaper priced tier (premium to
    mid-range, mid-range to economy), each at its price, everything else held as the simulator holds it. None when
    no tier with tokens has a cheaper priced tier below it, or the saving is under the materiality line."""
    model_tiers = tiers(history, b)
    rate, base = _tier_rates(act, history, model_tiers), _baseline_mix(act, model_tiers)
    tokens = float(sum(r["tokens"] for r in act if _movable(r, model_tiers)))
    best = None
    for src, dst in (("premium", "mid"), ("mid", "economy")):
        if base[src] <= 0 or rate[src] is None or rate[dst] is None or rate[dst] >= rate[src]:
            continue
        saving = tokens * base[src] * (rate[src] - rate[dst]) / 1e6
        if best is None or saving > best[0]:
            best = (saving, src, dst)
    if best is None or best[0] < b.params.materiality_usd:
        return None
    saving, src, dst = best
    mix = {t: round(base[t], 4) for t in TIERS}
    mix[dst], mix[src] = round(mix[dst] + mix[src], 4), 0.0
    return {"from": src, "to": dst, "saving": M.money(saving), "saving_share": M.share(saving, M.token_spend(act)),
            "mix": mix}


def unavailable(act: list[dict], history: list[dict], b: Basis) -> str | None:
    """Why the window can't be simulated: no movable spend, or too little to move (None: it can be)."""
    model_tiers = tiers(history, b)
    spend = M.token_spend([r for r in act if _movable(r, model_tiers)])
    if spend <= 0:
        return "no_data"
    return "below_materiality" if spend < b.params.materiality_usd else None


def _return(benefits: float, spend: float, act: list[dict], b: Basis, programme_spend) -> dict:
    """Return on token spend with the headline's rules: materiality, low base, and "not yet reviewed" while nothing
    is approved but claims are pending."""
    out = M.low_base(M.rotu_of(benefits, spend, b, any(is_token(r) for r in act)), spend, programme_spend, b)
    if M.realised(act) == 0 and M.realised_pending(act) > 0:
        out = {**out, **M.na("pending_validation")}
    return out


def _check(target: dict[str, float], rate: dict[str, float | None]) -> None:
    bad = sorted(set(target) - set(TIERS))
    if bad:
        raise MixError(f"not a tier: {', '.join(bad)}")
    if any(not math.isfinite(v) or v < 0 for v in target.values()):
        raise MixError("shares must be numbers from 0 to 1")
    if abs(sum(target.values()) - 1) > 0.001:
        raise MixError("shares must add up to 1")
    unpriced = [t for t, v in target.items() if v > 0 and rate.get(t) is None]
    if unpriced:
        raise MixError(f"no price for {', '.join(unpriced)}: no model in that tier has tokens")


def simulate_mix(act: list[dict], history: list[dict], target: dict[str, float] | None, b: Basis,
                 programme_spend=lambda: 0.0) -> dict:
    """Token spend and the return on it if the window's movable tokens were split ``target`` (shares by tier; None:
    today's mix), each tier at its price. Held: the token volume, PT capacity, tokens with no model, spend that
    carries no tokens, and the approved benefits (the work is assumed to be as good on the other tier).
    ``programme_spend``: a callable, the programme's token spend over the same months (the base for low base)."""
    model_tiers = tiers(history, b)
    rate = _tier_rates(act, history, model_tiers)
    base_mix = _baseline_mix(act, model_tiers)
    target = dict(base_mix) if target is None else {t: float(v) for t, v in target.items()}
    _check(target, rate)
    movable = [r for r in act if _movable(r, model_tiers)]
    tokens = float(sum(r["tokens"] for r in movable))
    base_spend = {t: M.token_spend([r for r in movable if _tier_of(r, model_tiers) == t]) for t in TIERS}
    scen_spend = {t: tokens * target.get(t, 0.0) * (rate[t] or 0.0) / 1e6 for t in TIERS}
    held = M.token_spend(act) - sum(base_spend.values())       # PT, no model, spend without tokens
    before, after = held + sum(base_spend.values()), held + sum(scen_spend.values())
    benefits = M.realised(act)
    rotu_before = _return(benefits, before, act, b, programme_spend)
    rotu_after = _return(benefits, after, act, b, programme_spend)
    net = M.net_ai_return(act, b)
    return {
        "tiers": [{"tier": t, "usd_per_mtok": M.money(rate[t]),
                   "baseline": {"token_share": round(base_mix[t], 4), "tokens": int(round(tokens * base_mix[t])),
                                "spend": M.money(base_spend[t])},
                   "scenario": {"token_share": round(target.get(t, 0.0), 4),
                                "tokens": int(round(tokens * target.get(t, 0.0))), "spend": M.money(scen_spend[t])}}
                  for t in TIERS],
        "held_spend": M.money(held),
        # tones: a change is good news when spend goes down and the return up, and only when it is material
        "token_spend": {"baseline": M.money(before), "scenario": M.money(after),
                        "delta": M.money(after - before), "delta_share": M.share(after - before, before),
                        "tone": T.change(after, before, "money", b, good_when_up=False)},
        "benefits": M.money(benefits),
        "rotu": {"baseline": rotu_before, "scenario": rotu_after,
                 "tone": T.change(rotu_after["value"], rotu_before["value"], "ratio", b)},
        "net_token_return": {"baseline": M.money(benefits - before), "scenario": M.money(benefits - after)},
        # the headline's net AI return, with the token spend moved: the other project cost is held too
        "net_ai_return": {"baseline": net, "scenario": net if net["value"] is None
                          else {"value": M.money(net["value"] - (after - before))}},
        "assumptions": list(ASSUMPTIONS),
    }
