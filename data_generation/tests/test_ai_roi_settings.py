"""AI ROI module configuration: defaults, isolation from demo.yaml, no hardcoded grants."""
from __future__ import annotations

import re
import sys
from pathlib import Path

DATA_GENERATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA_GENERATION))

from ai_roi.settings import load_settings  # noqa: E402

ROOT = DATA_GENERATION.parent


def test_settings_defaults(monkeypatch):
    monkeypatch.delenv("CFO_APP_SP_IDS", raising=False)
    s = load_settings()
    assert s.grouping_tag_key == "project_code"
    assert s.params.materiality_usd == 1000
    assert s.params.coverage_threshold == 0.5
    assert set(s.price_multiplier) == {"hosted", "pt", "external"}
    assert all(v == 1.0 for v in s.price_multiplier.values())
    assert s.params.on_track_min_plan_ratio == 0.8
    assert s.params.at_risk_max_plan_ratio == 0.5
    assert s.params.at_risk_net_return_months == 3
    assert s.params.min_months_live == 3
    assert s.params == type(s.params)()          # the repo's config is the engine's defaults
    assert s.grant_principals == ()                # no workspace ids in the repo; setup passes the app's
    assert s.pt_endpoints == {}            # customer override; demo uses demo/profiles.py
    assert s.ai_cost_gl_filter is None     # demo GL has no AI lines


def test_grant_principals_come_from_the_install(monkeypatch):
    monkeypatch.setenv("CFO_APP_SP_IDS", "sp-prod, sp-preview,sp-prod")
    assert load_settings().grant_principals == ("sp-prod", "sp-preview")


def test_module_config_is_its_own_file():
    import yaml
    assert "ai_roi" not in yaml.safe_load((ROOT / "config/demo.yaml").read_text())


def test_no_hardcoded_grant_uuids_in_module_code():
    for f in (DATA_GENERATION / "ai_roi").rglob("*.py"):
        assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-", f.read_text()), f


def test_source_tables_are_configurable():
    s = load_settings()
    assert s.source_tables["ai_gateway_usage"].endswith(".sys_ai_gateway_usage")
    assert "{raw}" in s.source_tables["billing_usage"]  # rendered per industry


def test_render_sources_formats_raw_schema():
    rendered = load_settings().render_sources("office_of_cfo.software_raw")
    assert rendered["billing_usage"] == "office_of_cfo.software_raw.sys_billing_usage"
    assert all("{raw}" not in v for v in rendered.values())


def test_with_sources_swaps_to_system_tables():
    s = load_settings().with_sources({"billing_usage": "system.billing.usage"})
    assert s.render_sources("x.y")["billing_usage"] == "system.billing.usage"
    assert s.render_sources("x.y")["list_prices"] == "x.y.sys_list_prices"   # others untouched


def test_settings_are_immutable():
    import dataclasses
    import pytest
    s = load_settings()
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.close_day = 6  # type: ignore[misc]
    with pytest.raises(TypeError):
        s.price_multiplier["hosted"] = 2.0  # type: ignore[index]


def test_load_settings_from_explicit_path(tmp_path):
    p = tmp_path / "ai_roi.yaml"
    p.write_text((ROOT / "config/ai_roi.yaml").read_text().replace("materiality_usd: 1000", "materiality_usd: 250"))
    assert load_settings(p).params.materiality_usd == 250


def test_a_bad_parameter_stops_the_seed_before_anything_is_written(tmp_path):
    import pytest
    from ai_roi.engine import ParamsError
    p = tmp_path / "ai_roi.yaml"
    text = (ROOT / "config/ai_roi.yaml").read_text()
    p.write_text(text.replace("  min_months_live: 3", "  min_month_live: 3"))
    with pytest.raises(ParamsError, match="unknown parameter status.min_month_live"):
        load_settings(p)
    p.write_text(text.replace("  rate_cap: 1.5", "  rate_cap: 0"))
    with pytest.raises(ParamsError, match="forecast.rate_cap: must be above 0"):
        load_settings(p)


def test_provider_patterns_default_to_the_render_s_and_a_bad_one_stops_the_seed(tmp_path):
    import pytest
    from ai_roi.portable.render import DEFAULT_PROVIDER_PATTERNS
    assert load_settings().provider_patterns == DEFAULT_PROVIDER_PATTERNS     # the config lists the defaults
    p = tmp_path / "ai_roi.yaml"
    text = (ROOT / "config/ai_roi.yaml").read_text()
    p.write_text(text.replace("  qwen: alibaba", "  qwen: alibaba\n  mistral: mistral"))
    assert load_settings(p).provider_patterns[-1] == ("mistral", "mistral")
    p.write_text(text.replace("  qwen: alibaba", "  Qwen: Alibaba"))
    with pytest.raises(ValueError, match="lowercase"):
        load_settings(p)
