"""Tones: good / warn / bad / neutral for a judged figure, so colour only appears where there is a judgement.

The thresholds are the parameters': attainment reuses the status lines (``at_risk_max_plan_ratio`` /
``on_track_min_plan_ratio``), overspend the build-phase overruns, coverage the n/a threshold and ``coverage_warn``.
The epsilons keep a figure exactly on a line on the kinder side of it (exactly 5% over is still within 5%).
"""
from __future__ import annotations

from .basis import Basis

GOOD, WARN, BAD, NEUTRAL = "good", "warn", "bad", "neutral"
EPS = 1e-9
ROUNDING_USD = 0.5          # money shows to the dollar: within 50 cents of a line reads as on it (rounding, not a threshold)


def overspend(actual: float | None, plan: float | None, b: Basis) -> str:
    """Spend against budget or plan: within the Watch overrun (or under) neutral, then amber, then red."""
    if actual is None or not plan:
        return NEUTRAL
    over = actual / plan - 1 - EPS
    p = b.params
    return BAD if over > p.build_at_risk_overrun else WARN if over > p.build_watch_overrun else NEUTRAL


def target(value: float | None, tgt: float | None) -> str:
    """A return against its target: at or above good; under it but positive amber; negative red."""
    if value is None or tgt is None:
        return NEUTRAL
    if value >= tgt - EPS:
        return GOOD
    return BAD if value < 0 else WARN


def attainment(ratio: float | None, b: Basis) -> str:
    """Benefits against plan: under the At risk line red, under the On track line amber, else green."""
    if ratio is None:
        return NEUTRAL
    p = b.params
    return BAD if ratio < p.at_risk_max_plan_ratio else WARN if ratio < p.on_track_min_plan_ratio else GOOD


def coverage(value: float | None, b: Basis) -> str:
    """A coverage share: under the n/a threshold red, under ``coverage_warn`` amber."""
    if value is None:
        return NEUTRAL
    p = b.params
    return BAD if value < p.coverage_threshold else WARN if value < p.coverage_warn else NEUTRAL


def change(cur: float | None, base: float | None, kind: str, b: Basis, good_when_up: bool = True) -> str:
    """A change, coloured by whether it is good news, and only when it is material: ``change_materiality`` in
    percentage points on a ratio, as a share of the base on money."""
    if cur is None or base is None:
        return NEUTRAL
    d = cur - base
    m = b.params.change_materiality
    limit = m if kind == "ratio" else m * abs(base)
    if abs(d) <= limit or abs(d) < EPS:
        return NEUTRAL
    return GOOD if (d > 0) == good_when_up else BAD


def reached(attainment_: float | None) -> str:
    """A share of target (1 = on target): reached good, else bad; none neutral (the portfolio's bars)."""
    if attainment_ is None:
        return NEUTRAL
    return GOOD if attainment_ >= 1 - EPS else BAD


def of_plan(ratio: float | None, b: Basis) -> dict:
    """An attainment as the API shows it: the share, and its tone."""
    return {"value": ratio, "tone": attainment(ratio, b)}
