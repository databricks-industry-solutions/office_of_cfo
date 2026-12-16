"""Token-ledger rules on small hand-built inputs (DuckDB): the cases the demo data doesn't exercise."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

DATA_GENERATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA_GENERATION))

from ai_roi.portable.render import token_ledger_query  # noqa: E402
from ai_roi.schemas import SYSTEM_TABLES  # noqa: E402

duckdb = pytest.importorskip("duckdb")
sqlglot = pytest.importorskip("sqlglot")

P1 = {"business_unit": "BU-100", "project_code": "P1"}


def T(s: str) -> pd.Timestamp:
    return pd.Timestamp(s, tz="UTC")


def billing(name, day, qty, tags, record_type="ORIGINAL", ingested=None, pt=False, endpoint_id: str | None = "ep-1",
            model="m"):
    return {"record_id": f"{name}{day}{record_type}{qty}", "sku_name": "SKU", "cloud": "AWS",
            "usage_start_time": T(day), "usage_end_time": T(day) + pd.Timedelta(days=1),
            "usage_date": T(day).date(), "custom_tags": tags, "usage_unit": "DBU", "usage_quantity": qty,
            "usage_metadata": {"endpoint_name": name, "endpoint_id": endpoint_id,
                               "ai_gateway": None if pt else {"endpoint_name": name, "endpoint_id": "g",
                                                              "destination_id": "d", "destination_model": model}},
            "record_type": record_type, "ingestion_date": T(ingested or day).date(),
            "billing_origin_product": "MODEL_SERVING",
            "product_features": {"serving_type": "FOUNDATION_MODEL",
                                 "model_serving": {"offering_type": "PROVISIONED_THROUGHPUT" if pt else None}},
            "usage_type": "TOKEN"}


def request(svc, ts, tokens, req_tags, svc_tags=None, dest_type="PAY_PER_TOKEN_FOUNDATION_MODEL", dest_name="m",
            model="m"):
    return {"request_id": f"{svc}{ts}{tokens}{req_tags}", "event_time": T(ts), "endpoint_id": "e",
            "endpoint_name": svc, "endpoint_tags": svc_tags or {},
            "destination_type": dest_type, "destination_name": dest_name,
            "destination_model": model, "requester": "x", "requester_type": "USER", "api_type": "chat",
            "request_tags": req_tags, "input_tokens": tokens, "output_tokens": 0, "total_tokens": tokens,
            "token_details": {"cache_read_input_tokens": 0, "cache_creation_input_tokens": 0,
                              "output_reasoning_tokens": 0},
            "status_code": 200, "latency_ms": 1, "service_type": "MODEL_SERVICE", "service_id": "s",
            "service_name": svc, "service_tags": svc_tags or {}}


def external(name, day, usd, tags, ingested=None, model="m", provider="openai", req_tags=None):
    return {"record_id": f"x{name}{day}{usd}{req_tags}", "usage_date": T(day).date(), "usage_start_time": T(day),
            "usage_end_time": T(day) + pd.Timedelta(days=1), "ingestion_date": T(ingested or day).date(),
            "usage_metadata": {"provider": provider, "model": model, "endpoint_id": "x", "endpoint_name": name,
                               "destination_id": "d", "destination_name": model},
            "custom_tags": {"endpoint_tags": tags, "request_tags": req_tags or {}}, "usage_unit": "USD",
            "usage_quantity": usd}


def ledger(bills=(), reqs=(), ext=(), pt_ids=None, tz="UTC", open_period="2026-06",
           business_lines=("Products", "Services", "Shared Services"), close_day=5) -> pd.DataFrame:
    from ai_roi.writer import to_arrow
    frames = {
        "sys_billing_usage": pd.DataFrame(list(bills), columns=[c.name for c in SYSTEM_TABLES["billing_usage"]]),
        "sys_ai_gateway_usage": pd.DataFrame(list(reqs),
                                             columns=[c.name for c in SYSTEM_TABLES["ai_gateway_usage"]]),
        "sys_list_prices": pd.DataFrame([{"price_start_time": T("2020-01-01"), "price_end_time": None,
                                          "sku_name": "SKU", "cloud": "AWS", "currency_code": "USD",
                                          "usage_unit": "DBU",
                                          "pricing": {"default": 1.0, "effective_list": {"default": 1.0}}}]),
        "sys_external_model_spend": pd.DataFrame(list(ext), columns=[c.name for c in
                                                                     SYSTEM_TABLES["external_model_spend"]]),
        "ai_roi_project": pd.DataFrame([{"project_code": "P1", "project_name": "p", "launch_period": "2025-01",
                                         "customer_facing": True, "business_line": "Products",
                                         "has_project_cost": True, "owner": None, "expected_services": [],
                                         "phase": None, "ramp_up_months": None}]),
    }
    con = duckdb.connect()
    con.execute(f"SET TimeZone = '{tz}'")
    con.execute("CREATE MACRO current_timezone() AS current_setting('TimeZone')")   # Databricks builtin
    for name, df in frames.items():
        con.register(f"{name}_a", to_arrow(name, df))
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM {name}_a")
    con.execute("CREATE TABLE dim_org AS SELECT * FROM (VALUES ('BU-100'), ('BU-200'), ('BU-900')) o(business_unit_id)")
    q = token_ledger_query(
        sources={k: f"sys_{k}" for k in ("ai_gateway_usage", "billing_usage", "list_prices", "external_model_spend")},
        project_table="ai_roi_project", org_table="dim_org", pt_endpoint_ids=pt_ids, business_line_map={},
        grouping_tag_key="project_code", price_multiplier={}, open_period=open_period,
        business_lines=business_lines, close_day=close_day)
    df = con.execute(sqlglot.transpile(q, read="databricks", write="duckdb")[0]).df()
    return df.assign(amount_usd=df.amount_usd.astype(float))


def test_pt_override_keeps_rows_without_an_endpoint_id():
    row = billing("svc", "2026-03-10", 100, P1, endpoint_id=None)
    got = ledger([row], [request("svc", "2026-03-10", 10, {})], pt_ids=["ep-other"])
    assert got.amount_usd.sum() == 100 and set(got.source) == {"hosted"}
    pt = ledger([billing("ep-9", "2026-03-10", 50, P1, endpoint_id="ep-9")], pt_ids=["ep-9"])
    assert set(pt.source) == {"pt"} and pt.amount_usd.sum() == 50


def test_tokens_are_not_double_counted_when_service_tags_change_mid_month():
    got = ledger([billing("svc", "2026-03-05", 25, {}), billing("svc", "2026-03-20", 75, P1)],
                 [request("svc", "2026-03-05", 1000, {})])
    assert got.amount_usd.sum() == 100 and got.tokens.sum() == 1000
    assert got.set_index("business_unit_id").tokens.to_dict() == {"BU-900": 250, "BU-100": 750}


def test_method_is_request_share_only_when_a_request_tag_supplied_a_value():
    full = {**P1, "business_line": "Products"}
    got = ledger([billing("svc", "2026-03-05", 100, full)],
                 [request("svc", "2026-03-05", 500, {"business_unit": "BU-200"}),
                  request("svc", "2026-03-06", 500, {})])
    assert set(got.method) == {"service_tag"} and set(got.business_unit_id) == {"BU-100"}
    got = ledger([billing("svc", "2026-03-05", 100, {"business_unit": "BU-100"})],
                 [request("svc", "2026-03-05", 500, {"project_code": "P1"}),
                  request("svc", "2026-03-06", 500, {})])
    by_project = got.set_index(got.project_code.fillna("-")).method.to_dict()
    assert by_project == {"P1": "request_share", "-": "service_tag"}


def test_unknown_bu_and_line_tags_count_as_untagged():
    got = ledger([billing("svc", "2026-03-05", 100, {})],
                 [request("svc", "2026-03-05", 1000, {"business_unit": "bu-100 "})])
    assert got.business_unit_id.tolist() == ["BU-900"] and not got.bu_assigned.any()
    assert got.method.tolist() == ["unassigned"]
    got = ledger([billing("svc", "2026-03-05", 100, {**P1, "business_line": "Typo"})])
    assert got.business_line.tolist() == ["Products"]                 # the project's own line


def test_months_are_utc_whatever_the_session_time_zone():
    bills = [billing("svc", "2026-03-31", 100, {}), billing("svc", "2026-04-01", 100, {})]
    reqs = [request("svc", "2026-03-31 23:30", 1000, {"business_unit": "BU-100"}),
            request("svc", "2026-04-01 00:30", 1000, {"business_unit": "BU-200"})]
    utc = ledger(bills, reqs)
    for tz in ("Asia/Tokyo", "America/Los_Angeles"):
        got = ledger(bills, reqs, tz=tz)
        pd.testing.assert_frame_equal(got.sort_values(["period", "business_unit_id"], ignore_index=True),
                                      utc.sort_values(["period", "business_unit_id"], ignore_index=True))
    assert utc.set_index("period").business_unit_id.to_dict() == {"2026-03": "BU-100", "2026-04": "BU-200"}


def _corrections(ingested: str):
    return [billing("svc", "2026-02-14", 100, P1, ingested="2026-02-15"),
            billing("svc", "2026-02-14", -100, P1, "RETRACTION", ingested=ingested),
            billing("svc", "2026-02-14", 10, P1, "RESTATEMENT", ingested=ingested)]


def _by_period(df: pd.DataFrame) -> dict:
    return df.groupby("period").amount_usd.sum().round(2).to_dict()


def test_a_correction_counts_in_the_month_whose_close_it_arrived_in():
    assert _by_period(ledger(_corrections("2026-07-03"))) == {"2026-02": 100.0, "2026-06": -90.0}
    assert _by_period(ledger(_corrections("2026-03-02"))) == {"2026-02": 10.0}      # during Feb's close
    # after Feb's close (day 5 of March): the signed-off month stays as it was
    assert _by_period(ledger(_corrections("2026-03-20"))) == {"2026-02": 100.0, "2026-03": -90.0}
    assert _by_period(ledger(_corrections("2026-03-20"), close_day=25)) == {"2026-02": 10.0}


def test_late_rows_leave_closed_month_tokens_alone():
    reqs = [request("svc", "2026-05-10", 1000, {"business_unit": "BU-100"})]
    on_time = billing("svc", "2026-05-10", 60, {}, ingested="2026-05-11")
    late = billing("svc", "2026-05-31", 40, {}, ingested="2026-06-20")
    before, after = ledger([on_time], reqs), ledger([on_time, late], reqs)
    assert before.tokens.sum() == after[after.period == "2026-05"].tokens.sum() == 1000
    assert after[after.period == "2026-06"].tokens.isna().all()
    assert _by_period(after) == {"2026-05": 60.0, "2026-06": 40.0}


def test_closed_months_never_change_and_late_rows_wait():
    late = _corrections("2026-08-04") + [billing("svc", "2026-05-10", 7, P1, ingested="2026-08-04")]
    june = ledger(late, open_period="2026-06")
    assert _by_period(june) == {"2026-02": 100.0}                     # arrived after June's close: waits
    july = ledger(late, open_period="2026-07")
    assert _by_period(july) == {"2026-02": 100.0, "2026-07": -83.0}   # lands in the open month only
    assert _by_period(july[july.period <= "2026-06"]) == _by_period(june)


def test_external_spend_follows_the_same_cut_off():
    got = ledger(ext=[external("ext", "2026-03-31", 40, P1, ingested="2026-04-01"),
                      external("ext", "2026-03-15", 5, P1, ingested="2026-06-03"),
                      external("ext", "2026-03-15", 2, P1, ingested="2026-06-10")])
    assert _by_period(got) == {"2026-03": 40.0, "2026-05": 5.0, "2026-06": 2.0}
    assert _by_period(ledger(ext=[external("ext", "2026-06-30", 9, P1, ingested="2026-08-01")])) == {}


# --- model and maker -------------------------------------------------------------------------------
def _ext_req(svc, ts, tokens, req_tags, model):
    return request(svc, ts, tokens, req_tags, dest_type="EXTERNAL_FOUNDATION_MODEL", dest_name=model, model=model)


def test_the_maker_comes_from_the_model_name_then_the_source_s_provider():
    got = ledger([billing("a", "2026-03-05", 10, P1, model="databricks-claude-sonnet-5-5"),
                  billing("b", "2026-03-05", 10, P1, model="databricks-my-finetune")],
                 ext=[external("x", "2026-03-05", 5, P1, model="claude-haiku-5-5", provider="amazon-bedrock"),
                      external("y", "2026-03-05", 5, P1, model="house-model", provider="Cohere")])
    assert got.set_index("model").provider.to_dict() == {
        "databricks-claude-sonnet-5-5": "anthropic",      # hosted: the name's pattern
        "databricks-my-finetune": "other",                 # hosted, no pattern
        "claude-haiku-5-5": "anthropic",                   # the maker, not the cloud that served it
        "house-model": "cohere"}                           # no pattern: the source's provider, lowercase


def test_external_spend_takes_the_gateway_s_tokens_by_request_tags():
    a, b = {"business_unit": "BU-100"}, {"business_unit": "BU-200"}
    ext = [external("x", "2026-03-05", 30, {}, model="gpt-6-1-sol", req_tags=a),
           external("x", "2026-03-06", 10, {}, model="gpt-6-1-sol", req_tags=b)]
    reqs = [_ext_req("x", "2026-03-05", 600, a, "gpt-6-1-sol"), _ext_req("x", "2026-03-06", 200, b, "gpt-6-1-sol"),
            request("x", "2026-03-06", 999, b)]                               # pay-per-token traffic: not external
    got = ledger(ext=ext, reqs=reqs)
    assert got.set_index("business_unit_id").tokens.to_dict() == {"BU-100": 600, "BU-200": 200}


def test_external_tokens_split_by_cost_when_service_tags_change_and_late_rows_take_none():
    ext = [external("x", "2026-03-05", 25, {}, model="m"), external("x", "2026-03-20", 75, P1, model="m"),
           external("x", "2026-03-25", 50, P1, model="m", ingested="2026-04-20")]       # after March's close
    got = ledger(ext=ext, reqs=[_ext_req("x", "2026-03-05", 1000, {}, "m")])
    march = got[got.period == "2026-03"].set_index("business_unit_id").tokens.to_dict()
    assert march == {"BU-900": 250, "BU-100": 750}
    assert got[got.period == "2026-04"].tokens.isna().all() and got.tokens.sum() == 1000


def test_a_pt_endpoint_s_model_is_its_traffic_s_and_none_without_traffic():
    pt_row = billing("pt-1", "2026-03-10", 50, P1, pt=True, endpoint_id="pt-1")
    served = ledger([pt_row], [request("svc", "2026-03-10", 100, {}, dest_type="PROVISIONED_THROUGHPUT_ENDPOINT",
                                       dest_name="pt-1", model="databricks-gpt-oss-120b")], pt_ids=["pt-1"])
    assert served[["model", "provider"]].drop_duplicates().values.tolist() == [["databricks-gpt-oss-120b", "openai"]]
    idle = ledger([pt_row], pt_ids=["pt-1"])
    assert idle.model.isna().all() and idle.provider.isna().all()


def test_an_endpoint_serving_two_models_gives_each_its_own_tokens():
    """Review finding: split by cost alone, every model behind one endpoint would get the endpoint's blended price
    (gpt-oss priced as premium next to Fable)."""
    fable, oss = "databricks-claude-fable-5-1", "databricks-gpt-oss-120b"
    hosted = ledger([billing("chat", "2026-03-05", 98.70, P1, model=fable),
                     billing("chat", "2026-03-06", 1.30, P1, model=oss)],
                    [request("chat", "2026-03-05", 5_000_000, {}, model=fable),
                     request("chat", "2026-03-06", 5_000_000, {}, model=oss)])
    assert hosted.set_index("model").tokens.to_dict() == {fable: 5_000_000, oss: 5_000_000}
    astra, luna = "gpt-6-astra", "gpt-6-luna"
    ext = ledger(ext=[external("x", "2026-03-05", 98.70, P1, model=astra), external("x", "2026-03-06", 1.30, P1, model=luna)],
                 reqs=[_ext_req("x", "2026-03-05", 5_000_000, {}, astra), _ext_req("x", "2026-03-06", 5_000_000, {}, luna)])
    assert ext.set_index("model").tokens.to_dict() == {astra: 5_000_000, luna: 5_000_000}


def test_an_on_time_external_credit_takes_no_tokens():
    """Review finding: split by cost share, a credit would take negative tokens and its charge more than all."""
    got = ledger(ext=[external("x", "2026-03-05", 100, {}, model="m"), external("x", "2026-03-06", -20, P1, model="m")],
                 reqs=[_ext_req("x", "2026-03-05", 1000, {}, "m")])
    by_bu = got.set_index("business_unit_id").tokens.to_dict()
    assert by_bu["BU-900"] == 1000 and pd.isna(by_bu["BU-100"])
    assert got.amount_usd.sum() == 80


def test_provider_patterns_are_validated():
    from ai_roi.portable.render import _provider_case
    assert "LIKE '%claude%' THEN 'anthropic'" in _provider_case((("claude", "anthropic"),))
    for bad in ((), (("Claude", "anthropic"),), (("x'; DROP", "y"),)):
        with pytest.raises(ValueError):
            _provider_case(bad)
