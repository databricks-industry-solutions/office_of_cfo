"""AI ROI engine: money and shares in words, as the browser formats them (``fmtUsd`` / ``fmtShare``)."""
from __future__ import annotations

import dataclasses
import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi_engine.explain import fmt_share, fmt_usd  # noqa: E402

# the TypeScript functions' outputs for the same values (aiRoiFormat.ts's fmtUsd / fmtShare; aiRoiFormat.test.ts
# checks the browser's side against the same table)
USD = [
    (None, "—"),
    (0, "$0"),
    (0.4, "$0"),
    (0.5, "$1"),
    (-0.5, "−$1"),
    (-0.3, "−$0"),
    (2.5, "$3"),
    (999.4, "$999"),
    (999.5, "$1.0K"),
    (1234.5, "$1.2K"),
    (1250, "$1.3K"),
    (-4200, "−$4.2K"),
    (9949, "$9.9K"),
    (9950, "$10K"),
    (9999.4, "$10K"),
    (9999.5, "$10K"),
    (10000, "$10K"),
    (10499, "$10K"),
    (10500, "$11K"),
    (-10500, "−$11K"),
    (404321, "$404K"),
    (999499, "$999K"),
    (999500, "$1.0M"),
    (1050000, "$1.1M"),
    (1250000, "$1.3M"),
    (1350000, "$1.4M"),
    (-2450000, "−$2.5M"),
    (12345678.9, "$12.3M"),
    (1000000000, "$1000.0M"),
]
SHARE = [
    (None, "n/a"),
    (0, "0%"),
    (4e-05, "<0.01%"),
    (-4e-05, "−<0.01%"),
    (5e-05, "0.01%"),
    (0.001234, "0.12%"),
    (0.0025, "0.25%"),
    (0.00995, "1.00%"),
    (0.01, "1%"),
    (0.0125, "1%"),
    (0.025, "3%"),
    (0.125, "13%"),
    (0.135, "14%"),
    (0.5, "50%"),
    (0.994, "99%"),
    (0.995, "99.9%"),
    (0.9999, "99.9%"),
    (1, "100%"),
    (1.005, "100%"),
    (1.5, "150%"),
    (-0.025, "−2%"),
    (-0.125, "−12%"),
    (-0.0049, "−0.49%"),
    (2.345, "235%"),
    (0.0015, "0.15%"),
    (0.0045, "0.45%"),
    (0.70000001, "70%"),
]


@pytest.mark.parametrize("value,text", USD)
def test_money_reads_as_the_browser_writes_it(value, text):
    assert fmt_usd(value) == text


@pytest.mark.parametrize("value,text", SHARE)
def test_shares_read_as_the_browser_writes_them(value, text):
    assert fmt_share(value) == text


# --- the registry ---------------------------------------------------------------------------------------------------
import importlib  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
from dataclasses import fields  # noqa: E402

from server.ai_roi_engine import explain as X  # noqa: E402
from server.ai_roi_engine import measures as M  # noqa: E402
from server.ai_roi_engine.params import Params  # noqa: E402

REPO = _APP.parent
TS = json.loads((pathlib.Path(__file__).parent / "fixtures" / "ai_roi_ts_definitions.json").read_text())
PARAMS = {f.name for f in fields(Params)}
EXTRAS = {"close_day", "price_multipliers", "default_target", "unit_targets", "project_targets"}
DATA = {"data.open_period", "data.token_share"}


def _texts():
    for t in X.TERMS:
        yield t.id, t.title
        yield t.id, t.body
        if t.formula:
            yield t.id, t.formula
    for k, (label, title) in X.NA_REASONS.items():
        yield k, label
        yield k, title
    for s in X.METHOD:
        yield s["id"], s["title"]
        for para in (*s["paragraphs"], s.get("slot_lead", "")):
            yield s["id"], para
    for k, v in (*X.METHOD_HEAD.items(), *X.MIX_LABELS.items(), *X.MEASURE_TEXT.items()):
        yield k, v


def test_every_placeholder_is_a_parameter_a_known_value_or_known_copy():
    for where, text in _texts():
        params, copy = X.placeholders(text)
        for name, fmt in params:
            assert name in PARAMS | EXTRAS and fmt in X.FORMATS, (where, name, fmt)
        for c in copy:
            assert (c in X.COPY_KEYS or c in DATA or re.fullmatch(r"(bucket\.[A-Z_]+(\|lower)?|benefit_type\.\S+)", c)), \
                (where, c)


def test_each_term_names_real_parameters_reasons_functions_and_measures():
    assert len(X.TERMS) == len(X.TERM) == 66                     # 55 + the model mix's 10 + needs attention
    for t in X.TERMS:
        assert set(t.params) <= PARAMS and set(t.na) <= set(X.NA_REASONS), t.id
        if t.fn:
            module, name = t.fn.split(".")
            assert callable(getattr(importlib.import_module(f"server.ai_roi_engine.{module}"), name)), t.fn
        if t.metric_view:
            assert t.metric_view in M.MEASURES and t.metric_view in X.MEASURE_TEXT, t.id
    assert set(X.MEASURE_TEXT) == set(M.MEASURES)


def test_the_term_and_na_ids_are_the_browser_s():
    api = (REPO / "app/frontend/src/api.ts").read_text()
    union = lambda name: set(re.findall(r'"(\w+)"', re.search(rf"export type {name} =([^;]+);", api).group(1)))
    assert union("AiRoiTerm") == set(X.TERM)
    assert union("AiRoiNa") == set(X.NA_REASONS)
    engine = "".join(p.read_text() for p in (REPO / "app/server/ai_roi_engine").glob("*.py"))
    assert set(re.findall(r'na\("(\w+)"\)', engine)) <= set(X.NA_REASONS)


def test_at_the_defaults_the_texts_read_as_the_browser_wrote_them():
    d = X.render_definitions(Params())
    for industry, copy in TS["copy"].items():
        for k, want in TS["terms"][industry].items():
            assert {f: X.fill_copy(v, copy) for f, v in d["terms"][k].items()} == want, (industry, k)
    assert d["na_reasons"] == TS["na_reasons"]


def test_parameters_reach_the_words():
    p = dataclasses.replace(Params(), coverage_threshold=0.4, trend_base_months=4, rate_months=6,
                            build_watch_overrun=0.1, build_at_risk_overrun=0.2)
    d = X.render_definitions(p, close_day=7, price_multiplier={"hosted": 0.8, "pt": 1, "external": 1.25},
                             targets={"default_return": 2.0, "business_units": [{"name": "EMEA", "return": 4.0}],
                                      "projects": []})
    assert "n/a when less than 40% of the token spend" in d["terms"]["net_ai_return"]["body"]
    assert "last four closed months' trend for three months" in d["terms"]["fy_forecast"]["body"]
    assert d["na_reasons"]["low_project_cost_coverage"]["title"].startswith("Less than 40% of the token spend")
    method = {s["id"]: s for s in d["method"]["sections"]}
    assert method["token_spend"]["paragraphs"][0].endswith("with your negotiated multipliers (hosted 0.8, external 1.25).")
    assert "day 7 of the next month" in method["token_spend"]["paragraphs"][1]
    assert method["status"]["paragraphs"][0] == "Build: spend to date over plan by more than 10% is Watch, by more than 20% At risk."
    assert method["targets"]["paragraphs"][0] == "Set as a return on token spend, like the headline: +200% unless an entity sets its own (EMEA +400%)."
    zero = X.render_definitions(p, targets={"default_return": 2.0, "projects": [],
                                            "business_units": [{"name": "Corporate", "return": 0.0}]})
    assert "(Corporate break-even)" in {s["id"]: s for s in zero["method"]["sections"]}["targets"]["paragraphs"][0]
    assert "over the last 6 closed months" in method["forecasts"]["paragraphs"][2]
    assert "targets" not in {s["id"] for s in X.render_definitions(Params())["method"]["sections"]}   # none set


def test_the_formatters():
    f = X.FORMATS
    assert [f["usd"](1000.0), f["pct"](0.05), f["+pct"](2.0), f["+pct"](0), f["words"](3), f["words"](15),
            f["frac"](0.5), f["frac"](0.25), f["frac"](0.4), X.js_number(0.8), X.js_number(2.0)] == \
        ["$1,000", "5%", "+200%", "0%", "three", "15", "half", "a quarter", "40%", "0.8", "2"]
    assert [f["cents"](2.0), f["cents"](1.5), f["cents"](12.345)] == ["$2.00", "$1.50", "$12.35"]
    copy = TS["copy"]["capmarkets"]
    assert X.fill_copy("{Group} {group} {groups} {bucket.NO_PROJECT|lower} {benefit_type.mystery} {data.x}", copy) == \
        "Desk desk desks no desk code mystery {data.x}"


def test_the_calculation_reference_in_the_repo_is_current():
    sections = X.reference_sections(Params())
    md = X.fill_copy(X.reference_markdown(sections), TS["copy"]["software"])
    doc = REPO / "docs/ai_roi/calculations.md"
    if not doc.exists():
        pytest.skip("docs/ is not published")
    assert doc.read_text() == md, "re-run: python -I scripts/ai_roi_fixtures.py (it writes docs/ai_roi/calculations.md)"
