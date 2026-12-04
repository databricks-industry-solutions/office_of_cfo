"""AI ROI engine parameters: one list (key, unit, meaning, default), validated at construction, read from the
settings table and the config, and the config file carries every one of them."""
from __future__ import annotations

import pathlib
import re
import sys
from dataclasses import fields, replace

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine import forecast as F  # noqa: E402
from server.ai_roi_engine import params  # noqa: E402
from server.ai_roi_engine.basis import Basis  # noqa: E402
from server.ai_roi_engine.params import Params, ParamsError  # noqa: E402
from server.tests.test_ai_roi_engine_measures import token  # noqa: E402

CONFIG = _APP.parent / "config" / "ai_roi.yaml"


def test_every_parameter_has_a_unique_key_a_unit_and_a_meaning():
    keys = params.keys()
    assert len(keys) == len(set(keys))
    for f in fields(Params):
        assert f.metadata["unit"] in ("USD", "share", "months", "USD per Mtok") and f.metadata["meaning"], f.name
        assert "." not in f.metadata["key"] or f.metadata["key"].split(".")[0] in params.GROUPS


def test_settings_round_trip_and_missing_keys_take_the_default():
    p = replace(Params(), materiality_usd=250.0, trend_months=6)
    assert params.from_kv(p.to_kv()) == p
    assert params.from_kv({}) == Params()
    assert params.from_kv({"status.min_months_live": "4.0"}).min_months_live == 4


@pytest.mark.parametrize("kv, message", [
    ({"materiality_usd": "x"}, "materiality_usd must be a number"),
    ({"forecast.trend_months": "2.5"}, "whole number of months"),
    ({"forecast.trend_months": "0"}, "forecast.trend_months: must be at least 1 month"),
    ({"coverage_warn": "1.2"}, "coverage_warn: must be a share between 0 and 1"),
    ({"materiality_usd": "-5"}, "materiality_usd: must not be negative"),
    ({"forecast.rate_cap": "0"}, "forecast.rate_cap: must be above 0"),
    ({"status.at_risk_max_plan_ratio": "0.9"}, "must not be above status.on_track_min_plan_ratio"),
    ({"status.build_watch_overrun": "0.2"}, "must not be above status.build_at_risk_overrun"),
    ({"project_cost_coverage_threshold": "0.9"}, "must not be above coverage_warn"),
    ({"mix.economy_max_usd_per_mtok": "10"}, "mix.economy_max_usd_per_mtok: must be below mix.premium_min_usd_per_mtok"),
    ({"mix.premium_min_usd_per_mtok": "-1"}, "mix.premium_min_usd_per_mtok: must not be negative"),
])
def test_a_bad_value_names_its_key_and_the_rule(kv, message):
    with pytest.raises(ParamsError, match=re.escape(message)):
        params.from_kv(kv)


def test_the_config_is_flattened_and_a_typo_is_an_error():
    cfg = {"materiality_usd": 500, "close_day": 5, "status": {"min_months_live": 4}, "forecast": {"rate_cap": 2}}
    assert params.flatten(cfg) == {"materiality_usd": "500", "status.min_months_live": "4", "forecast.rate_cap": "2"}
    with pytest.raises(ParamsError, match="unknown parameter status.min_month_live"):
        params.flatten({"status": {"min_month_live": 4}})
    assert params.flatten({"mix": {"premium_min_usd_per_mtok": 12}}) == {"mix.premium_min_usd_per_mtok": "12"}
    with pytest.raises(ParamsError, match="unknown parameter mix.premium_min"):
        params.flatten({"mix": {"premium_min": 12}})


def test_the_config_file_sets_every_parameter_at_its_default_with_its_meaning():
    """The repo's config is the defaults; each key's comment is its meaning, so the file explains itself."""
    yaml = pytest.importorskip("yaml")
    kv = params.flatten(yaml.safe_load(CONFIG.read_text()))
    assert set(kv) == set(params.keys())
    assert params.from_kv(kv) == Params()
    comments: dict[str, str] = {}
    section = None
    for line in CONFIG.read_text().splitlines():
        top = re.match(r"^(\w+):", line)
        if top:
            section = top.group(1) if top.group(1) in params.GROUPS else None
        m = re.match(r"^(\s*)(\w+):\s*[^#\s][^#]*#\s*(.+)$", line)
        if m:
            key = f"{section}.{m.group(2)}" if m.group(1) and section else m.group(2)
            comments[key] = m.group(3).strip()
    for f in fields(Params):
        assert comments.get(f.metadata["key"]) == f.metadata["meaning"], f.metadata["key"]


@pytest.mark.parametrize("n, want", [(2, [220.0, 250.0]), (3, [220.0, 250.0]), (4, [220.0, 250.0])])
def test_the_trend_base_can_be_longer_or_shorter(n, want):
    """A straight line of 30 a month stays the same line whatever the base: 160 in May, so 220 in July and 250 in
    August (June, the month in close, is not in the base, but the line runs through it)."""
    rows = [token(160 - 30 * k, period=m) for k, m in enumerate(("2026-05", "2026-04", "2026-03", "2026-02"))]
    b = Basis(replace(Params(), trend_base_months=n), as_at="2026-06")
    assert list(F.token_spend(rows, b, ["2026-07", "2026-08"]).values()) == want


def test_a_one_month_base_holds_the_last_closed_month():
    rows = [token(100, period="2026-04"), token(160, period="2026-05")]
    b = Basis(replace(Params(), trend_base_months=1), as_at="2026-06")
    assert list(F.token_spend(rows, b, ["2026-07", "2026-08"]).values()) == [160.0, 160.0]
