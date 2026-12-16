"""Finance sign-off on benefit claims: the queue, each claim's checks and history, and the decisions.

Only claims finance has approved count (brief: "Only benefits finance has approved count towards
ROTU"). The Controller (``can_approve``) and the CFO (``can_sign_off``) work the queue; everyone else
reads it (``may_sign_off``).

- **Workflow** (review, change, approve, decline) is appended to ``ai_roi_claim_activity`` in the
  industry's Lakebase, like close adjustments.
- **Decisions** (approve, decline) are also appended to the Delta table
  ``{SRV}.ai_roi_benefit_decisions``; the ``ai_roi_claims`` view applies the latest one, so the app,
  ``mv_ai_roi``, Genie and the dashboards all see the same approved figures. A decision is final.
- Activity older than the seed that reset the demo (``seeded_at``) is ignored.

- **Entry**: project owners' claims are entered on the same page (``submit``) and appended to the Delta
  table ``{SRV}.ai_roi_submitted_benefits``, as pending; the claims view checks them against the GL like
  any other claim. Whoever entered a claim cannot approve or decline it (four eyes).

Ids are display ids, as everywhere in the API; Delta and Lakebase store seed ids.
"""
from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone

from ..config import SRV_FQ, current_industry
from ..demo_calendar import month_offset, shift_date, shift_period, to_display_period, to_seed_period
from ..lakebase import pool
from ..warehouse import invalidate_cache
from ..ai_roi_engine import checks as CK
from . import reads, settings
from .errors import SelectionError
from .selection import _lit

EVIDENCE = ("metered", "attested", "modelled")
STATUSES = ("open", "approved", "declined", "all")
ACTIONS = ("review", "change", "approve", "decline")
# what a claim can be: the counted benefit types (context-only ones, hours saved and losses avoided, never count)
KINDS = {"revenue_uplift": ("revenue_uplift", None), "cost_reduction": ("cost_reduction", None),
         "productivity:headcount_reduction": ("productivity", "headcount_reduction"),
         "productivity:hiring_savings": ("productivity", "hiring_savings")}
NEEDS_ACCOUNT = ("cost_reduction", "productivity:headcount_reduction")

_DDL = (
    "CREATE TABLE IF NOT EXISTS ai_roi_claim_activity ("
    " activity_id text PRIMARY KEY, benefit_id text NOT NULL, action text NOT NULL, actor text NOT NULL,"
    " note text, benefit_amount numeric(18,2), evidence_level text,"
    " created_at timestamptz NOT NULL DEFAULT now())",
    "CREATE INDEX IF NOT EXISTS ai_roi_claim_activity_benefit ON ai_roi_claim_activity (benefit_id)",
)
_ready: set[str] = set()
_lock = threading.Lock()


def may_sign_off(persona: str | None) -> bool:
    """Who may act on claims: whoever approves (Controller) or signs off (CFO) in the app's persona model."""
    from ..personas import can
    return can(persona, "can_approve") or can(persona, "can_sign_off")


class WorkflowError(Exception):
    """A transition the claim's state doesn't allow (409), or bad input (400)."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


# --- Lakebase: the workflow trail ---------------------------------------------------------------
def _ensure() -> None:
    ind = current_industry()
    if ind in _ready:
        return
    with _lock, pool.connection() as conn:
        # only create it where it is missing: CREATE ... IF NOT EXISTS needs CREATE on the schema even when
        # the table exists, which an app that only reads and appends is not given
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('ai_roi_claim_activity') IS NOT NULL")
            exists = bool(cur.fetchone()[0])
            if not exists:
                for stmt in _DDL:
                    cur.execute(stmt)
        conn.commit()
        if exists:
            _ready.add(ind)
            return
        # whoever creates the table owns it (an app's service principal, or a dev running locally): let
        # every Lakebase user of this database append and read it (the trail is append-only), as
        # scenario.py does; a separate transaction, as a non-owner's GRANT fails and must not undo the DDL
        try:
            with conn.cursor() as cur:
                cur.execute("GRANT SELECT, INSERT ON ai_roi_claim_activity TO PUBLIC")
            conn.commit()
        except Exception:  # noqa: BLE001 - non-fatal: the caller may not own the table
            conn.rollback()
        _ready.add(ind)


def load_activity() -> list[dict]:
    """Every workflow event in this industry, oldest first."""
    _ensure()
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT activity_id, benefit_id, action, actor, note, benefit_amount, evidence_level, created_at "
                    "FROM ai_roi_claim_activity ORDER BY created_at, activity_id")
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


def append_activity(row: dict) -> None:
    _ensure()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO ai_roi_claim_activity (activity_id, benefit_id, action, actor, note, "
                        "benefit_amount, evidence_level) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                        (row["activity_id"], row["benefit_id"], row["action"], row["actor"], row.get("note"),
                         row.get("benefit_amount"), row.get("evidence_level")))
        conn.commit()


def _activity(s: settings.Settings) -> tuple[dict[str, list[dict]], bool]:
    """Workflow events per seed id since the seed; (``{}``, False) when Lakebase can't be reached."""
    try:
        rows = load_activity()
    except Exception as e:  # noqa: BLE001 - the queue still reads; actions report the outage
        print(f"[ai-roi claims] activity unavailable ({e})")
        return {}, False
    since = _ts(s.seeded_at) if s.seeded_at else None
    out: dict[str, list[dict]] = {}
    for r in rows:
        at = _ts(r["created_at"])
        if since and at and at < since:
            continue
        out.setdefault(r["benefit_id"], []).append({**r, "created_at": at})
    return out, True


def _ts(v) -> datetime | None:
    if v is None or isinstance(v, datetime):
        return v if v is None or v.tzinfo else v.replace(tzinfo=timezone.utc)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


# --- the claims and their checks ------------------------------------------------------------------
def _rows() -> list[dict]:
    return reads.benefit_rows("")


def _names() -> tuple[dict, dict]:
    projects = {p["project_code"]: p for p in reads.projects()}
    units = {o["business_unit_id"]: o["business_unit_name"] for o in reads.org_units()}
    return projects, units


def _state(claim: dict, events: list[dict]) -> dict:
    """The workflow state: decided (Delta) wins; else the latest review / change in Lakebase."""
    status = claim["validation_status"]
    if status in ("validated", "rejected"):
        return {"workflow": "approved" if status == "validated" else "declined", "proposed": None, "assignee": None}
    proposed = assignee = None
    workflow = "pending"
    for e in events:
        if e["action"] == "review":
            workflow, assignee = "in_review", e["actor"]
        elif e["action"] == "change":
            workflow, assignee = "in_review", e["actor"]
            proposed = {"benefit_amount": float(e["benefit_amount"]) if e["benefit_amount"] is not None else None,
                        "evidence_level": e["evidence_level"], "note": e["note"], "by": e["actor"],
                        "at": e["created_at"].isoformat() if e["created_at"] else None}
    return {"workflow": workflow, "proposed": proposed, "assignee": assignee}


def _shown(r: dict, events: list[dict], projects: dict, units: dict, plans: dict, rows: list[dict],
           display_id, params) -> dict:
    st = _state(r, events)
    amount = st["proposed"]["benefit_amount"] if st["proposed"] and st["proposed"]["benefit_amount"] is not None \
        else float(r["benefit_amount"] or 0)
    evidence = st["proposed"]["evidence_level"] if st["proposed"] and st["proposed"]["evidence_level"] \
        else r["evidence_level"]
    checks = CK.checks(r, amount, evidence, plans, rows, params) if st["workflow"] in ("pending", "in_review") else []
    p = projects.get(r["project_code"]) or {}
    decided_at = _ts(r.get("validated_at"))
    if decided_at and not r.get("decided_in_app"):
        # seeded: shown in the display calendar, like every other month
        decided_at = datetime.combine(shift_date(decided_at.date(), month_offset()), decided_at.timetz())
    return {
        "id": display_id(r["benefit_id"]), "period": to_display_period(r["period"]),
        # where an approved claim counts: its own month, or the month it was decided in if that was late
        "counted_period": to_display_period(r.get("counted_period") or r["period"]),
        "project_code": r["project_code"], "project_name": p.get("project_name") or r["project_code"],
        "owner": p.get("owner"), "business_unit_id": r["business_unit_id"],
        "business_unit_name": units.get(r["business_unit_id"], r["business_unit_id"]),
        "benefit_type": r["benefit_type"], "benefit_subtype": r["benefit_subtype"],
        "evidence_level": r["evidence_level"], "amount": float(r["benefit_amount"] or 0),
        "submitted_amount": float(r["submitted_amount"]) if r.get("submitted_amount") is not None else None,
        "submitted_evidence_level": r.get("submitted_evidence_level"),
        "affected_account": r.get("affected_account"), "baseline_amount": r.get("baseline_amount"),
        "measured_headroom": r.get("measured_headroom"),
        "flagged": bool(r["flagged"]), "flag_reason": r.get("flag_reason"),
        **st, "checks": checks, "check": CK.worst(checks),
        "decided_by": r.get("validated_by") if st["workflow"] in ("approved", "declined") else None,
        "decided_at": decided_at.isoformat() if decided_at and st["workflow"] in ("approved", "declined") else None,
        "decision_note": r.get("validation_note"),
        "submitted_by": r.get("submitted_by"),
    }


def _context():
    s = settings.load()
    rows = [r for r in _rows() if r["scenario"] in ("realised", "plan")]
    plans = CK.plans(rows)
    realised = [r for r in rows if r["scenario"] == "realised" and r["benefit_type"] != "losses_avoided"
                and r["benefit_subtype"] != "time_saved"]               # context only: nothing to sign off
    events, live = _activity(s)
    projects, units = _names()
    from .service import _display_id
    return s, realised, plans, events, live, projects, units, _display_id


def queue(status: str | None = None, project: str | None = None, business_unit: str | None = None,
          period: str | None = None) -> dict:
    status = (status or "open").strip()
    if status not in STATUSES:
        raise SelectionError(f"status must be one of {', '.join(STATUSES)}")
    s, realised, plans, events, live, projects, units, display_id = _context()
    shown = [_shown(r, events.get(r["benefit_id"], []), projects, units, plans, realised, display_id, s.params)
             for r in realised]
    totals = CK.totals(shown)

    def keep(c: dict) -> bool:
        if status == "open" and c["workflow"] not in ("pending", "in_review"):
            return False
        if status in ("approved", "declined") and c["workflow"] != status:
            return False
        return ((not project or c["project_code"] == project) and (not business_unit or c["business_unit_id"] == business_unit)
                and (not period or c["period"] == period))

    items = [c for c in shown if keep(c)]
    # what needs finance first: failed checks, flagged, then the oldest and largest
    items.sort(key=lambda c: (-CK.WORST[c["check"]], not c["flagged"], c["period"], -c["amount"]))
    return {"available": True, "status": status, "workflow_available": live, "totals": totals,
            "close_period": to_display_period(s.open_period), "claims": items}


def _find(claim_id: str):
    s, realised, plans, events, live, projects, units, display_id = _context()
    match = [r for r in realised if display_id(r["benefit_id"]) == claim_id or r["benefit_id"] == claim_id]
    if not match:
        raise WorkflowError(f"no claim {claim_id}", status=404)
    r = match[0]
    return r, _shown(r, events.get(r["benefit_id"], []), projects, units, plans, realised, display_id, s.params), \
        events.get(r["benefit_id"], []), live


def detail(claim_id: str) -> dict:
    r, shown, events, live = _find(claim_id)
    history = []
    if shown["workflow"] in ("approved", "declined") and not events and shown["decided_by"]:
        history.append({"action": "approve" if shown["workflow"] == "approved" else "decline",
                        "actor": shown["decided_by"], "at": shown["decided_at"], "note": shown["decision_note"]})
    for e in events:
        history.append({"action": e["action"], "actor": e["actor"], "note": e["note"],
                        "at": e["created_at"].isoformat() if e["created_at"] else None,
                        "benefit_amount": float(e["benefit_amount"]) if e["benefit_amount"] is not None else None,
                        "evidence_level": e["evidence_level"]})
    if r.get("submitted_by"):
        at = _ts(r.get("submitted_at"))
        submit = next((e for e in events if e["action"] == "submit"), None)
        history = [h for h in history if h["action"] != "submit"]
        history.insert(0, {"action": "submit", "actor": r["submitted_by"], "at": at.isoformat() if at else None,
                           "note": submit["note"] if submit else None, "benefit_amount": float(r["submitted_amount"] or 0),
                           "evidence_level": r.get("submitted_evidence_level")})
    return {"available": True, "workflow_available": live, "claim": shown, "history": history}


# --- actions -----------------------------------------------------------------------------------------
def act(claim_id: str, action: str, actor: str, note: str | None = None, benefit_amount: float | None = None,
        evidence_level: str | None = None) -> dict:
    if action not in ACTIONS:
        raise WorkflowError(f"unknown action {action}", status=404)
    r, shown, _, live = _find(claim_id)
    if shown["workflow"] not in ("pending", "in_review"):
        raise WorkflowError(f"This claim is already {shown['workflow']}; decisions are final.")
    if not live:
        raise WorkflowError("The sign-off trail (Lakebase) is unavailable right now; try again shortly.", status=503)
    note = (note or "").strip() or None
    row = {"activity_id": uuid.uuid4().hex[:12], "benefit_id": r["benefit_id"], "action": action, "actor": actor,
           "note": note}
    if action == "change":
        if not note:
            raise WorkflowError("A change needs a note saying why.", status=400)
        current = shown["proposed"] or {}
        amount = benefit_amount if benefit_amount is not None else current.get("benefit_amount")
        evidence = evidence_level or current.get("evidence_level")
        if amount is not None and not (0 < amount < 1e12):
            raise WorkflowError("The amount must be above zero.", status=400)
        if evidence is not None and evidence not in EVIDENCE:
            raise WorkflowError(f"Evidence must be one of {', '.join(EVIDENCE)}.", status=400)
        if amount is None and evidence is None:
            raise WorkflowError("Change the amount or the evidence level.", status=400)
        row.update(benefit_amount=round(amount, 2) if amount is not None else None, evidence_level=evidence)
    if action == "decline" and not note:
        raise WorkflowError("Declining needs a reason for the claim's owner.", status=400)
    if action in ("approve", "decline") and r.get("submitted_by") and r["submitted_by"] == actor:
        raise WorkflowError("You entered this claim: someone else has to approve or decline it.", status=403)
    if action == "approve" and shown["check"] == "fail" and not note:
        raise WorkflowError("This claim fails a check: approving it needs a note saying why.", status=400)
    if action in ("approve", "decline"):
        amount = shown["proposed"]["benefit_amount"] if shown["proposed"] and shown["proposed"]["benefit_amount"] \
            is not None else float(r["benefit_amount"] or 0)
        evidence = shown["proposed"]["evidence_level"] if shown["proposed"] and shown["proposed"]["evidence_level"] \
            else r["evidence_level"]
        if action == "decline":
            amount, evidence = float(r["benefit_amount"] or 0), r["evidence_level"]
        _decide(r["benefit_id"], "validated" if action == "approve" else "rejected", amount, evidence, note, actor)
        row.update(benefit_amount=round(amount, 2), evidence_level=evidence)
        # the decision in Delta is final and is what counts: a trail that fails now loses the history line, not
        # the decision, so say so in the log rather than answer an error for a decision that stands
        try:
            append_activity(row)
        except Exception as e:  # noqa: BLE001
            print(f"[ai-roi claims] {action} of {r['benefit_id']} recorded; trail append failed ({e})")
        return detail(claim_id)
    append_activity(row)
    return detail(claim_id)


def _decide(benefit_id: str, decision: str, amount: float, evidence: str, note: str | None, actor: str) -> None:
    """The final decision, in Delta: what the claims view, the metric view and Genie read."""
    reads.query(
        f"INSERT INTO {SRV_FQ}.ai_roi_benefit_decisions (decision_id, benefit_id, decision, benefit_amount, "
        f"evidence_level, note, decided_by, decided_at) VALUES ({_lit(uuid.uuid4().hex)}, {_lit(benefit_id)}, "
        f"{_lit(decision)}, {round(float(amount), 2)}, {_lit(evidence)}, {'NULL' if note is None else _lit(note)}, "
        f"{_lit(actor)}, current_timestamp())", use_cache=False)
    invalidate_cache()                      # every cached read of the claims, facts and metric view is stale



# --- entry -------------------------------------------------------------------------------------------
def _kind(r: dict) -> str:
    return f"{r['benefit_type']}:{r['benefit_subtype']}" if r["benefit_subtype"] else r["benefit_type"]


def form() -> dict:
    """What a claim can be entered for: projects, units, months, kinds, accounts per kind, uplift margins."""
    s = settings.load()
    rows = [r for r in _rows() if r["scenario"] == "realised"]
    projects, units = _names()
    accounts: dict[str, set] = {k: set() for k in NEEDS_ACCOUNT}
    for r in rows:
        if _kind(r) in accounts and r.get("affected_account"):
            accounts[_kind(r)].add(r["affected_account"])
    first = reads.data_start() or s.open_period
    months, m = [], first
    while m <= s.open_period:
        months.append(to_display_period(m))
        m = shift_period(m, 1)
    return {
        "available": True,
        "projects": [{"project_code": c, "project_name": p["project_name"], "owner": p.get("owner"),
                      "launch_period": to_display_period(p["launch_period"])} for c, p in sorted(projects.items())],
        "business_units": [{"business_unit_id": k, "business_unit_name": v} for k, v in sorted(units.items())],
        "months": months, "kinds": list(KINDS), "evidence_levels": list(EVIDENCE),
        "accounts": {k: sorted(v) for k, v in accounts.items()},
        "margin_rates": CK.margins(rows),
    }


def submit(actor: str, project_code: str, business_unit_id: str, period: str, kind: str, evidence_level: str,
           amount: float | None = None, revenue_amount: float | None = None, affected_account: str | None = None,
           note: str | None = None) -> dict:
    """Enter a realised claim (pending). ``period`` is a display month; uplift is entered as revenue and
    counted at the BU's margin; every other kind as the benefit amount."""
    s = settings.load()
    projects, units = _names()
    p = projects.get(project_code)
    if p is None:
        raise WorkflowError(f"Unknown project {project_code}.", status=400)
    if business_unit_id not in units:
        raise WorkflowError(f"Unknown entity {business_unit_id}.", status=400)
    if kind not in KINDS:
        raise WorkflowError(f"The type must be one of {', '.join(KINDS)}.", status=400)
    if evidence_level not in EVIDENCE:
        raise WorkflowError(f"Evidence must be one of {', '.join(EVIDENCE)}.", status=400)
    seed = to_seed_period(period or "")
    if not period or to_display_period(seed) != period or seed > s.open_period:
        raise WorkflowError("The month must be a closed month or the month in close.", status=400)
    if seed < p["launch_period"]:
        raise WorkflowError(f"{p['project_name']} went live in {to_display_period(p['launch_period'])}: "
                            "no benefits before that.", status=400)
    btype, subtype = KINDS[kind]
    rows = [r for r in _rows() if r["scenario"] == "realised"]
    margin = None
    if btype == "revenue_uplift":
        margin = CK.margins(rows).get(business_unit_id)
        if not margin:
            raise WorkflowError("No margin rate for this unit yet: enter uplift for a unit with revenue.", status=400)
        if revenue_amount is None or not 0 < revenue_amount < 1e12:
            raise WorkflowError("Enter the uplift revenue (above zero).", status=400)
        amount = CK.at_margin(revenue_amount, margin)
    elif amount is None or not 0 < amount < 1e12:
        raise WorkflowError("Enter the benefit amount (above zero).", status=400)
    if kind in NEEDS_ACCOUNT and not affected_account:
        raise WorkflowError("A cost or headcount saving needs the GL account it shows in.", status=400)
    if affected_account and not affected_account.isdigit():
        raise WorkflowError("The GL account is a number, as in the chart of accounts.", status=400)
    if not _activity(s)[1]:
        raise WorkflowError("The sign-off trail (Lakebase) is unavailable right now; try again shortly.", status=503)
    # the business line: as this project's earlier claims in the unit, else the project's own
    line = next((r["business_line"] for r in sorted(rows, key=lambda r: r["period"], reverse=True)
                 if r["project_code"] == project_code and r["business_unit_id"] == business_unit_id), None) \
        or p.get("business_line") or (reads.business_lines() or [""])[0]
    benefit_id = (f"{current_industry()}-{project_code}-{business_unit_id}-{seed}-realised-{btype}"
                  f"{'-' + subtype if subtype else ''}-entered-{uuid.uuid4().hex[:8]}")
    note = (note or "").strip() or None
    num = lambda v: "NULL" if v is None else str(round(float(v), 6))          # noqa: E731
    lit = lambda v: "NULL" if v is None else _lit(v)                            # noqa: E731
    _insert_claim(
        f"INSERT INTO {SRV_FQ}.ai_roi_submitted_benefits (benefit_id, period, project_code, business_unit_id, "
        f"business_line, benefit_type, benefit_subtype, scenario, evidence_level, revenue_amount, margin_rate, "
        f"benefit_amount, fte, hours, affected_account, baseline_amount, flagged, flag_reason, validation_status, "
        f"validated_by, validated_at, validation_note, submitted_by, submitted_at) VALUES ("
        f"{_lit(benefit_id)}, {_lit(seed)}, {_lit(project_code)}, {_lit(business_unit_id)}, {_lit(line)}, "
        f"{_lit(btype)}, {lit(subtype)}, 'realised', {_lit(evidence_level)}, "
        f"{num(revenue_amount) if btype == 'revenue_uplift' else 'NULL'}, {num(margin)}, {round(float(amount), 2)}, "
        f"NULL, NULL, {lit(affected_account)}, NULL, false, NULL, 'pending', NULL, NULL, NULL, {_lit(actor)}, "
        f"current_timestamp())")
    invalidate_cache()
    append_activity({"activity_id": uuid.uuid4().hex[:12], "benefit_id": benefit_id, "action": "submit",
                     "actor": actor, "note": note, "benefit_amount": round(float(amount), 2),
                     "evidence_level": evidence_level})
    from .service import _display_id
    return detail(_display_id(benefit_id))


def _insert_claim(sql: str) -> None:
    try:
        reads.query(sql, use_cache=False)
    except Exception as e:  # noqa: BLE001 - say what is missing rather than a 500
        if any(m in str(e) for m in reads._MISSING):
            raise WorkflowError("Claim entry isn't set up in this industry yet: reseed the AI ROI module.",
                                status=503) from e
        raise
