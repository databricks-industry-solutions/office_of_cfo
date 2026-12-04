"""Finance sign-off on benefit claims, on the local warehouse; Lakebase's trail is an in-memory list.

Only approved claims count: approving moves a claim into the headline, declining keeps it out, and a
change is what gets approved. Decisions land in Delta (``ai_roi_benefit_decisions``), so the claims
view, the facts and the metric view all follow.
"""
from __future__ import annotations

import pathlib
import sys
from datetime import datetime, timezone

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

pytest.importorskip("pandas")
pytest.importorskip("duckdb")
pytest.importorskip("sqlglot")

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.ai_roi import claims, service  # noqa: E402
from server.config import set_current_industry  # noqa: E402
from server.demo_calendar import set_browser_today, shift_period  # noqa: E402
from server.routes import ai_roi  # noqa: E402
from server.tests.ai_roi_local import install  # noqa: E402

IND = "software"
DECISIONS = f"office_of_cfo.{IND}_serving.ai_roi_benefit_decisions"
SUBMITTED = f"office_of_cfo.{IND}_serving.ai_roi_submitted_benefits"


@pytest.fixture
def trail(monkeypatch):
    """The local warehouse plus an in-memory Lakebase trail; decisions are wiped afterwards."""
    wh = install(monkeypatch, IND)
    set_browser_today(None)
    rows: list[dict] = []
    monkeypatch.setattr(claims, "load_activity", lambda: list(rows))
    monkeypatch.setattr(claims, "append_activity",
                        lambda r: rows.append({**r, "created_at": datetime.now(timezone.utc),
                                               "benefit_amount": r.get("benefit_amount"),
                                               "evidence_level": r.get("evidence_level")}))
    yield wh, rows
    wh.con.execute(f"DELETE FROM {DECISIONS}")
    wh.con.execute(f"DELETE FROM {SUBMITTED}")
    set_browser_today(None)                             # the demo date is per context: leave none behind


def _open(**kw) -> list[dict]:
    return claims.queue(status="open", **kw)["claims"]


def _plain_pending() -> dict:
    return next(c for c in _open() if not c["flagged"] and c["workflow"] == "pending" and c["amount"] > 100)


def _approved_total() -> float:
    """Approved benefits this year including the month in close, where the claims arrive: the headline stops before
    it, and the benefits chart carries it as an estimate."""
    return sum(m["realised"] for m in service.benefits(window="ytd")["by_month"])


def test_the_queue_puts_what_needs_finance_first(trail):
    q = claims.queue()
    assert q["status"] == "open" and q["workflow_available"] and q["claims"]
    first = q["claims"][0]
    assert first["flagged"] and first["check"] == "fail"                 # above the measured change
    gl = next(c for c in first["checks"] if c["id"] == "gl")
    assert gl["state"] == "fail" and "Above the measured change" in gl["detail"]
    assert {c["id"] for c in first["checks"]} == {"gl", "plan", "evidence", "duplicate"}
    assert all(c["workflow"] in ("pending", "in_review") for c in q["claims"])
    assert q["totals"]["open"]["count"] == len(q["claims"]) and q["totals"]["flagged"]["count"] == 1
    assert q["totals"]["approved"]["count"] > q["totals"]["open"]["count"]          # closed months are approved
    assert claims.queue(status="declined")["totals"]["declined"]["count"] == 1
    # the month in close is partly approved: some of its claims wait, some already count
    close = q["close_period"]
    assert any(c["period"] == close for c in q["claims"])
    assert any(c["period"] == close for c in claims.queue(status="approved")["claims"])


def test_approving_makes_a_claim_count(trail):
    before = _approved_total()
    c = _plain_pending()
    out = claims.act(c["id"], "approve", "Controller", note="Checked against the GL")
    assert out["claim"]["workflow"] == "approved" and out["claim"]["decided_by"] == "Controller"
    assert [h["action"] for h in out["history"]] == ["approve"]
    assert _approved_total() == pytest.approx(before + c["amount"], abs=0.02)
    assert c["id"] not in {x["id"] for x in _open()}
    with pytest.raises(claims.WorkflowError) as e:                       # decisions are final
        claims.act(c["id"], "decline", "Controller", note="no")
    assert e.value.status == 409


def test_declining_needs_a_reason_and_never_counts(trail):
    before = _approved_total()
    c = _plain_pending()
    with pytest.raises(claims.WorkflowError) as e:
        claims.act(c["id"], "decline", "Controller")
    assert e.value.status == 400
    out = claims.act(c["id"], "decline", "Controller", note="No baseline for this saving")
    assert out["claim"]["workflow"] == "declined"
    assert _approved_total() == pytest.approx(before, abs=0.02)


def test_a_change_is_what_gets_approved_and_resolves_the_flag(trail):
    flagged = next(c for c in _open() if c["flagged"])
    room = flagged["measured_headroom"]
    with pytest.raises(claims.WorkflowError):                             # a change needs a note
        claims.act(flagged["id"], "change", "Controller", benefit_amount=room)
    out = claims.act(flagged["id"], "change", "Controller", benefit_amount=room, evidence_level="metered",
                     note="Cut to the measured change in the GL")
    c = out["claim"]
    assert c["workflow"] == "in_review" and c["assignee"] == "Controller"
    assert c["proposed"]["benefit_amount"] == pytest.approx(room) and c["check"] != "fail"
    before = _approved_total()
    out = claims.act(flagged["id"], "approve", "Controller")
    c = out["claim"]
    assert c["workflow"] == "approved" and not c["flagged"]
    assert c["decision_note"] is None                # the decision's own note, not the seed's "evidence requested"
    assert c["amount"] == pytest.approx(room) and c["submitted_amount"] > c["amount"]
    assert c["evidence_level"] == "metered" and c["submitted_evidence_level"] == "attested"
    assert [h["action"] for h in out["history"]] == ["change", "approve"]
    assert _approved_total() == pytest.approx(before + room, abs=0.02)


def test_approving_past_a_failed_check_needs_a_note(trail):
    flagged = next(c for c in _open() if c["flagged"])
    with pytest.raises(claims.WorkflowError) as e:
        claims.act(flagged["id"], "approve", "Controller")
    assert e.value.status == 400 and "fails a check" in str(e.value)
    out = claims.act(flagged["id"], "approve", "Controller", note="Owner sent the invoices; GL lags a month")
    assert out["claim"]["workflow"] == "approved" and out["claim"]["amount"] == flagged["amount"]


def test_review_assigns_and_old_activity_is_ignored(trail):
    _, rows = trail
    c = _plain_pending()
    claims.act(c["id"], "review", "Controller", note="Asked the owner for the invoice")
    shown = next(x for x in _open() if x["id"] == c["id"])
    assert shown["workflow"] == "in_review" and shown["assignee"] == "Controller"
    rows[-1]["created_at"] = datetime(2000, 1, 1, tzinfo=timezone.utc)   # before the seed that reset the demo
    assert next(x for x in _open() if x["id"] == c["id"])["workflow"] == "pending"


def test_without_lakebase_the_queue_reads_and_actions_wait(trail, monkeypatch):
    monkeypatch.setattr(claims, "load_activity", lambda: (_ for _ in ()).throw(RuntimeError("circuit open")))
    q = claims.queue()
    assert q["claims"] and not q["workflow_available"]
    with pytest.raises(claims.WorkflowError) as e:
        claims.act(q["claims"][0]["id"], "approve", "Controller")
    assert e.value.status == 503


def test_the_controller_and_the_cfo_may_sign_off(trail):
    app = FastAPI()

    @app.middleware("http")
    async def _ctx(request: Request, call_next):
        set_current_industry(request.headers.get("X-Industry"))
        set_browser_today(request.headers.get("X-Demo-Today"))
        return await call_next(request)
    app.include_router(ai_roi.router, prefix="/api")
    client = TestClient(app)
    h = {"X-Industry": IND, "X-Demo-Today": "2026-09-15"}
    q = client.get("/api/ai-roi/claims", headers=h).json()
    cid = next(c["id"] for c in q["claims"] if not c["flagged"])
    assert cid.count("2026-09") or cid.count("2026-08")                    # display ids (seed + 3 months)
    for persona in ("accountant", None):
        r = client.post(f"/api/ai-roi/claims/{cid}/approve", json={}, headers={**h, **({"X-Persona": persona}
                                                                                       if persona else {})})
        assert r.status_code == 403, persona
    r = client.post(f"/api/ai-roi/claims/{cid}/approve", json={"note": "ok"}, headers={**h, "X-Persona": "controller"})
    assert r.status_code == 200 and r.json()["claim"]["workflow"] == "approved"
    other = next(c["id"] for c in client.get("/api/ai-roi/claims", headers=h).json()["claims"] if not c["flagged"])
    r = client.post(f"/api/ai-roi/claims/{other}/approve", json={}, headers={**h, "X-Persona": "cfo"})
    assert r.status_code == 200 and r.json()["claim"]["decided_by"] == "CFO"           # the CFO signs off too
    assert client.get(f"/api/ai-roi/claims/{cid}", headers=h).json()["claim"]["workflow"] == "approved"
    assert client.get("/api/ai-roi/claims?status=week", headers=h).status_code == 400
    assert client.post("/api/ai-roi/claims/nope/approve", json={},
                       headers={**h, "X-Persona": "controller"}).status_code == 404


def test_seeded_decisions_show_in_the_display_calendar(trail):
    set_browser_today("2026-09-15")
    approved = [x for x in claims.queue(status="approved")["claims"] if x["decided_at"]]
    assert approved and all(x["decided_by"] == "Group Controller" for x in approved)
    for c in approved:                                  # approved early in the month after, in display months
        assert datetime.fromisoformat(c["decided_at"]).strftime("%Y-%m") == shift_period(c["period"], 1)


# --- entry ------------------------------------------------------------------------------------------------
def _cell_for_entry():
    """A cost-reduction cell with room left, from an approved claim: (project, BU, seed month, account, room)."""
    q = claims.queue(status="approved")["claims"]
    c = next(x for x in q if x["benefit_type"] == "cost_reduction" and x["measured_headroom"]
             and x["measured_headroom"] - x["amount"] > 500)
    from server.demo_calendar import to_seed_period
    return c, to_seed_period(c["period"])


def test_the_form_lists_what_a_claim_can_be_for(trail):
    f = claims.form()
    assert f["projects"] and f["business_units"] and f["months"][-1] == claims.queue()["close_period"]
    assert set(f["kinds"]) == {"revenue_uplift", "cost_reduction", "productivity:headcount_reduction",
                               "productivity:hiring_savings"}
    assert f["accounts"]["cost_reduction"] and f["margin_rates"]
    assert all(0 < r < 1 for r in f["margin_rates"].values())


def test_an_entered_claim_is_checked_pending_and_needs_someone_else(trail):
    c, _ = _cell_for_entry()
    room = c["measured_headroom"] - c["amount"]                 # what the GL still shows after the approved claim
    other = next(x for x in ("metered", "attested", "modelled") if x != c["evidence_level"])   # not a duplicate
    out = claims.submit("CFO", c["project_code"], c["business_unit_id"], c["period"], "cost_reduction", other,
                        amount=round(room / 2, 2), affected_account=c["affected_account"], note="Vendor contract cut")
    e = out["claim"]
    assert e["workflow"] == "pending" and e["submitted_by"] == "CFO" and not e["flagged"]
    assert next(k for k in e["checks"] if k["id"] == "gl")["state"] == "pass"
    assert out["history"][0]["action"] == "submit" and out["history"][0]["note"] == "Vendor contract cut"
    assert e["id"] in {x["id"] for x in _open()}
    with pytest.raises(claims.WorkflowError) as err:                       # four eyes
        claims.act(e["id"], "approve", "CFO")
    assert err.value.status == 403
    before = claims.queue()["totals"]["approved"]["amount"]
    claims.act(e["id"], "approve", "Controller", note="Matches the vendor credit note")
    assert claims.queue()["totals"]["approved"]["amount"] == pytest.approx(before + round(room / 2, 2), abs=0.02)


def test_an_entered_claim_above_the_gl_is_flagged(trail):
    c, _ = _cell_for_entry()
    room = c["measured_headroom"] - c["amount"]
    e = claims.submit("Controller", c["project_code"], c["business_unit_id"], c["period"], "cost_reduction",
                      "attested", amount=round(room + 5_000, 2), affected_account=c["affected_account"])["claim"]
    assert e["flagged"] and e["flag_reason"] == "exceeds measured change" and e["check"] == "fail"


def test_uplift_is_entered_as_revenue_and_counted_at_margin(trail):
    f = claims.form()
    bu, rate = next(iter(f["margin_rates"].items()))
    p = f["projects"][0]
    e = claims.submit("CFO", p["project_code"], bu, f["months"][-1], "revenue_uplift", "modelled",
                      revenue_amount=10_000)["claim"]
    assert e["amount"] == pytest.approx(10_000 * rate, abs=0.01) and e["benefit_type"] == "revenue_uplift"


@pytest.mark.parametrize("bad, message", [
    (dict(kind="time_saved"), "type must be"),
    (dict(evidence_level="plan"), "Evidence must be"),
    (dict(affected_account=None), "GL account"),
    (dict(amount=0), "above zero"),
    (dict(period="2099-01"), "closed month"),
    (dict(project_code="NOPE"), "Unknown project"),
])
def test_entry_is_validated(trail, bad, message):
    c, _ = _cell_for_entry()
    args = dict(project_code=c["project_code"], business_unit_id=c["business_unit_id"], period=c["period"],
                kind="cost_reduction", evidence_level="metered", amount=100.0, affected_account=c["affected_account"])
    with pytest.raises(claims.WorkflowError) as e:
        claims.submit("CFO", **{**args, **bad})
    assert e.value.status == 400 and message in str(e.value)


def test_no_entry_before_go_live(trail):
    f = claims.form()
    p = max(f["projects"], key=lambda x: x["launch_period"])               # the latest go-live
    early = next((m for m in f["months"] if m < p["launch_period"]), None)
    if early:
        with pytest.raises(claims.WorkflowError, match="went live"):
            claims.submit("CFO", p["project_code"], f["business_units"][0]["business_unit_id"], early,
                          "cost_reduction", "metered", amount=100.0, affected_account="67000")


@pytest.mark.parametrize("industry", ["consumer", "software", "fsi", "energy", "capmarkets"])
def test_the_portable_gl_check_finds_the_demos_flagged_claim(monkeypatch, industry):
    """The claims view's check, from the GL alone, flags exactly the claim the demo seeded above the GL,
    and no approved claim exceeds its headroom."""
    wh = install(monkeypatch, industry)
    srv = f"office_of_cfo.{industry}_serving"
    seeded = {r["benefit_id"] for r in wh.query(f"SELECT benefit_id FROM {srv}.ai_roi_benefits WHERE flagged")}
    rows = wh.query(f"SELECT benefit_id, flagged, validation_status, benefit_amount, measured_headroom, benefit_type, "
                    f"affected_account FROM {srv}.ai_roi_claims WHERE scenario = 'realised'")
    assert {r["benefit_id"] for r in rows if r["flagged"] == "true"} == seeded and len(seeded) == 1
    for r in rows:
        checkable = r["affected_account"] or r["benefit_type"] == "revenue_uplift"
        if checkable and r["validation_status"] != "rejected":
            assert r["measured_headroom"] is not None, r
        if r["validation_status"] == "validated" and r["measured_headroom"] is not None:
            assert float(r["benefit_amount"]) <= float(r["measured_headroom"]) + 1, r


def test_entry_without_its_table_says_so(trail, monkeypatch):
    """Before the reseed that creates ai_roi_submitted_benefits, entry says what to do (not a 500)."""
    from server.ai_roi import reads
    c, _ = _cell_for_entry()
    real = reads.query

    def query(sql, use_cache=True):
        if sql.startswith("INSERT INTO") and "ai_roi_submitted_benefits" in sql:
            raise RuntimeError("[TABLE_OR_VIEW_NOT_FOUND] The table or view ai_roi_submitted_benefits cannot be found")
        return real(sql, use_cache)
    monkeypatch.setattr(reads, "query", query)
    with pytest.raises(claims.WorkflowError, match="reseed") as e:
        claims.submit("CFO", c["project_code"], c["business_unit_id"], c["period"], "cost_reduction", "modelled",
                      amount=10.0, affected_account=c["affected_account"])
    assert e.value.status == 503


class _Cur:
    def __init__(self, log, exists):
        self.log, self.exists = log, exists

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, *a):
        self.log.append(sql)

    def fetchone(self):
        return (self.exists,)


class _Conn(_Cur):
    def cursor(self):
        return _Cur(self.log, self.exists)

    def commit(self):
        pass

    def rollback(self):
        pass


@pytest.mark.parametrize("exists", [True, False])
def test_the_trail_is_created_only_where_missing(monkeypatch, exists):
    """An app that may only read and append (no CREATE on the schema) must not run DDL on an existing trail."""
    log: list[str] = []

    class _Pool:
        def connection(self):
            return _Conn(log, exists)
    monkeypatch.setattr(claims, "pool", _Pool())
    monkeypatch.setattr(claims, "_ready", set())
    claims._ensure()
    ddl = [q for q in log if q.startswith(("CREATE", "GRANT"))]
    assert (ddl == []) if exists else (len(ddl) == 3)


def test_a_late_decision_counts_in_the_month_it_is_made_not_in_the_closed_month(trail):
    """Approving an earlier month's claim in the month in close moves the benefits of the month in close, not of
    the closed month (cost does the same: late billing counts in the open month)."""
    close = claims.queue()["close_period"]

    def by_month():
        return {m["period"]: m["realised"] for m in service.benefits(window="ytd")["by_month"]}
    late = next(c for c in _open() if c["flagged"] and c["period"] < close and c["period"][:4] == close[:4])
    room = late["measured_headroom"]
    claims.act(late["id"], "change", "Controller", benefit_amount=room, evidence_level="metered",
               note="Cut to the measured change in the GL")
    before = by_month()
    claims.act(late["id"], "approve", "Controller")
    after = by_month()
    assert after[late["period"]] == pytest.approx(before[late["period"]], abs=0.02)      # the closed month stays put
    assert after[close] == pytest.approx(before[close] + room, abs=0.02)                  # it lands in the month in close
    moved = next(c for c in claims.queue(status="all")["claims"] if c["id"] == late["id"])
    assert moved["period"] == late["period"] and moved["counted_period"] == close


def test_a_decision_stands_when_the_trail_fails_after_it(trail, monkeypatch):
    c = _plain_pending()
    before = _approved_total()

    def down(row):
        raise RuntimeError("lakebase down")
    monkeypatch.setattr(claims, "append_activity", down)
    out = claims.act(c["id"], "approve", "Controller")              # no error: the approval is recorded
    assert out["claim"]["workflow"] == "approved"
    assert _approved_total() == pytest.approx(before + c["amount"], abs=0.02)
