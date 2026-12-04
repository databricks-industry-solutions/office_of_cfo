"""Per-industry AI ROI demo profiles: every attribution path, identical structure, stable ids."""
from __future__ import annotations

import sys
from pathlib import Path

DATA_GENERATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA_GENERATION))

from ai_roi.demo.catalogue import AVAILABLE_PPT, MODELS, PT_FAMILIES, RETIRED  # noqa: E402
from ai_roi.demo.profiles import _SERVICE_SLOTS, PROFILES  # noqa: E402
from industry_profiles import INDUSTRIES, profile  # noqa: E402

BUS = {"BU-100", "BU-200", "BU-300", "BU-400", "BU-900"}
LINES = {"Products", "Services", "Shared Services"}


def test_every_industry_has_a_profile():
    assert set(PROFILES) == set(INDUSTRIES)


def test_every_industry_exercises_every_attribution_path():
    for ind in INDUSTRIES:
        p = PROFILES[ind]
        assert 6 <= len(p.projects) <= 10
        assert any(e.tag_bu and e.tag_project for e in p.pt_endpoints)        # dedicated PT
        assert any(e.tag_bu is None for e in p.pt_endpoints)                  # shared PT
        assert any(s.tag_bu and s.tag_project is None for s in p.services)    # BU, no project
        multi = [pr for pr in p.projects if len(pr.bu_shares) > 1]
        assert len(multi) >= 2                                                # spans BUs
        assert any(s.request_tag_mix for s in p.services if s.kind == "hosted")
        assert any(s.request_tag_mix for s in p.services if s.kind == "external")
        assert any((None, None, None) in (s.request_tag_mix or {}) for s in p.services)  # untagged traffic
        codes = {pr.code for pr in p.projects}
        assert any(k[2] and k[2] not in codes for s in p.services for k in (s.request_tag_mix or {}))  # unknown code
        hosted = {s.name for s in p.services if s.kind == "hosted"}
        assert {svc for e in p.pt_endpoints for svc in e.served_by} <= hosted  # PT is served via hosted services
        assert any(pr.shared_cost_share > 0 for pr in p.projects)
        assert any(not pr.has_project_cost for pr in p.projects)
        assert sum(pr.customer_facing for pr in p.projects) in (1, 2)
        assert all(pr.launch_period >= "2024-10" for pr in p.projects)


def test_structure_is_identical_across_industries():
    def shape(p):
        return ([(pr.launch_period, pr.customer_facing, tuple(sorted(pr.bu_shares)), pr.business_line,
                  pr.has_project_cost, pr.shared_cost_share > 0) for pr in p.projects],
                [(s.kind, s.tag_bu, s.tag_line, s.tag_project is None, len(s.request_tag_mix or {}))
                 for s in p.services],
                [(e.tag_bu, e.tag_project is None, len(e.served_by)) for e in p.pt_endpoints])
    ref = shape(PROFILES["consumer"])
    assert all(shape(PROFILES[i]) == ref for i in INDUSTRIES)


def test_capmarkets_projects_are_desks_and_dont_shadow_business_lines():
    lines = {v.lower() for v in profile("capmarkets")["business_line"].values()}
    for pr in PROFILES["capmarkets"].projects:
        assert pr.code.startswith("DSK-")
        assert pr.name.lower() not in lines


def test_scale_targets_match_spec():
    want = {"consumer": 0.0015, "energy": 0.0015, "fsi": 0.0025, "capmarkets": 0.003, "software": 0.005}
    for ind, pct in want.items():
        s = PROFILES[ind].scale
        assert s.token_pct_revenue == pct
        assert 0.20 <= s.pt_share <= 0.35
        assert 0.10 <= s.no_project_share <= 0.25
        assert 1.0 <= s.other_spend_multiple <= 2.0
        assert 1.0 <= s.rotu_band[0] < s.rotu_band[1] <= 3.0
        assert 0.70 <= s.revenue_uplift_share <= 0.85           # Task 0 decision, revised 20 Oct
    assert PROFILES["software"].scale.rotu_band[1] < 3.0        # stays under the 7% opex cap


def test_ids_are_stable_and_shares_valid():
    for p in PROFILES.values():
        for pr in p.projects:
            assert set(pr.bu_shares) <= BUS
            assert abs(sum(pr.bu_shares.values()) - 1) < 1e-9
            assert pr.business_line in LINES                     # baseline names; relabelled at write time
        for s in p.services:
            assert s.kind in ("hosted", "external")
            assert s.weight > 0
            if s.request_tag_mix:
                assert abs(sum(s.request_tag_mix.values()) - 1) < 1e-9
                for bu, line, _ in s.request_tag_mix:
                    assert bu is None or bu in BUS
                    assert line is None or line in LINES
        assert abs(sum(e.capacity_share for e in p.pt_endpoints) - 1) < 1e-9


def test_project_codes_unique_per_industry():
    for p in PROFILES.values():
        codes = [pr.code for pr in p.projects]
        assert len(codes) == len(set(codes))
        names = [s.name for s in p.services] + [e.endpoint_id for e in p.pt_endpoints]
        assert len(names) == len(set(names))


def test_every_model_is_available_and_billed_as_it_is_served():
    for p in PROFILES.values():
        for s in p.services:
            m = MODELS[s.model]
            assert m.kind == s.kind, s.name
            assert s.model not in RETIRED, s.name
            if m.kind == "hosted":
                assert s.model in AVAILABLE_PPT, s.name          # us-east-1 pay-per-token, as checked
                assert m.sku, s.name
            else:
                assert m.sku is None and not s.model.startswith("databricks-"), s.name


def test_a_pt_endpoint_serves_one_model_of_a_pt_family():
    for p in PROFILES.values():
        services = {s.name: s for s in p.services}
        for e in p.pt_endpoints:
            models = {services[name].model for name in e.served_by}
            assert len(models) == 1, e.endpoint_id
            assert MODELS[models.pop()].pt_family in PT_FAMILIES, e.endpoint_id


def test_the_mix_covers_every_major_maker_and_both_channels():
    for p in PROFILES.values():
        used = [MODELS[s.model] for s in p.services]
        assert {"openai", "anthropic", "google", "meta", "xai"} <= {m.maker for m in used}
        assert {"deepseek", "moonshot"} <= {m.maker for m in used}                  # Chinese makers
        assert any(m.pt_family for m in used if m.kind == "hosted")                # open weights on Databricks
        for maker in ("openai", "anthropic", "google"):
            assert {m.kind for m in used if m.maker == maker} == {"hosted", "external"}, maker


def test_service_weights_still_sum_to_one():
    assert abs(sum(slot[6] for slot in _SERVICE_SLOTS) - 1) < 1e-9


def test_each_industry_splits_a_workload_its_own_way_and_keeps_its_weight():
    from ai_roi.demo.profiles import _WORKLOAD_SPLIT
    template = {slot[0]: slot for slot in _SERVICE_SLOTS}
    for industry, split in _WORKLOAD_SPLIT.items():
        weights = {s.name.rsplit(".", 1)[1]: s.weight for s in PROFILES[industry].services}
        assert abs(sum(weights.values()) - 1) < 1e-9, industry
        for a, b in (("code_assist", "code_assist_fast"), ("copilot", "copilot_research")):
            assert template[a][3:6] == template[b][3:6] and template[a][7] is template[b][7]   # one workload's tags
            assert abs(weights[a] + weights[b] - template[a][6] - template[b][6]) < 1e-9, (industry, a)
    premium = {i: _WORKLOAD_SPLIT[i]["code_assist"] + _WORKLOAD_SPLIT[i]["copilot_research"] for i in _WORKLOAD_SPLIT}
    assert len(set(premium.values())) == len(premium)              # no two industries share a premium weight
