"""AI ROI engine: Needs attention, per tab (the rules of ``aiRoiAttention.ts``, on the parameters' lines)."""
from __future__ import annotations

import dataclasses
import pathlib
import sys

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine import attention as A  # noqa: E402
from server.ai_roi_engine.basis import Basis  # noqa: E402
from server.ai_roi_engine.params import Params  # noqa: E402

B = Basis(Params(), "2026-06")
B0 = Basis(dataclasses.replace(Params(), attention_min_usd=0), "2026-06")   # no floor: small figures list


def _summary(net=100.0, realised=900.0, planned=1000.0, flagged=0.0, pending=0.0, pending_latest=0.0, cov=0.9,
             spend=500.0):
    return {"net_ai_return": {"value": net}, "token_spend": {"value": spend},
            "benefits": {"realised": realised, "planned": planned, "flagged": flagged, "pending": pending,
                         "pending_latest": pending_latest},
            "context": {"project_cost_coverage": {"value": cov}}}


def _texts(items):
    return [(i["kind"], i["tone"], i["text"]) for i in items]


def test_a_healthy_headline_needs_no_attention():
    assert A.summary(_summary(), B) == []


def test_the_headline_lists_what_is_wrong_bad_first_then_by_money():
    out = A.summary(_summary(net=-20_000, realised=400_000, planned=1_000_000, flagged=5_000, pending=30_000,
                             pending_latest=10_000, cov=0.4, spend=250_000), B)
    assert _texts(out) == [
        ("benefits_short", "bad", "Approved benefits are 40% of plan, $600K short"),
        ("cost_coverage", "bad", "Only 40% of token spend belongs to projects with their cost recorded, so net AI "
                                 "return shows n/a"),
        ("net_negative", "bad", "Net AI return is negative: −$20K"),
        ("pending", "warn", "$30K of claims are waiting for finance's review and not counted, $20K of them from "
                            "closed months"),
        ("flagged", "warn", "$5.0K of flagged claims are left out until finance resolves them")]
    assert [i["target"] for i in out][:2] == ["ai-roi-benefits", "ai-roi-net"] and out[0]["amount"] == 600_000


def test_the_lines_are_the_parameters():
    p = dataclasses.replace(B.params, on_track_min_plan_ratio=0.95, coverage_threshold=0.3)
    b = dataclasses.replace(B, params=p)
    assert _texts(A.summary(_summary(cov=0.4), b)) == [
        ("benefits_short", "warn", "Approved benefits are 90% of plan, $100 short")]


def _project(name, phase="run", quadrant=None, flags=(), plan=0.0, benefits=0.0, spend=50.0, status="on_track",
             attainment=0.5, forward=40_000.0):
    return {"project_name": name, "phase": phase, "status": status, "reason": "",
            "position": {"quadrant": quadrant, "attainment": attainment}, "forward": {"ai_spend": forward}, "flags": [{"kind": k, "label": label, "severity": sev}
                                                           for k, label, sev in flags],
            "ytd_plan": plan, "ytd_benefits": benefits, "ai_spend": spend}


NET = ("net_negative", "Net return negative, last 3 mo", "bad")
BEHIND = ("behind_plan", "Behind plan: 40% YTD", "bad")


def test_the_portfolio_card_s_review_projects_and_red_caveats_one_line_each():
    out = A.portfolio([
        _project("Support Bot", quadrant="review", flags=[NET, ("modelled", "Mostly modelled: 10%", "warn")],
                 plan=1000.0, benefits=400.0, spend=2000.0),
        _project("Copilot", quadrant="watch", flags=[BEHIND], plan=5000.0, benefits=2000.0),
        _project("Pricing", quadrant="review", spend=700.0),
        _project("Fine", quadrant="scale", flags=[("behind_plan", "Behind plan: 70% YTD", "warn")], status="watch")])
    assert _texts(out) == [("project_flag", "bad", "Copilot: Behind plan: 40% YTD"),
                           ("project_review", "bad", "Support Bot: Review, 50% of target on $40K forecast AI spend; "
                                                     "Net return negative, last 3 mo"),
                           ("project_review", "bad", "Pricing: Review, 50% of target on $40K forecast AI spend")]
    assert [i["amount"] for i in out] == [3000.0, 2000.0, 700.0]          # the shortfall, or the AI spend


def test_projects_ramping_up_too_early_or_in_build_are_never_listed():
    assert A.portfolio([_project("Ramp", phase="ramp_up", quadrant="review", flags=[BEHIND], status="at_risk"),
                        _project("New", flags=[("too_early", "Too early to judge: live 1 month", "info")]),
                        _project("Build", phase="build", status="at_risk")]) == []


def _spend(fy=(100, 100), token=(100, 100), by_project=(), excess=None, code=0.9, cost=0.9, project="all"):
    return {"selection": {"project": project},
            "full_year": {"all_in": {"actual": fy[0], "plan": fy[1]}, "token_spend": fy[0], "token_budget": fy[1]},
            "token_spend": {"value": token[0], "budget": token[1]}, "by_project": list(by_project),
            "unallocated": None if excess is None else {"excess": excess},
            "coverage": {"project_code": {"token_spend": {"value": code}}, "project_cost": {"value": cost}}}


def test_one_overspend_line_the_full_year_first():
    out = A.spend(_spend(fy=(120_000, 100_000), token=(130, 100)), B)
    assert _texts(out) == [("fy_over", "bad", "Full-year AI spend is forecast $20K (20%) over plan")]
    assert _texts(A.spend(_spend(token=(108, 100)), B)) == [
        ("token_over", "warn", "Token spend is $8 (8%) over budget so far")]
    assert A.spend(_spend(token=(104, 100)), B) == []                   # within the Watch overrun


def test_projects_and_buckets_over_plan_and_the_coverage_lines_carry_copy_placeholders():
    rows = [{"project_code": "UNALLOCATED", "project_name": "UNALLOCATED", "bucket": True, "total": 130, "plan": 100},
            {"project_code": "P1", "project_name": "Bot {beta}", "bucket": False, "total": 110, "plan": 100}]
    out = A.spend(_spend(by_project=rows, excess=40, code=0.7, cost=0.4, token=(1000, 1000)), B0)
    assert _texts(out) == [
        ("cost_coverage", "bad", "Project cost is recorded for only 40% of token spend"),
        ("project_over", "bad", "{bucket.UNALLOCATED} is $30 (30%) over plan"),
        ("untagged", "warn", "30% of token spend carries no {group} code"),
        ("project_over", "warn", "Bot {beta} is $10 (10%) over plan")]           # unallocated: listed once
    assert "tag them with an entity" in out[1]["next"] and "Ask the owner" in out[3]["next"]   # a bucket has no owner
    near = [{**rows[0], "total": 104}]                                  # within the Watch overrun of its plan
    assert _texts(A.spend(_spend(by_project=near, excess=40), B0)) == [
        ("unallocated_over", "warn", "{bucket.UNALLOCATED} is $40 above what the budget allows")]
    one = A.spend(_spend(by_project=rows, excess=40, code=0.7, cost=0.4, project="P1"), B)
    assert one == []                                                    # the programme's lines need the programme


def _benefits(types=(), projects=(), flagged=(), pending=0.0, modelled=0.0, project="all"):
    return {"selection": {"project": project}, "by_type": list(types), "by_project": list(projects),
            "flagged": list(flagged), "validation": {"pending": pending}, "by_evidence": {"modelled": modelled}}


def test_benefits_shortfalls_by_type_and_project_and_the_review_shares():
    out = A.benefits(_benefits(
        types=[{"key": "cost_savings", "realised": 700.0, "planned": 1000.0},
               {"key": "revenue_uplift", "realised": 300.0, "planned": 200.0}],
        projects=[{"key": "P1", "realised": 100.0, "planned": 400.0}],
        flagged=[{"benefit_amount": 50.0}, {"benefit_amount": 25.0}], pending=300.0, modelled=600.0),
        {"P1": "Bot"}, B0)
    assert _texts(out) == [
        ("project_short", "bad", "Bot is 25% of plan, $300 short"),
        ("modelled", "warn", "60% of approved benefits are model estimates"),
        ("type_short", "warn", "{benefit_type.cost_savings} is 70% of plan, $300 short"),
        ("pending", "warn", "Claims worth 30% of approved benefits are still waiting for finance's review"),
        ("flagged", "warn", "$75 of flagged claims are left out until finance resolves them")]
    # each line names the row it is about (the panel highlights it) and what to do next
    assert {(i["kind"], i["key"]) for i in out} == {("project_short", "P1"), ("modelled", None),
                                                    ("type_short", "cost_savings"), ("pending", None), ("flagged", None)}
    assert all(i["next"] and "{" not in i["next"].replace("{groups}", "").replace("{group}", "") for i in out)


def test_every_kind_of_line_says_what_to_do():
    from server.ai_roi_engine.explain import ATTENTION, ATTENTION_NEXT
    kinds = {k for tab in ATTENTION.values() for k in tab} - {"over", "short", "total", "group", "project", "review",
                                                               "pending_backlog"}
    assert kinds | {"project_review", "project_flag", "benefits_short", "project_short", "type_short"} <= set(ATTENTION_NEXT)


def test_a_small_watch_line_for_one_project_or_type_waits_for_the_floor_an_at_risk_one_does_not():
    rows = [{"project_code": "P1", "project_name": "Small", "bucket": False, "total": 1_100, "plan": 1_000},   # watch
            {"project_code": "P2", "project_name": "Tiny", "bucket": False, "total": 1_300, "plan": 1_000},    # at risk
            {"project_code": "P3", "project_name": "Big", "bucket": False, "total": 33_000, "plan": 30_000}]   # watch
    assert [t for _, _, t in _texts(A.spend(_spend(by_project=rows), B))] == [
        "Tiny is $300 (30%) over plan", "Big is $3.0K (10%) over plan"]
    ben = A.benefits(_benefits(projects=[{"key": "P1", "realised": 700.0, "planned": 1000.0},
                                         {"key": "P2", "realised": 7000.0, "planned": 10000.0}]), {}, B)
    assert [t for _, _, t in _texts(ben)] == ["P2 is 70% of plan, $3.0K short"]
