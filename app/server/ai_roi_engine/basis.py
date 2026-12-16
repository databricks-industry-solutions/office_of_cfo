"""What every rule needs besides the rows."""
from __future__ import annotations

from dataclasses import dataclass

from .params import Params


@dataclass(frozen=True)
class Basis:
    params: Params
    as_at: str                                   # the month in close (seed month): the last month with actuals
    not_live: frozenset[str] | None = None       # projects not live at the close, from the register; None: judged
                                                 # from the rows (a project with a budget and no token spend yet)
