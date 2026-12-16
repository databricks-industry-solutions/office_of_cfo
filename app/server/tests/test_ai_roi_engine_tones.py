"""AI ROI engine tones: colour only where there is a judgement, on the parameters' lines (the cases of
``aiRoiFormat.test.ts``, then the same rules on other parameters)."""
from __future__ import annotations

import dataclasses
import pathlib
import sys

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine import tones as T  # noqa: E402
from server.ai_roi_engine.basis import Basis  # noqa: E402
from server.ai_roi_engine.params import Params  # noqa: E402

B = Basis(Params(), "2026-06")


def _b(**kw) -> Basis:
    return dataclasses.replace(B, params=dataclasses.replace(B.params, **kw))


def test_overspend_is_neutral_within_the_watch_overrun_then_amber_then_red():
    assert [T.overspend(a, 100, B) for a in (104, 110, 120, 80)] == ["neutral", "warn", "bad", "neutral"]
    assert [T.overspend(a, 100, B) for a in (105, 105.01, 115, 115.01)] == ["neutral", "warn", "warn", "bad"]
    assert T.overspend(None, 100, B) == T.overspend(100, 0, B) == T.overspend(100, None, B) == "neutral"
    assert T.overspend(110, 100, _b(build_watch_overrun=0.1, build_at_risk_overrun=0.2)) == "neutral"


def test_attainment_follows_the_status_lines():
    assert [T.attainment(r, B) for r in (0.4, 0.7, 0.9, None)] == ["bad", "warn", "good", "neutral"]
    assert [T.attainment(r, B) for r in (0.5, 0.4999, 0.8, 0.7999)] == ["warn", "bad", "good", "warn"]   # the edges
    assert T.attainment(0.7, _b(on_track_min_plan_ratio=0.7)) == "good"


def test_a_return_against_its_target():
    assert [T.target(v, 1.0) for v in (1.0, 1.2, 0.5, -0.1)] == ["good", "good", "warn", "bad"]
    assert T.target(1.0 - 1e-12, 1.0) == "good" and T.target(None, 1.0) == T.target(1.0, None) == "neutral"


def test_coverage_is_red_under_the_na_threshold_and_amber_under_the_warn_line():
    assert [T.coverage(v, B) for v in (0.4, 0.7, 0.9, None)] == ["bad", "warn", "neutral", "neutral"]
    assert T.coverage(0.7, _b(coverage_warn=0.6)) == "neutral"


def test_changes_inside_the_materiality_band_stay_neutral():
    assert [T.change(c, 2.18, "ratio", B) for c in (2.20, 2.30, 2.00)] == ["neutral", "good", "bad"]
    assert [T.change(106 if i else 104, 100, "money", B) for i in (0, 1)] == ["neutral", "good"]
    assert T.change(106, 100, "money", B, good_when_up=False) == "bad"
    assert T.change(None, 100, "money", B) == "neutral"
    assert T.change(104, 100, "money", _b(change_materiality=0.02)) == "good"


def test_reaching_a_target():
    assert [T.reached(a) for a in (1.0, 0.99, None)] == ["good", "bad", "neutral"]
