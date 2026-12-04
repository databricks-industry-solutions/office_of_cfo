"""Synthetic system tables + truth ledger: contract, dollars tie, scale bands, cut-off, determinism."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

DATA_GENERATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA_GENERATION))

from ai_roi.demo.catalogue import MODELS  # noqa: E402
from ai_roi.demo.gl import annual_revenue, gl_aggregates_from_parquet  # noqa: E402
from ai_roi.demo.profiles import PROFILES  # noqa: E402
from ai_roi.demo.system_tables import CLOSE_MONTH, OPEN_PERIOD, build_system_tables  # noqa: E402
from ai_roi.schemas import AI_ROI_TABLES, SYSTEM_TABLES  # noqa: E402
from industry_profiles import INDUSTRIES, profile  # noqa: E402

GL = gl_aggregates_from_parquet()


@pytest.fixture(scope="module")
def tables():
    return {ind: build_system_tables(ind, GL) for ind in INDUSTRIES}


def _price(t: dict[str, pd.DataFrame]) -> float:
    """Independent pricing: billing x list_prices validity window, plus external USD."""
    bu, lp = t["sys_billing_usage"], t["sys_list_prices"]
    total = 0.0
    for sku, rows in bu.groupby("sku_name"):
        prices = lp[lp.sku_name == sku].sort_values("price_start_time")
        for _, p in prices.iterrows():
            end = p.price_end_time if pd.notna(p.price_end_time) else pd.Timestamp.max.tz_localize("UTC")
            win = rows[(rows.usage_start_time >= p.price_start_time) & (rows.usage_start_time < end)]
            total += float(win.usage_quantity.astype(float).sum()) * float(p.pricing["effective_list"]["default"])
    return total + float(t["sys_external_model_spend"].usage_quantity.astype(float).sum())


def test_contract_matches_pinned_schemas(tables):
    t = tables["software"]
    for name, cols in SYSTEM_TABLES.items():
        assert list(t[f"sys_{name}"].columns) == [c.name for c in cols]
    assert list(t["ai_roi_truth_ledger"].columns) == [c.name for c in AI_ROI_TABLES["ai_roi_truth_ledger"]]


def test_dollars_tie_to_truth_ledger(tables):
    for ind, t in tables.items():
        tl = t["ai_roi_truth_ledger"]
        assert abs(_price(t) - float(tl.amount_usd.sum())) <= 0.005 * len(tl) + 0.01, ind


def test_price_change_and_corrections_present(tables):
    t = tables["consumer"]
    assert t["sys_list_prices"].groupby("sku_name").size().max() >= 2
    corr = t["sys_billing_usage"][t["sys_billing_usage"].record_type != "ORIGINAL"]
    assert set(corr.record_type) == {"RETRACTION", "RESTATEMENT"}
    assert (corr.usage_date.astype(str).str[:7] == "2026-02").all()
    assert (corr.ingestion_date.astype(str).str[:7] == CLOSE_MONTH).all()      # during the open period's close


def test_cut_off_lands_in_open_period(tables):
    tl = tables["fsi"]["ai_roi_truth_ledger"]
    late = tl[tl.usage_period != tl.period]
    assert len(late) and set(late.period) == {OPEN_PERIOD} and set(late.usage_period) == {"2026-02"}


def test_scale_and_buckets(tables):
    rev = annual_revenue(GL, OPEN_PERIOD)
    for ind, t in tables.items():
        tl = t["ai_roi_truth_ledger"]
        amt = tl.amount_usd.astype(float)
        run_rate = float(amt[tl.period.between("2026-04", "2026-06")].sum()) * 4
        target = PROFILES[ind].scale.token_pct_revenue * rev
        assert abs(run_rate / target - 1) <= 0.25, ind
        no_proj = float(amt[~tl.project_assigned].sum() / amt.sum())
        assert 0.10 <= no_proj <= 0.25, (ind, no_proj)
        ytd = tl.period >= "2026-01"
        pt = float(amt[ytd & (tl.source == "pt")].sum() / amt[ytd].sum())   # same denominator
        assert 0.20 <= pt <= 0.35, (ind, pt)
        cf = float(amt[ytd & (tl.account_code == "50000")].sum() / amt[ytd].sum())
        assert abs(cf - PROFILES[ind].scale.customer_facing_share) <= 0.08, (ind, cf)


def test_history_is_the_gl_s_and_projects_keep_a_baseline_inside_it(tables):
    gl_first = min(GL.period)
    for ind, t in tables.items():
        tl = t["ai_roi_truth_ledger"]
        assert min(tl.period) == gl_first == "2024-07", ind          # the rest of the app's first month
        early = tl[tl.period < "2024-10"]
        assert len(early) and not early.project_assigned.any(), ind  # experimentation only, no project
        amt = tl.amount_usd.astype(float)
        assert float(amt[tl.period < "2024-10"].sum()) < 0.02 * float(amt.sum()), ind   # and small
        first_project = min(pr.launch_period for pr in PROFILES[ind].projects)
        assert first_project >= "2024-10", ind                         # baseline Jul-Sep 2024 is in the GL


def test_every_attribution_path_reaches_the_ledger(tables):
    for ind, t in tables.items():
        tl = t["ai_roi_truth_ledger"]
        assert {"service_tag", "request_share", "unassigned"} <= set(tl.method), ind
        assert {"hosted", "external", "pt"} == set(tl.source), ind
        assert (tl[~tl.bu_assigned].business_unit_id == "BU-900").all()
        assert tl[~tl.project_assigned].project_code.isna().all()
        assert tl[tl.project_assigned].project_code.notna().all()
        codes = {p.code for p in PROFILES[ind].projects}
        assert set(tl.project_code.dropna()) <= codes                     # unknown codes -> no project


def test_every_row_names_its_model_and_maker(tables):
    for ind, t in tables.items():
        tl = t["ai_roi_truth_ledger"]
        no_model = tl[tl.model.isna()]
        assert (no_model.source == "pt").all() and no_model.tokens.isna().all(), ind   # only PT with no traffic
        named = tl[tl.model.notna()]
        assert (named.provider == named.model.map(lambda m: MODELS[m].maker)).all(), ind
        assert (named.source == "external").eq(named.model.map(lambda m: MODELS[m].kind) == "external").all(), ind


def test_external_spend_carries_the_gateway_s_tokens(tables):
    for ind, t in tables.items():
        tl, req = t["ai_roi_truth_ledger"], t["sys_ai_gateway_usage"]
        ext = tl[tl.source == "external"]
        # 1% of requests fail and carry no tokens; a small row whose every request failed has none: by spend, rare
        no_tokens = ext[ext.tokens.isna()].amount_usd.astype(float).sum()
        assert no_tokens < 0.01 * ext.amount_usd.astype(float).sum(), ind
        sent = req[req.destination_type == "EXTERNAL_FOUNDATION_MODEL"].total_tokens.sum()
        assert int(ext.tokens.sum()) == int(sent), ind


def _tier_mix(tl: pd.DataFrame) -> tuple[dict, dict]:
    """Shares of token spend and of pay-per-token tokens by tier, at the default price bands."""
    tl = tl[tl.period <= OPEN_PERIOD].assign(amount=lambda d: d.amount_usd.astype(float))
    ppt = tl[tl.source.isin(["hosted", "external"]) & tl.tokens.notna()]
    agg = ppt.groupby("model").agg(a=("amount", "sum"), t=("tokens", "sum"))
    rate = {m: r.a / float(r.t) * 1e6 for m, r in agg.iterrows()}

    def tier(m):
        r = rate.get(m)
        return "unknown" if r is None else "economy" if r <= 2 else "premium" if r >= 10 else "mid"
    tl = tl.assign(tier=tl.model.map(tier))
    spend = (tl.groupby("tier").amount.sum() / tl.amount.sum()).to_dict()
    ppt = tl[tl.source.isin(["hosted", "external"])]
    tokens = (ppt.groupby("tier").tokens.sum().astype(float) / float(ppt.tokens.sum())).to_dict()
    return spend, tokens


def test_every_industry_has_the_three_tiers_and_premium_costs_far_more_than_its_tokens(tables):
    for ind, t in tables.items():
        spend, tokens = _tier_mix(t["ai_roi_truth_ledger"])
        assert set(spend) == {"economy", "mid", "premium"}, (ind, spend)
        assert 0.03 <= spend["premium"] <= 0.30, (ind, spend)
        assert spend["premium"] >= 8 * tokens["premium"], (ind, spend, tokens)       # ~10-15x in the demo
        assert tokens["economy"] > 0.8, (ind, tokens)


def test_business_lines_are_relabelled(tables):
    baseline = {"Products", "Services", "Shared Services"}
    for ind, t in tables.items():
        bl_map = profile(ind)["business_line"]
        assert set(t["ai_roi_truth_ledger"].business_line) <= {bl_map.get(b, b) for b in baseline}


def test_account_follows_customer_facing_flag(tables):
    for ind, t in tables.items():
        tl = t["ai_roi_truth_ledger"]
        cf = {p.code for p in PROFILES[ind].projects if p.customer_facing}
        assert (tl[tl.project_code.isin(cf)].account_code == "50000").all()
        assert (tl[~tl.project_code.isin(cf)].account_code == "67000").all()


def test_pt_rows_look_like_real_billing(tables):
    bu = tables["software"]["sys_billing_usage"]
    pt = bu[bu.product_features.map(lambda f: (f.get("model_serving") or {}).get("offering_type")
                                    == "PROVISIONED_THROUGHPUT")]
    assert len(pt)
    assert pt.usage_metadata.map(lambda m: bool(m.get("endpoint_id"))
                                 and not (m.get("ai_gateway") or {}).get("endpoint_name")).all()
    assert (pt.usage_type == "COMPUTE_TIME").all()
    hosted = bu[bu.usage_metadata.map(lambda m: bool((m.get("ai_gateway") or {}).get("endpoint_name")))]
    assert len(hosted) and (hosted.usage_type == "TOKEN").all()


def test_request_volume_and_shared_pt_traffic(tables):
    for ind, t in tables.items():
        req = t["sys_ai_gateway_usage"]
        assert 50_000 <= len(req) <= 150_000, (ind, len(req))
        shared = [e.endpoint_id for e in PROFILES[ind].pt_endpoints if e.tag_bu is None]
        assert req.destination_name.isin(shared).any()


def test_negative_cells_exist_for_flip_test(tables):
    tl = tables["fsi"]["ai_roi_truth_ledger"]
    cells = tl.groupby(["period", "business_unit_id", "business_line", "account_code"]).amount_usd.sum()
    assert (cells.astype(float) < 0).any()     # retraction-dominated cell in the open period


def test_identical_contract_across_industries(tables):
    ref = {k: v.dtypes.to_dict() for k, v in tables["consumer"].items()}
    for ind, t in tables.items():
        assert {k: v.dtypes.to_dict() for k, v in t.items()} == ref, ind


def test_deterministic():
    a = build_system_tables("energy", GL, cache=False)
    b = build_system_tables("energy", GL, cache=False)
    for k in a:
        pd.testing.assert_frame_equal(a[k], b[k])


def test_frames_convert_with_the_writer(tables):
    from ai_roi.writer import to_arrow
    for name, df in tables["capmarkets"].items():
        assert to_arrow(name, df).num_rows == len(df)
