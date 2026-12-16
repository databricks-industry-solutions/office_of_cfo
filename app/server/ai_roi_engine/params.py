"""Every threshold and constant the engine uses, with its default, unit and meaning.

Set at deploy time: ``config/ai_roi.yaml`` -> ``{SRV}.ai_roi_settings`` (the seed validates and writes it) ->
``from_kv``. Each field's metadata names its settings key, so ``from_kv`` / ``to_kv``, the config check and the
explanations need no second list. A key missing from the table takes its default, so a table written before the
key existed still loads. Out-of-range values fail at construction (``ParamsError``), so a bad config stops the
deploy before anything is written.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields

GROUPS = ("status", "forecast", "claims", "attention", "mix")   # the config's sections; other keys are top level


class ParamsError(ValueError):
    """A parameter that is not a number, or out of its range."""


def _p(default, key: str, unit: str, meaning: str):
    return field(default=default, metadata={"key": key, "unit": unit, "meaning": meaning})


@dataclass(frozen=True)
class Params:
    # --- n/a and caveats on the headline figures
    materiality_usd: float = _p(
        1000.0, "materiality_usd", "USD", "Return on token spend is n/a below this token spend")
    coverage_threshold: float = _p(
        0.5, "project_cost_coverage_threshold", "share",
        "Net AI return and breakeven are n/a below this share of token spend with project cost recorded")
    untagged_share: float = _p(
        0.5, "untagged_share", "share",
        "Net AI return says tagging is the fix when more than this share of token spend has no project code")
    low_base_share: float = _p(
        0.01, "low_base_share", "share", "A return is marked low base under this share of the programme's token spend")
    coverage_warn: float = _p(
        0.8, "coverage_warn", "share", "A coverage share under this is amber (under the n/a threshold, red)")
    change_materiality: float = _p(
        0.05, "change_materiality", "share",
        "Changes within this stay neutral: percentage points on a ratio, a share of the base on money")
    # --- project status, by phase
    on_track_min_plan_ratio: float = _p(
        0.8, "status.on_track_min_plan_ratio", "share", "Ramp-up and run: year-to-date benefits vs plan for On track")
    at_risk_max_plan_ratio: float = _p(
        0.5, "status.at_risk_max_plan_ratio", "share", "Ramp-up and run: year-to-date benefits vs plan under this is At risk")
    at_risk_net_return_months: int = _p(
        3, "status.at_risk_net_return_months", "months",
        "Run: a negative net AI return over this many closed months is At risk")
    min_months_live: int = _p(3, "status.min_months_live", "months", "Live for less than this: too early to judge")
    ramp_up_months: int = _p(
        9, "status.ramp_up_months", "months", "Go-live to full benefits, where the register has no ramp-up months")
    build_watch_overrun: float = _p(
        0.05, "status.build_watch_overrun", "share", "Build: project spend to date over plan by more than this is Watch")
    build_at_risk_overrun: float = _p(
        0.15, "status.build_at_risk_overrun", "share",
        "Build: project spend to date over plan by more than this is At risk")
    min_evidence_share: float = _p(
        0.25, "status.min_evidence_share", "share",
        "On track needs at least this share of year-to-date benefits metered or attested")
    # --- forecast
    trend_base_months: int = _p(
        3, "forecast.base_months", "months", "Token spend trend: fitted on this many closed months before the close")
    trend_months: int = _p(
        3, "forecast.trend_months", "months", "Token spend follows its trend for this many months, then holds")
    rate_months: int = _p(
        12, "forecast.rate_months", "months", "Benefits: realisation against plan over this many closed months")
    rate_cap: float = _p(1.5, "forecast.rate_cap", "share", "Benefits: the realisation rate is capped at this")
    forward_months: int = _p(
        12, "forecast.forward_months", "months", "The portfolio's forward view covers this many months after the close")
    # --- claims
    plan_tolerance: float = _p(
        1.5, "claims.plan_tolerance", "share", "A claim above this multiple of its business case is questioned")
    gl_tolerance_usd: float = _p(
        1.0, "claims.gl_tolerance_usd", "USD", "A claim within this much of the measured change in the GL fits it")
    # --- needs attention
    max_pending_share: float = _p(
        0.25, "attention.max_pending_share", "share",
        "Needs attention when claims pending review exceed this share of approved benefits")
    max_modelled_share: float = _p(
        0.5, "attention.max_modelled_share", "share",
        "Needs attention when model estimates exceed this share of approved benefits")
    attention_min_usd: float = _p(
        2500.0, "attention.min_amount_usd", "USD",
        "A Watch line for one project, bucket or benefit type needs at least this much at stake (At risk lines "
        "always show)")
    # --- model mix: a model's tier from its blended price
    mix_economy_max: float = _p(
        2.0, "mix.economy_max_usd_per_mtok", "USD per Mtok",
        "A model whose blended price per million tokens is at or under this is Economy")
    mix_premium_min: float = _p(
        10.0, "mix.premium_min_usd_per_mtok", "USD per Mtok",
        "A model whose blended price per million tokens is at or above this is Premium; in between is Mid-range")

    def __post_init__(self) -> None:
        problems = [f"{_key(n)}: {why}" for n, why in _problems(self)]
        if problems:
            raise ParamsError("; ".join(problems))

    def to_kv(self) -> dict[str, str]:
        return {f.metadata["key"]: str(getattr(self, f.name)) for f in fields(self)}


SHARES = ("coverage_threshold", "untagged_share", "low_base_share", "coverage_warn", "change_materiality",
          "min_evidence_share", "max_pending_share", "max_modelled_share")


def _key(name: str) -> str:
    return next(f.metadata["key"] for f in fields(Params) if f.name == name)


def _problems(p: Params) -> list[tuple[str, str]]:
    out = []
    for f in fields(p):
        v = getattr(p, f.name)
        if f.type in ("int", int) and v < 1:
            out.append((f.name, "must be at least 1 month"))
        elif f.name in SHARES and not 0 <= v <= 1:
            out.append((f.name, "must be a share between 0 and 1"))
        elif f.type in ("float", float) and v < 0:
            out.append((f.name, "must not be negative"))
    if p.rate_cap <= 0:
        out.append(("rate_cap", "must be above 0"))
    if p.plan_tolerance <= 0:
        out.append(("plan_tolerance", "must be above 0"))
    if p.at_risk_max_plan_ratio > p.on_track_min_plan_ratio:
        out.append(("at_risk_max_plan_ratio", "must not be above status.on_track_min_plan_ratio"))
    if p.build_watch_overrun > p.build_at_risk_overrun:
        out.append(("build_watch_overrun", "must not be above status.build_at_risk_overrun"))
    if p.coverage_threshold > p.coverage_warn:
        out.append(("coverage_threshold", "must not be above coverage_warn"))
    if p.mix_economy_max >= p.mix_premium_min:
        out.append(("mix_economy_max", "must be below mix.premium_min_usd_per_mtok"))
    return out


def keys() -> list[str]:
    return [f.metadata["key"] for f in fields(Params)]


def from_kv(kv: dict[str, str]) -> Params:
    """Params from settings keys and values (strings, as the table holds them); missing keys take the default."""
    out = {}
    for f in fields(Params):
        key = f.metadata["key"]
        if key not in kv:
            continue
        try:
            value = float(kv[key])
        except (TypeError, ValueError) as e:
            raise ParamsError(f"{key} must be a number, not {kv[key]!r}") from e
        if f.type in ("int", int):
            if not value.is_integer():
                raise ParamsError(f"{key} must be a whole number of months, not {kv[key]!r}")
            value = int(value)
        out[f.name] = value
    return Params(**out)


def flatten(config: dict) -> dict[str, str]:
    """The config's parameter keys as settings keys (``status: {min_months_live: 3}`` -> ``status.min_months_live``).

    Only the keys ``Params`` knows are taken from the top level (the config holds other settings too); inside a
    parameter section, an unknown key is an error, so a typo never passes as a default."""
    known = set(keys())
    out: dict[str, str] = {}
    for k, v in config.items():
        if k in GROUPS:
            for sub, value in (v or {}).items():
                key = f"{k}.{sub}"
                if key not in known:
                    raise ParamsError(f"unknown parameter {key}")
                out[key] = str(value)
        elif k in known:
            out[k] = str(v)
    return out
