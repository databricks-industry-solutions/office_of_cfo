"""AI ROI v2: selection parsing, local scope validation, window months, settings."""
from __future__ import annotations

import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server import demo_calendar  # noqa: E402
from server.ai_roi import reads, selection, settings  # noqa: E402
from server.ai_roi.errors import SelectionError, Unavailable  # noqa: E402

OPEN = "2026-06"
ORG = [{"business_unit_id": b, "business_unit_name": n, "region": r, "legal_entity_id": le,
        "legal_entity_name": le} for b, n, r, le in (("BU-100", "North America", "AMER", "LE-US"),
                                                     ("BU-200", "EMEA", "EMEA", "LE-NL"),
                                                     ("BU-900", "Corporate", "GLOBAL", "LE-CORP"))]
LINES = ["Energy Supply", "Generation", "Trading & Optimization"]          # energy, relabelled
PROJECTS = [{"project_code": "PRJ-EN-01"}, {"project_code": "PRJ-EN-02"}]


@pytest.fixture(autouse=True)
def fake_reads(monkeypatch):
    monkeypatch.setattr(reads, "org_units", lambda: ORG)
    monkeypatch.setattr(reads, "business_lines", lambda: LINES)
    monkeypatch.setattr(reads, "projects", lambda: PROJECTS)
    demo_calendar.set_browser_today(None)
    yield
    demo_calendar.set_browser_today(None)


def _parse(**kw):
    return selection.parse(open_period=OPEN, **kw)


@pytest.mark.parametrize("scope_type, scope_id", [("consolidated", None), ("region", "EMEA"),
                                                  ("legal_entity", "LE-CORP"), ("business_unit", "BU-900"),
                                                  ("business_line", "Energy Supply")])
def test_valid_scopes(scope_type, scope_id):
    sel = _parse(scope_type=scope_type, scope_id=scope_id, project="PRJ-EN-02")
    assert sel.scope_type == scope_type and sel.project_code == "PRJ-EN-02"


@pytest.mark.parametrize("kw", [
    {"scope_type": "business_unit", "scope_id": "BU-999"},
    {"scope_type": "region", "scope_id": "MARS"},
    {"scope_type": "business_line", "scope_id": "Products"},       # baseline name in a relabelled industry
    {"scope_type": "org_unit", "scope_id": "X"},
    {"project": "PRJ-XX-01"},
    {"project": "x'; DROP TABLE t; --"},
    {"period": "2026-6"},
    {"period": "2026-07"},                                         # after the last closed month
    {"window": "week"},
    {"compare": "plan"},
])
def test_invalid_parameters_raise(kw):
    with pytest.raises(SelectionError):
        _parse(**kw)


def test_org_read_failure_is_unavailable_not_consolidated(monkeypatch):
    def broken():
        raise Unavailable("org")
    monkeypatch.setattr(reads, "org_units", broken)
    with pytest.raises(Unavailable):
        _parse(scope_type="business_unit", scope_id="BU-100")


def test_defaults_and_where():
    sel = _parse()
    assert (sel.scope_type, sel.scope_id, sel.project, sel.period, sel.window, sel.compare) == \
        ("consolidated", "ALL", "all", "2026-05", "ytd", "prior_year")     # the last closed month, not the one in close
    assert sel.close_display == OPEN and sel.last_closed == "2026-05" and sel.echo()["last_closed"] == "2026-05"
    assert _parse(period=OPEN).period == "2026-05"                      # asking for the month in close gets the closed one
    assert selection.where(sel) == ""
    sel = _parse(scope_type="business_line", scope_id="Trading & Optimization", project="none")
    assert selection.where(sel) == " WHERE business_line = 'Trading & Optimization' AND project_code IS NULL"
    assert selection.where(sel, entity_only=True) == " WHERE business_line = 'Trading & Optimization'"


def test_window_months_on_the_display_calendar_with_an_offset():
    demo_calendar.set_browser_today("2026-09-15")                 # display = seed + 3 months
    sel = _parse(window="ytd")
    assert sel.close_display == "2026-09" and sel.period == sel.last_closed == "2026-08"
    d = selection.display_months(sel)
    assert d["actual"] == [f"2026-{m:02d}" for m in range(1, 9)] and d["forecast"] == []
    assert d["compare"] == [f"2025-{m:02d}" for m in range(1, 9)]
    assert selection.months(sel)["actual"] == [selection.shift_period(m, -3) for m in d["actual"]]
    assert selection.months(sel)["actual"][-1] == selection.shift_period(OPEN, -1)


@pytest.mark.parametrize("window, compare, actual, forecast, cmp", [
    # the headline windows end at the last closed month (May); the month in close (June) is not in them
    ("mtd", "prior", ["2026-05"], [], ["2026-04"]),
    ("mtd", "prior_year", ["2026-05"], [], ["2025-05"]),
    ("qtd", "prior", ["2026-04", "2026-05"], [], ["2026-01", "2026-02"]),                          # as Statements
    ("qtd", "prior_year", ["2026-04", "2026-05"], [], ["2025-04", "2025-05"]),
    ("ytd", "prior", [f"2026-{m:02d}" for m in range(1, 6)], [], [f"2025-{m:02d}" for m in range(1, 6)]),
    ("t12m", "prior", [f"2025-{m:02d}" for m in range(6, 13)] + [f"2026-{m:02d}" for m in range(1, 6)], [],
     [f"2024-{m:02d}" for m in range(6, 13)] + [f"2025-{m:02d}" for m in range(1, 6)]),
    # the full year: actuals to the last closed month, the forecast from the month in close on
    ("fy", "budget", [f"2026-{m:02d}" for m in range(1, 6)], [f"2026-{m:02d}" for m in range(6, 13)],
     [f"2026-{m:02d}" for m in range(1, 13)]),
])
def test_windows_and_comparisons(window, compare, actual, forecast, cmp):
    d = selection.display_months(_parse(window=window, compare=compare))
    assert (d["actual"], d["forecast"], d["compare"]) == (actual, forecast, cmp)


@pytest.mark.parametrize("kw, actual, cmp, end", [
    ({"window": "pm", "compare": "prior"}, ["2026-04"], ["2026-03"], "2026-04"),
    ({"window": "pm", "compare": "prior_year"}, ["2026-04"], ["2025-04"], "2026-04"),
    ({"window": "py", "compare": "prior_year"}, [f"2025-{m:02d}" for m in range(1, 13)],
     [f"2024-{m:02d}" for m in range(1, 13)], "2025-12"),
    ({"window": "custom", "start": "2026-02", "period": "2026-04", "compare": "prior"},
     ["2026-02", "2026-03", "2026-04"], ["2025-11", "2025-12", "2026-01"], "2026-04"),       # the 3 months before
    ({"window": "custom", "start": "2025-11", "period": "2026-02", "compare": "prior_year"},
     ["2025-11", "2025-12", "2026-01", "2026-02"], ["2024-11", "2024-12", "2025-01", "2025-02"], "2026-02"),
    ({"window": "custom", "start": "2026-03", "period": "2026-03", "compare": "budget"},
     ["2026-03"], ["2026-03"], "2026-03"),
])
def test_the_date_picker_windows(kw, actual, cmp, end):
    sel = _parse(**kw)
    d = selection.display_months(sel)
    assert (d["actual"], d["forecast"], d["compare"]) == (actual, [], cmp)
    assert selection.end_month(sel) == end
    assert sel.echo()["start"] == (kw["start"] if kw["window"] == "custom" else None)


@pytest.mark.parametrize("kw, match", [
    ({"window": "custom"}, "needs start"),
    ({"window": "custom", "start": "2026-5"}, "needs start"),
    ({"window": "custom", "start": "2026-05", "period": "2026-04"}, "after the window's last month"),
    ({"window": "custom", "start": "2024-06", "data_start": "2024-07"}, "before the first month"),
    ({"window": "custom", "start": "2023-01"}, "at most 36 months"),
])
def test_a_custom_window_is_validated(kw, match):
    with pytest.raises(SelectionError, match=match):
        _parse(**kw)


def test_start_is_ignored_outside_a_custom_window():
    assert _parse(window="ytd", start="2026-02").start is None


def test_months_before_the_data_start_are_reported_or_rejected():
    sel = _parse(period="2025-03", window="t12m", data_start="2024-07")
    prior = selection.display_months(sel)["compare"]                     # Apr 2023 .. Mar 2024: all before
    assert selection.missing_months(sel) == {"actual": ["2024-04", "2024-05", "2024-06"], "compare": prior}
    assert len(prior) == 12
    assert selection.missing_months(_parse(data_start="2024-07")) == {"actual": [], "compare": []}
    for period in ("2024-06", "0000-01"):
        with pytest.raises(SelectionError, match="before the first month"):
            _parse(period=period, data_start="2024-07")


def test_period_filter_in_where():
    sel = _parse(scope_type="business_unit", scope_id="BU-100")
    w = selection.where(sel, project_col=None, period_col="l.period", periods=["2026-05", "bad'"])
    assert w == " WHERE l.period IN ('2026-05') AND business_unit_id = 'BU-100'"


def test_settings_parse_and_fail_loudly():
    rows = [{"key": k, "value": v} for k, v in (
        ("materiality_usd", "1000.0"), ("project_cost_coverage_threshold", "0.5"), ("open_period", OPEN),
        ("close_day", "5"), ("status.on_track_min_plan_ratio", "0.8"), ("status.at_risk_max_plan_ratio", "0.5"),
        ("status.at_risk_net_return_months", "3"), ("status.min_months_live", "3"),
        ("pricing_basis", "list price x price_multiplier"), ("price_multiplier.hosted", "1.0"))]
    s = settings.from_rows(rows)
    assert s.params.materiality_usd == 1000 and s.params.min_months_live == 3 and s.price_multiplier == {"hosted": 1.0}
    with pytest.raises(Unavailable, match="close_day"):
        settings.from_rows([r for r in rows if r["key"] != "close_day"])
    with pytest.raises(Unavailable):
        settings.from_rows([{**r, "value": "x"} if r["key"] == "materiality_usd" else r for r in rows])
    assert settings.from_rows([{**r, "value": "3.0"} if r["key"] == "status.min_months_live" else r
                               for r in rows]).params.min_months_live == 3


def test_the_first_month_of_data_is_the_month_in_close_and_all_there_is():
    """No closed month yet: the headline falls back to the month in close rather than to nothing."""
    sel = _parse(data_start=OPEN)
    assert sel.last_closed == sel.close_display == OPEN and sel.period == OPEN
    assert selection.last_closed_of(OPEN, "2026-05") == "2026-05"
    assert selection.last_closed_of(OPEN, None) == "2026-05"
