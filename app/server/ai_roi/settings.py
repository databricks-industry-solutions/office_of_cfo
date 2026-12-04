"""Thresholds and status rules from ``{SRV}.ai_roi_settings``, as the engine's ``Params``, plus the month in
close and the operational keys.

The seed writes them from ``config/ai_roi.yaml``; ``config/`` is not deployed with the app,
so the API reads the table, not the file.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..ai_roi_engine import params
from ..ai_roi_engine.basis import Basis
from ..ai_roi_engine.params import Params
from . import reads
from .errors import Unavailable

REQUIRED = ("materiality_usd", "project_cost_coverage_threshold", "open_period", "close_day",
            "status.on_track_min_plan_ratio", "status.at_risk_max_plan_ratio",
            "status.at_risk_net_return_months", "status.min_months_live")


@dataclass(frozen=True)
class Settings:
    params: Params                   # the engine's thresholds and rules
    open_period: str                 # seed month: the last month with actuals (the month in close)
    close_day: int
    pricing_basis: str
    price_multiplier: dict[str, float]
    seeded_at: str | None = None         # when the seed last reset the demo (sign-off activity before it is ignored)
    params_applied_at: str | None = None  # when the parameters were last applied (a seed or a params-only deploy)

    def basis(self, not_live=None) -> Basis:
        """What the engine's rules need: the parameters, the month in close, the projects not live yet."""
        return Basis(self.params, self.open_period, None if not_live is None else frozenset(not_live))


def from_rows(rows: list[dict]) -> Settings:
    kv = {str(r["key"]): str(r["value"]) for r in rows}
    missing = [k for k in REQUIRED if k not in kv]
    if missing:
        raise Unavailable(f"ai_roi_settings is missing {missing}; reseed the module", code="settings")
    try:
        return _parse(kv)
    except ValueError as e:
        raise Unavailable(f"ai_roi_settings has a bad value ({e}); reseed the module", code="settings") from e


def _parse(kv: dict[str, str]) -> Settings:
    # the rule keys added later (21 Oct phase rules) are optional: the engine's defaults apply
    return Settings(
        params=params.from_kv(kv),
        open_period=kv["open_period"],
        close_day=int(float(kv["close_day"])),
        pricing_basis=kv.get("pricing_basis", ""),
        price_multiplier={k.split(".", 1)[1]: float(v) for k, v in kv.items() if k.startswith("price_multiplier.")},
        seeded_at=kv.get("seeded_at") or None,
        params_applied_at=kv.get("params_applied_at") or None,
    )


def load() -> Settings:
    return from_rows(reads.settings_rows())
