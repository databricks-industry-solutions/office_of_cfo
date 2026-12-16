"""Request parameters -> a validated ``Selection``, its months, and its SQL filters.

Scope is validated here, against the active industry's own org and (relabelled) business
lines, so an invalid value is a 400 and never a silent fallback to consolidated
(``personas.scope_clause`` is not used). Months are display months in and out; SQL gets
seed months (``demo_calendar``).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..demo_calendar import quarter_months, seed_months, shift_period, to_display_period, ytd_months
from . import reads
from .errors import SelectionError

SCOPE_TYPES = ("consolidated", "region", "legal_entity", "business_unit", "business_line")
WINDOWS = ("mtd", "pm", "qtd", "ytd", "py", "t12m", "fy", "custom")
MAX_CUSTOM_MONTHS = 36
COMPARES = ("prior", "prior_year", "budget")
_PERIOD = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_MIX_PAIR = re.compile(r"^([a-z]{1,16}):(\d{1,3}(\.\d{1,6})?)$")
MAX_MIX = 64                 # characters in a ``mix`` value
FACT_COLS ={"region": "region", "legal_entity": "legal_entity_id", "business_unit": "business_unit_id",
             "business_line": "business_line"}


@dataclass(frozen=True)
class Selection:
    scope_type: str
    scope_id: str
    project: str            # "all" | a project code | "none" (the no-project buckets)
    period: str             # display month the window ends in
    window: str
    compare: str
    close_display: str      # display month of the last actuals (the open period, the month in close)
    start_display: str | None = None     # display month of the first data (None: unknown)
    start: str | None = None             # display month a custom window starts in (``custom`` only)
    last_closed: str = ""   # display month of the last closed month: the headline windows end here, so spend and
                            # approved benefits cover the same months (the month in close stays in the charts)

    @property
    def project_code(self) -> str | None:
        return None if self.project in ("all", "none") else self.project

    def echo(self) -> dict:
        return {"scope_type": self.scope_type, "scope_id": self.scope_id, "project": self.project,
                "period": self.period, "window": self.window, "compare": self.compare,
                "close_period": self.close_display, "last_closed": self.last_closed or self.close_display,
                "first_period": self.start_display, "start": self.start}


def _lit(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def last_closed_of(open_period: str, data_start: str | None = None) -> str:
    """Display month of the last closed month: the one before the month in close, unless that is before the data."""
    close_display = to_display_period(open_period)
    before = shift_period(close_display, -1)
    start = to_display_period(data_start) if data_start else None
    return before if not start or before >= start else close_display


def parse(scope_type: str | None = None, scope_id: str | None = None, project: str | None = None,
          period: str | None = None, window: str | None = None, compare: str | None = None,
          start: str | None = None, *, open_period: str, data_start: str | None = None) -> Selection:
    """Validate every parameter; raise ``SelectionError`` on the first invalid one.

    ``open_period`` / ``data_start``: seed months of the last and the first month with data.
    ``start``: the first month of a ``custom`` window (``period`` is its last); ignored otherwise.
    """
    scope_type = (scope_type or "consolidated").strip()
    scope_id = (scope_id or "ALL").strip()
    project = (project or "all").strip()
    window = (window or "ytd").strip().lower()
    compare = (compare or "prior_year").strip().lower()
    close_display = to_display_period(open_period)
    start_display = to_display_period(data_start) if data_start else None
    # the month in close is not in the headline windows: its token spend is counted in full while its benefits
    # are still being approved. With no closed month yet (the first month of data) it is all there is.
    last_closed = last_closed_of(open_period, data_start)
    period = (period or last_closed).strip()
    if period == close_display:
        period = last_closed

    if scope_type not in SCOPE_TYPES:
        raise SelectionError(f"unknown scope_type {scope_type!r}")
    if scope_type == "consolidated":
        scope_id = "ALL"
    elif scope_type == "business_line":
        if scope_id not in reads.business_lines():
            raise SelectionError(f"unknown business line {scope_id!r} in this industry")
    else:
        key = {"region": "region", "legal_entity": "legal_entity_id", "business_unit": "business_unit_id"}[scope_type]
        if scope_id not in {str(o[key]) for o in reads.org_units()}:
            raise SelectionError(f"unknown {scope_type} {scope_id!r} in this industry")
    if project not in ("all", "none"):
        if project not in {p["project_code"] for p in reads.projects()}:
            raise SelectionError(f"unknown project {project!r}")
    if not _PERIOD.match(period):
        raise SelectionError(f"period must be YYYY-MM, got {period!r}")
    if period > close_display:
        raise SelectionError(f"period {period} is after the last closed month {close_display}")
    if start_display and period < start_display:
        raise SelectionError(f"period {period} is before the first month with data {start_display}")
    if window not in WINDOWS:
        raise SelectionError(f"window must be one of {WINDOWS}")
    if compare not in COMPARES:
        raise SelectionError(f"compare must be one of {COMPARES}")
    if window == "custom":
        start = (start or "").strip()
        if not _PERIOD.match(start):
            raise SelectionError(f"a custom window needs start as YYYY-MM, got {start!r}")
        if start > period:
            raise SelectionError(f"start {start} is after the window's last month {period}")
        if start_display and start < start_display:
            raise SelectionError(f"start {start} is before the first month with data {start_display}")
        if len(_span(start, period)) > MAX_CUSTOM_MONTHS:
            raise SelectionError(f"a custom window is at most {MAX_CUSTOM_MONTHS} months")
    else:
        start = None
    return Selection(scope_type, scope_id, project, period, window, compare, close_display, start_display, start,
                     last_closed)


def parse_mix(text: str) -> dict[str, float]:
    """``economy:0.5,mid:0.4,premium:0.1`` -> shares by tier. Only the form is checked here; whether the shares fit
    the tiers (known, priced, adding up to 1) is the engine's to say."""
    if len(text) > MAX_MIX:
        raise SelectionError(f"mix is at most {MAX_MIX} characters")
    out: dict[str, float] = {}
    for pair in text.split(","):
        m = _MIX_PAIR.match(pair.strip())
        if not m or m.group(1) in out:
            raise SelectionError("mix must be tier:share pairs, e.g. economy:0.5,mid:0.4,premium:0.1")
        out[m.group(1)] = float(m.group(2))
    if len(out) > 4:
        raise SelectionError("mix has at most 4 tiers")
    return out


def _span(start: str, end: str) -> list[str]:
    out, m = [], start
    while m <= end:
        out.append(m)
        m = shift_period(m, 1)
    return out


def display_months(sel: Selection) -> dict[str, list[str]]:
    """``actual`` / ``forecast`` / ``compare`` display months for the window (spec "Periods").

    "prior", as on the Statements pages: the previous month (MTD, last month), the previous quarter to
    date (QTD), the same number of months just before (T12M, a custom range); YTD and the full years have
    no sequential prior, so a year earlier. ``fy`` is the calendar year of ``period``: actuals up to the
    last closed month, then forecast to December (a past year is all actuals). ``pm`` is the month before
    ``period``, ``py`` the calendar year before it, ``custom`` ``start`` to ``period``.
    """
    p, w = sel.period, sel.window
    forecast: list[str] = []
    if w == "mtd":
        actual = [p]
    elif w == "pm":
        actual = [shift_period(p, -1)]
    elif w == "py":
        actual = _span(f"{int(p[:4]) - 1}-01", f"{int(p[:4]) - 1}-12")
    elif w == "custom":
        actual = _span(sel.start or p, p)
    elif w == "qtd":
        actual = quarter_months(p)
    elif w == "ytd":
        actual = ytd_months(p)
    elif w == "t12m":
        actual = _span(shift_period(p, -11), p)
    else:
        year = _span(f"{p[:4]}-01", f"{p[:4]}-12")
        cut = sel.last_closed or sel.close_display
        actual = [m for m in year if m <= cut]
        forecast = [m for m in year if m > cut]            # from the month in close on, as an estimate
    if sel.compare == "budget":
        compare = actual + forecast
    else:
        back = {"mtd": 1, "pm": 1, "qtd": 3, "custom": len(actual)}.get(w, 12) if sel.compare == "prior" else 12
        compare = [shift_period(m, -back) for m in actual + forecast]
    return {"actual": actual, "forecast": forecast, "compare": compare}


def end_month(sel: Selection) -> str:
    """The window's last display month: the month before ``period`` for ``pm``, December of the year before
    for ``py``, otherwise ``period`` (for ``fy``, the forecast runs on after it)."""
    if sel.window == "pm":
        return shift_period(sel.period, -1)
    if sel.window == "py":
        return f"{int(sel.period[:4]) - 1}-12"
    return sel.period


def missing_months(sel: Selection, d: dict[str, list[str]] | None = None) -> dict[str, list[str]]:
    """Display months of the window and its comparison that fall before the first data."""
    d = d or display_months(sel)
    start = sel.start_display
    if not start:
        return {"actual": [], "compare": []}
    return {"actual": [m for m in d["actual"] if m < start],
            "compare": [m for m in d["compare"] if m < start] if sel.compare != "budget" else []}


def months(sel: Selection) -> dict[str, list[str]]:
    """``display_months`` in seed months, for SQL and the facts rows."""
    return {k: seed_months(v) for k, v in display_months(sel).items()}


def where(sel: Selection, cols: dict[str, str] = FACT_COLS, project_col: str | None = "project_code",
          entity_only: bool = False, period_col: str | None = None, periods: list[str] | None = None) -> str:
    """`` WHERE ...`` for the selection's entity scope (and project, unless ``entity_only``), and
    optionally ``period_col IN (periods)`` (seed months, built here from validated values)."""
    conds = []
    if period_col and periods is not None:
        ok = [m for m in periods if _PERIOD.match(m)]
        conds.append(f"{period_col} IN ({', '.join(_lit(m) for m in ok) or 'NULL'})")
    if sel.scope_type != "consolidated":
        conds.append(f"{cols[sel.scope_type]} = {_lit(sel.scope_id)}")
    if project_col and not entity_only:
        if sel.project == "none":
            conds.append(f"{project_col} IS NULL")
        elif sel.project != "all":
            conds.append(f"{project_col} = {_lit(sel.project)}")
    return (" WHERE " + " AND ".join(conds)) if conds else ""
