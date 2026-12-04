"""13-Week Cash API (treasury, direct method).

Read-only: `treasury_inputs` does the warehouse reads, the pure
`treasury_engine.forecast`, `treasury_backtest.backtest` and `treasury_stress.stress`
do the math. No Lakebase — overrides and rule editing are later phases. Dates are returned on the seed calendar plus a `display_*` twin
on the demo calendar (X-Demo-Today). Only the close date is month-shifted; every
other date moves by the same number of days, so weeks stay seven days apart on
screen (a per-date month shift would make them uneven across month ends).
"""
from datetime import date, timedelta

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from ..demo_calendar import month_offset, shift_date, shift_period
from ..treasury_backtest import backtest
from ..treasury_engine import forecast
from ..treasury_inputs import get_inputs, history
from ..treasury_stress import SIMULATIONS, stress

router = APIRouter()


@router.get("/treasury/13w")
def thirteen_week(as_of: str = Query(None), min_cash: float = Query(None)):
    """13-week cash grid + open-invoice detail + month 1–3 tie-out to FP&A."""
    out = forecast(get_inputs(as_of, min_cash=min_cash))
    off = month_offset()
    close = date.fromisoformat(out["as_of"])
    shift = timedelta(days=(shift_date(close, off) - close).days if off else 0)

    def _display(iso: str) -> str:
        return (date.fromisoformat(iso) + shift).isoformat()

    out["display_as_of"] = _display(out["as_of"])
    for w in out["weeks"]:
        w["display_start"], w["display_end"] = _display(w["start"]), _display(w["end"])
    for i in out["items"]:
        i["display_expected_date"] = _display(i["expected_date"])
        i["display_due_date"] = _display(i["due_date"])
    for m in out["reconciliation"]:
        m["display_period"] = shift_period(m["period"], off)
    return out


@router.get("/treasury/backtest")
def thirteen_week_backtest(as_of: str = Query(None)):
    """Accuracy of the AI payment-habit forecast: weekly replays of past closes
    scored against settled invoices, vs a due-date baseline."""
    close, invoices = history(as_of)
    out = backtest(invoices, close)
    off = month_offset()
    shift = timedelta(days=(shift_date(close, off) - close).days if off else 0)
    rep = out["replays"]
    for k in ("first_as_of", "last_as_of"):
        rep[f"display_{k}"] = ((date.fromisoformat(rep[k]) + shift).isoformat()
                               if rep[k] else None)
    out["display_cutoff"] = (close + shift).isoformat()
    return out


class StressIn(BaseModel):
    shocks: list[dict] = Field(default_factory=list)
    min_cash: float | None = None
    as_of: str | None = None
    simulations: int = Field(default=SIMULATIONS, ge=0, le=5000)


@router.post("/treasury/stress")
def thirteen_week_stress(body: StressIn):
    """The 13 weeks under named shocks: base vs stressed cash, what changed, each
    shock's breaking point and the chance of dipping below minimum cash."""
    inp = get_inputs(body.as_of, min_cash=body.min_cash)
    out = stress(inp, body.shocks, inp.min_cash, body.simulations)
    off = month_offset()
    close = date.fromisoformat(out["as_of"])
    shift = timedelta(days=(shift_date(close, off) - close).days if off else 0)
    out["display_as_of"] = (close + shift).isoformat()
    for w in out["weeks"]:
        w["display_start"] = (date.fromisoformat(w["start"]) + shift).isoformat()
        w["display_end"] = (date.fromisoformat(w["end"]) + shift).isoformat()
    return out
