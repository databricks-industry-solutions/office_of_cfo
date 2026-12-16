"""Typed loader for config/ai_roi.yaml (the customer-configurable part of the module)."""
from __future__ import annotations

import dataclasses
import os
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

import yaml

from .engine import Params, params
from .portable.render import DEFAULT_PROVIDER_PATTERNS, _provider_case

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "ai_roi.yaml"


@dataclass(frozen=True)
class Targets:
    """Return on token spend targets, as the headline shows the return (2.0 = +200%). Each dollar of token
    spend carries one: its project's, else its business unit's, else the default; any level above a
    unit (legal entity, region, the CFO's consolidated view) is the spend-weighted roll-up."""
    default_return: float = 2.0
    business_units: Mapping[str, float] = MappingProxyType({})
    projects: Mapping[str, float] = MappingProxyType({})


@dataclass(frozen=True)
class AiRoiSettings:
    grouping_tag_key: str
    pt_endpoints: Mapping[str, tuple[str, ...]]
    ai_cost_gl_filter: str | None
    close_day: int
    params: Params                    # every threshold and constant of the calculations (the engine's)
    price_multiplier: Mapping[str, float]
    grant_principals: tuple[str, ...]
    source_tables: Mapping[str, str]
    targets: Targets = Targets()      # added 23 Oct: a customer's config without them gets the default
    # (substring of the model name, maker), first match wins (added 29 Oct: a config without them gets the default)
    provider_patterns: tuple[tuple[str, str], ...] = DEFAULT_PROVIDER_PATTERNS

    def render_sources(self, raw_schema: str) -> dict[str, str]:
        """Source tables with ``{raw}`` replaced by the industry's raw schema."""
        return {k: v.format(raw=raw_schema) for k, v in self.source_tables.items()}

    def with_sources(self, overrides: Mapping[str, str]) -> AiRoiSettings:
        """A copy with some source tables replaced (e.g. the real system.* tables)."""
        unknown = set(overrides) - set(self.source_tables)
        if unknown:
            raise KeyError(f"unknown source tables: {sorted(unknown)}")
        merged = {**self.source_tables, **overrides}
        return dataclasses.replace(self, source_tables=MappingProxyType(merged))


def load_settings(path: Path | str | None = None) -> AiRoiSettings:
    raw = yaml.safe_load(Path(path or CONFIG_PATH).read_text())
    return AiRoiSettings(
        grouping_tag_key=str(raw["grouping_tag_key"]),
        pt_endpoints=MappingProxyType({k: tuple(v) for k, v in (raw.get("pt_endpoints") or {}).items()}),
        ai_cost_gl_filter=raw.get("ai_cost_gl_filter"),
        close_day=int(raw["close_day"]),
        # the engine validates them: a bad value stops the seed here, before anything is written
        params=params.from_kv(params.flatten(raw)),
        price_multiplier=MappingProxyType({k: float(v) for k, v in raw["price_multiplier"].items()}),
        # the config's (none in the repo) plus the installed app's, from CFO_APP_SP_IDS
        grant_principals=tuple(dict.fromkeys([*(raw.get("grant_principals") or []), *_app_sp_ids()])),
        source_tables=MappingProxyType(dict(raw["source_tables"])),
        targets=_targets(raw.get("targets") or {}),
        provider_patterns=_provider_patterns(raw.get("provider_patterns")),
    )


def _app_sp_ids() -> tuple[str, ...]:
    return tuple(p.strip() for p in os.environ.get("CFO_APP_SP_IDS", "").split(",") if p.strip())


def _provider_patterns(raw: dict | None) -> tuple[tuple[str, str], ...]:
    """``{substring: maker}`` in the config's order; validated as the render does, so a bad one stops the seed."""
    if raw is None:
        return DEFAULT_PROVIDER_PATTERNS
    out = tuple((str(k), str(v)) for k, v in raw.items())
    _provider_case(out)
    return out


def _targets(raw: dict) -> Targets:
    t = Targets(default_return=float(raw.get("default_return", Targets.default_return)),
                business_units=MappingProxyType({str(k): float(v) for k, v in (raw.get("business_units") or {}).items()}),
                projects=MappingProxyType({str(k): float(v) for k, v in (raw.get("projects") or {}).items()}))
    bad = [k for k, v in {"default_return": t.default_return, **t.business_units, **t.projects}.items() if not v > -1]
    if bad:
        raise ValueError(f"targets must be above -100% (a return that keeps some of the spend): {bad}")
    return t
