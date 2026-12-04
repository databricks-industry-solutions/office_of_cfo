"""Benefits ledger: types, measured-change checks, no double counting, validation, scale."""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

import pandas as pd
import pytest

DATA_GENERATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA_GENERATION))

from ai_roi.demo import benefits as B  # noqa: E402
from ai_roi.demo.gl import gl_aggregates_from_parquet  # noqa: E402
from ai_roi.demo.profiles import PROFILES  # noqa: E402
from ai_roi.demo.registers import HORIZON  # noqa: E402
from ai_roi.demo.system_tables import OPEN_PERIOD, build_system_tables  # noqa: E402
from ai_roi.schemas import AI_ROI_TABLES  # noqa: E402
from industry_profiles import INDUSTRIES, profile  # noqa: E402

GL = gl_aggregates_from_parquet()
TTM = ("2025-07", OPEN_PERIOD)
TYPES = {"revenue_uplift", "cost_reduction", "losses_avoided", "productivity"}
SUBTYPES = {"headcount_reduction", "hiring_savings", "time_saved"}


@pytest.fixture(scope="module")
def built():
    out = {}
    for ind in INDUSTRIES:
        tl = build_system_tables(ind, GL)["ai_roi_truth_ledger"]
        b = B.build_benefits(ind, GL, tl)
        out[ind] = (b.assign(benefit_amount=b.benefit_amount.astype(float)), tl,
                    B._Builder(ind, GL, tl, profile(ind)["business_line"]))
    return out


def _counted(b: pd.DataFrame) -> pd.DataFrame:
    """What the headline counts: realised, not rejected, not flagged, of a counting type."""
    r = b[(b.scenario == "realised") & (b.validation_status != "rejected") & ~b.flagged]
    return r[[B.counts(t, s) for t, s in zip(r.benefit_type, r.benefit_subtype)]]


def _ttm(df):
    return df[df.period.between(*TTM)]


def test_contract(built):
    b, _, _ = built["software"]
    assert list(b.columns) == [c.name for c in AI_ROI_TABLES["ai_roi_benefits"]]


def test_measured_reduction_reads_only_the_gl():
    params = list(inspect.signature(B.measured_reduction).parameters)
    assert params == ["gl_agg", "account", "bu", "period", "baseline_quarter"]
    assert "project_cost" not in inspect.getsource(B.measured_reduction)
    s = GL[(GL.account_code == "67000") & (GL.business_unit_id == "BU-200")].groupby("period").amount.sum()
    q = ("2024-07", "2024-08", "2024-09")
    want = max(0.0, s[list(q)].mean() - s["2026-03"])
    assert abs(float(B.measured_reduction(GL, "67000", "BU-200", "2026-03", q)) - want) < 0.01


def test_one_type_evidence_project_bu_per_entry(built):
    for ind, (b, _, _) in built.items():
        assert set(b.benefit_type) <= TYPES and "cost_avoidance" not in set(b.benefit_type), ind
        assert b[["benefit_type", "evidence_level", "project_code", "business_unit_id",
                  "business_line", "scenario"]].notna().all().all()
        assert set(b.project_code) <= {p.code for p in PROFILES[ind].projects}
        assert set(b.evidence_level[b.scenario == "plan"]) == {"plan"}
        assert set(b.evidence_level[b.scenario == "realised"]) <= {"metered", "attested", "modelled"}


def test_subtypes_and_productivity_rules(built):
    for ind, (b, _, _) in built.items():
        prod = b.benefit_type == "productivity"
        assert b[prod].benefit_subtype.isin(SUBTYPES).all() and b[~prod].benefit_subtype.isna().all(), ind
        ts = b[b.benefit_subtype == "time_saved"]
        assert (ts.benefit_amount == 0).all() and (ts.hours > 0).all()
        assert not ((b.benefit_subtype == "hiring_savings") & (b.evidence_level == "metered")).any()
        assert set(b.affected_account[b.benefit_type == "cost_reduction"]) <= {"67000", "63000", "62000"}
        assert not b[b.benefit_type == "cost_reduction"].affected_account.isin(["60000", "66000"]).any()
        fte = b[b.benefit_subtype.isin(B.COUNTED_SUBTYPES)]
        loaded = PROFILES[ind].scale.loaded_cost_fte / 12
        assert ((fte.fte.astype(float) * loaded - fte.benefit_amount).abs() < 0.01).all()


def test_reductions_within_baseline_and_measured(built):
    """Cost and headcount reduction share one check per account x BU x period."""
    for ind, (b, _, builder) in built.items():
        red = b[(b.scenario == "realised") & b.affected_account.notna()]
        fte_rounding = 0.005 * PROFILES[ind].scale.loaded_cost_fte / 12       # fte is kept to 2 decimals
        for (acct, bu, period), g in red.groupby(["affected_account", "business_unit_id", "period"]):
            q = builder.cell_quarter(acct, bu)
            baseline = builder.gl.baseline(acct, bu, q)
            measured = float(B.measured_reduction(GL, acct, bu, period, q))
            assert g.benefit_amount.sum() <= baseline + 0.01, (ind, acct, bu, period)
            bounded = g[~g.flagged]
            assert bounded.benefit_amount.sum() <= B.CLAIM_OF_MEASURED * measured \
                + fte_rounding * len(bounded) + 0.01, (ind, acct, bu, period)
            assert (g.baseline_amount.astype(float) - baseline).abs().max() < 0.01


def test_uplift_within_measured_revenue_increase(built):
    gl_floor = B._shift(min(GL.period), 3)
    for ind, (b, tl, builder) in built.items():
        up = b[(b.scenario == "realised") & (b.benefit_type == "revenue_uplift") & ~b.flagged]
        for (bu, period), g in up.groupby(["business_unit_id", "period"]):
            # independent of the builder: the quarter before the BU's first project spend, inside the GL
            first = tl[tl.project_code.notna() & (tl.business_unit_id == bu)].period.min()
            q = B.baseline_quarter(max(first, gl_floor))
            assert q[0] >= min(GL.period), (ind, bu, q)
            assert g.revenue_amount.astype(float).sum() <= \
                B.UPLIFT_OF_MEASURED * builder.gl.revenue_increase(bu, period, q) + 0.01 * len(g), (ind, bu, period)


def test_uplift_only_where_the_bu_line_has_revenue(built):
    rev = GL[GL.account_code.isin(["40000", "41000"])].groupby(["business_unit_id", "business_line"]).amount.sum()
    for ind, (b, _, _) in built.items():
        bl = profile(ind)["business_line"]
        has = {(bu, bl.get(line, line)) for (bu, line), a in rev.items() if a < 0}
        up = b[b.benefit_type == "revenue_uplift"]
        assert set(zip(up.business_unit_id, up.business_line)) <= has, ind
        assert ((up.revenue_amount.astype(float) * up.margin_rate.astype(float)
                 - up.benefit_amount).abs() < 0.02 * up.benefit_amount.abs() + 0.05).all()
        assert up.margin_rate.astype(float).between(0.05, 0.95).all()


def test_exactly_one_flagged_claim(built):
    for ind, (b, _, builder) in built.items():
        f = b[b.flagged]
        assert len(f) == 1 and f.iloc[0].benefit_type == "cost_reduction", ind
        assert f.iloc[0].evidence_level == "attested"               # the meter doesn't support it
        assert f.iloc[0].flag_reason == "exceeds measured change" and b[~b.flagged].flag_reason.isna().all()
        r = f.iloc[0]
        q = builder.cell_quarter(r.affected_account, r.business_unit_id)
        cell = b[(b.scenario == "realised") & (b.affected_account == r.affected_account)
                 & (b.business_unit_id == r.business_unit_id) & (b.period == r.period)]
        assert cell.benefit_amount.sum() > float(B.measured_reduction(GL, r.affected_account, r.business_unit_id,
                                                                      r.period, q))


def test_validation(built):
    for ind, (b, _, _) in built.items():
        plan, real = b[b.scenario == "plan"], b[b.scenario == "realised"]
        cols = ["validation_status", "validated_by", "validated_at", "validation_note"]
        assert plan[cols].isna().all().all(), ind
        assert real.validation_status.isin(["pending", "validated", "rejected"]).all()
        assert (real.validation_status == "rejected").sum() == 1
        done = real[real.validation_status.isin(["validated", "rejected"])]
        assert done.validated_by.notna().all() and done.validated_at.notna().all()
        assert (real[real.validation_status == "rejected"].period < OPEN_PERIOD).all()
        assert set(real[real.period < OPEN_PERIOD].validation_status) <= {"validated", "rejected", "pending"}
        # closed months are reviewed (the flagged claim waits); the month in close is partly approved
        assert set(real[(real.period < OPEN_PERIOD) & ~real.flagged].validation_status) <= {"validated", "rejected"}
        assert set(real[real.period == OPEN_PERIOD].validation_status) == {"validated", "pending"}, ind
        assert (real[real.flagged].validation_status == "pending").all()
        assert real[real.validation_status == "rejected"].validation_note.notna().all()


def test_benefit_id_unique_and_stable(built):
    b, tl, _ = built["energy"]
    assert b.benefit_id.is_unique
    again = B.build_benefits("energy", GL, tl)
    assert list(again.benefit_id) == list(b.benefit_id)
    assert b.benefit_id.str.startswith("energy-").all()
    # derived from each claim's own natural key: no claim's id depends on another claim
    assert list(b.benefit_id) == [B.benefit_id("energy", r) for r in b.itertuples(index=False)]
    assert b.benefit_id.str.contains("-realised-|-plan-").all()


def test_plan_through_horizon_realised_through_open_period(built):
    for ind, (b, _, _) in built.items():
        assert b[b.scenario == "plan"].period.max() == HORIZON
        assert b[b.scenario == "realised"].period.max() == OPEN_PERIOD
        launch = {p.code: p.launch_period for p in PROFILES[ind].projects}
        assert (b.period > b.project_code.map(launch)).all()


def test_mix_and_evidence_split(built):
    for ind, (b, _, _) in built.items():
        c = _ttm(_counted(b))
        total = c.benefit_amount.sum()
        uplift = c[c.benefit_type == "revenue_uplift"].benefit_amount.sum() / total
        prod = c[c.benefit_type == "productivity"].benefit_amount.sum() / total
        assert 0.70 <= uplift <= 0.87, (ind, uplift)        # 81-85% as seeded (claims the GL cannot support are dropped)
        assert 0.05 <= prod <= 0.20, (ind, prod)
        ev = c.groupby("evidence_level").benefit_amount.sum() / total
        assert 0.35 <= ev["metered"] <= 0.60 and 0.25 <= ev["attested"] <= 0.45 and 0.10 <= ev["modelled"] <= 0.25


def test_group_return_on_tokens_used_in_band(built):
    for ind, (b, tl, _) in built.items():
        close = [p for p in B.CLOSE_QUARTER]
        benefits = _counted(b)[lambda d: d.period.isin(close)].benefit_amount.sum()
        spend = tl[tl.period.isin(close)].amount_usd.astype(float).sum()
        lo, hi = PROFILES[ind].scale.rotu_band
        assert lo <= benefits / spend - 1 <= hi, (ind, benefits / spend - 1)


def test_sanity_caps(built):
    ttm_gl = GL[GL.period.between(*TTM)]
    opex = ttm_gl[ttm_gl.account_code.str.startswith("6")].amount.sum()
    salaries = ttm_gl[ttm_gl.account_code == "60000"].amount.sum()
    for ind, (b, _, _) in built.items():
        c = _ttm(_counted(b))
        assert c.benefit_amount.sum() <= 0.07 * opex, ind
        assert c[c.benefit_subtype.isin(B.COUNTED_SUBTYPES)].benefit_amount.sum() <= 0.03 * salaries, ind


def test_losses_avoided_only_where_the_profile_has_them(built):
    for ind, (b, _, _) in built.items():
        has = PROFILES[ind].scale.losses_avoided_share > 0
        assert (b.benefit_type == "losses_avoided").any() == has, ind


def test_frames_convert_with_the_writer(built):
    from ai_roi.writer import to_arrow
    b, _, _ = built["fsi"]
    assert to_arrow("ai_roi_benefits", b).num_rows == len(b)


def test_claims_the_gl_cannot_support_are_not_re_typed(built):
    """Each stream books only its own type: no hiring savings or uplift from a capped reduction."""
    for ind, (b, _, _) in built.items():
        real = b[b.scenario == "realised"]
        for pr in PROFILES[ind].projects:
            kinds = {(s.benefit_type, s.subtype) for s in pr.streams}
            mine = real[real.project_code == pr.code]
            got = {(t, None if pd.isna(st) else st) for t, st in zip(mine.benefit_type, mine.benefit_subtype)}
            assert got <= kinds, (ind, pr.code, got - kinds)


def test_every_business_line_is_the_industrys_relabelled_one(built):
    baseline = {"Products", "Services", "Shared Services"}
    for ind, (b, _, _) in built.items():
        bl = profile(ind)["business_line"]
        assert set(b.business_line) <= {bl.get(x, x) for x in baseline}, (ind, set(b.business_line))


def test_uplift_margin_is_the_industry_contribution_margin(built):
    for ind, (b, _, _) in built.items():
        up = b[(b.benefit_type == "revenue_uplift") & b.margin_rate.notna()]
        rates = up.margin_rate.astype(float)
        assert rates.max() <= PROFILES[ind].scale.uplift_margin_rate + 1e-6, ind
    rates = {ind: PROFILES[ind].scale.uplift_margin_rate for ind in built}
    assert rates["energy"] < rates["consumer"] < rates["software"]          # not one gross margin everywhere


def test_the_story_differs_by_industry(built):
    flagged = {ind: tuple(b[b.flagged].iloc[0][["project_code", "business_unit_id", "affected_account"]])
               for ind, (b, _, _) in built.items()}
    assert len({(p[-2:], bu, acct) for p, bu, acct in flagged.values()}) >= 4, flagged
    low = {ind: min((pr for pr in PROFILES[ind].projects), key=lambda pr: pr.realisation).code[-2:]
           for ind in built}
    assert len(set(low.values())) >= 4, low                              # a different struggling project
    for ind, (b, _, _) in built.items():
        rejected = b[b.validation_status == "rejected"].benefit_amount
        assert len(rejected) == 1 and rejected.iloc[0] > 100, (ind, rejected.tolist())

