"""AI ROI v2 measures: parity with every mv_ai_roi measure, on the local warehouse (the rules themselves:
test_ai_roi_engine_measures)."""
from __future__ import annotations

import pathlib
import re
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine import measures as M  # noqa: E402
from server.tests.test_ai_roi_engine_measures import B  # noqa: E402


@pytest.fixture(scope="module")
def mv_exprs():
    pytest.importorskip("duckdb")
    yaml = pytest.importorskip("yaml")
    from server.tests.ai_roi_local import _dg
    _dg()
    from ai_roi.portable.render import render_metric_view
    sql = render_metric_view(target="c.s.mv", facts="FACTS", materiality_usd=B.params.materiality_usd,
                             coverage_threshold=B.params.coverage_threshold)
    return {m["name"]: m["expr"] for m in yaml.safe_load(sql.split("$$")[1])["measures"]}


def _expand(expr: str, exprs: dict) -> str:
    return re.sub(r"MEASURE\(`([^`]+)`\)", lambda m: f"({_expand(exprs[m.group(1)], exprs)})", expr)


def test_every_metric_view_measure_has_a_python_twin(mv_exprs):
    assert set(mv_exprs) == set(M.MEASURES)


@pytest.mark.parametrize("industry", ["consumer", "software", "fsi", "energy", "capmarkets"])
def test_python_measures_equal_the_metric_view(monkeypatch, mv_exprs, industry):
    pytest.importorskip("pandas")
    from server.ai_roi import reads, selection, settings
    from server.tests.ai_roi_local import install
    wh = install(monkeypatch, industry)
    s = settings.load()
    assert (s.params.materiality_usd, s.params.coverage_threshold) == (B.params.materiality_usd, B.params.coverage_threshold)
    code = reads.projects()[0]["project_code"]
    line = reads.business_lines()[0]
    sels = [dict(), dict(scope_type="business_unit", scope_id="BU-200"), dict(scope_type="region", scope_id="EMEA"),
            dict(scope_type="business_line", scope_id=line), dict(project=code),
            dict(scope_type="business_unit", scope_id="BU-200", project=code), dict(project="none")]
    facts = f"office_of_cfo.{industry}_serving.ai_roi_facts"
    for kw in sels:
        sel = selection.parse(open_period=s.open_period, **kw)
        rows = reads.facts(selection.where(sel))
        windows = (["2026-04", "2026-05", "2026-06"], ["2026-02"], [f"2025-{m:02d}" for m in range(1, 13)],
                   [f"2026-{m:02d}" for m in range(1, 13)])          # the last one runs into the forecast
        for months in windows:
            cut = M.in_months(rows, months)
            where = selection.where(sel)
            period = "period IN (" + ", ".join(f"'{m}'" for m in months) + ")"
            where = f"{where} AND {period}" if where else f" WHERE {period}"
            for name, expr in mv_exprs.items():
                sql = f"SELECT {_expand(expr, mv_exprs)} AS v FROM {facts}{where}"
                want = wh.con.execute(wh._duck(sql)).fetchone()[0]
                got = M.evaluate(name, cut, s.basis())
                if want is None or got is None:
                    assert want is None and got is None, (industry, kw, months, name, want, got)
                else:
                    assert abs(float(want) - float(got)) < 0.011, (industry, kw, months, name, want, got)
