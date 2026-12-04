"""Project status for the portfolio view (spec "Headline metrics"): rule-based, thresholds from
``ai_roi_settings``, judged by the project's phase. The CFO decides; no status ever says "stop".

Phase: the register's (the PMO's stage gate) when set, else derived from the dates: build before
go-live, ramp-up for the business case's ramp-up months after it, then run.

- Build: no return is expected; project spend to date against its plan to date.
- Ramp-up: negative returns are expected; YTD benefits against the business case's plan.
- Run: the return itself: a negative net AI return run rate, or benefits well under plan, is at risk.

Precedence within a phase: Insufficient data, then At risk, then On track, otherwise Watch. On track also
needs evidence: under ``min_evidence_share`` of YTD benefits metered or attested, it is Watch. In run, it
also needs the return target (``ai_roi_targets``): a YTD return on token spend under it is Watch, never At
risk (the target is an expectation, not a stop rule).

Months live are counted from go-live: 0 in the go-live month, so "3 of 9 months" is three months after it.
"""
from __future__ import annotations

from .basis import Basis
from .periods import months_between

ON_TRACK, WATCH, AT_RISK, INSUFFICIENT = "on_track", "watch", "at_risk", "insufficient_data"
BUILD, RAMP_UP, RUN = "build", "ramp_up", "run"
PHASES = (BUILD, RAMP_UP, RUN)


def project_phase(*, launch_period: str, register_phase: str | None, ramp_up_months: int | None,
                  b: Basis) -> dict:
    ramp = int(ramp_up_months if ramp_up_months is not None else b.params.ramp_up_months)
    live = months_between(launch_period, b.as_at)          # 0: the go-live month is the close
    base = {"months_live": max(live, 0) if launch_period <= b.as_at else None, "ramp_up_months": ramp}
    derived = BUILD if launch_period > b.as_at else RAMP_UP if live < ramp else RUN
    phase = (register_phase or "").strip().lower()
    if phase in PHASES:
        # the PMO's phase wins; say so when the dates disagree, so the register can be corrected
        note = None if phase == derived else f"register says {phase.replace('_', '-')}, dates say {derived.replace('_', '-')}"
        return {**base, "phase": phase, "phase_source": "register", "phase_note": note}
    return {**base, "phase": derived, "phase_source": "derived", "phase_note": None}


def _plan_status(ratio: float | None, b: Basis, prefix: str) -> dict | None:
    pct = f"{ratio:.0%}" if ratio is not None else "n/a"
    if ratio is not None and ratio < b.params.at_risk_max_plan_ratio:
        return {"status": AT_RISK, "reason": f"{prefix}YTD benefits {pct} of plan (under {b.params.at_risk_max_plan_ratio:.0%})"}
    return None


def project_status(*, phase: dict, has_project_cost: bool, breakeven_state: str, ytd_realised: float,
                   ytd_plan: float, run_rate_net: float | None, build_spend: float, build_plan: float,
                   b: Basis, evidence_share: float | None = None, rotu: float | None = None,
                   rotu_target: float | None = None) -> dict:
    out = _status(phase=phase, has_project_cost=has_project_cost, breakeven_state=breakeven_state,
                  ytd_realised=ytd_realised, ytd_plan=ytd_plan, run_rate_net=run_rate_net, build_spend=build_spend,
                  build_plan=build_plan, b=b)
    # On track needs evidence: mostly modelled benefits are not enough to call it
    if (out["status"] == ON_TRACK and phase["phase"] != BUILD and evidence_share is not None
            and evidence_share < b.params.min_evidence_share):
        out = {"status": WATCH, "reason": f"{out['reason']}; only {evidence_share:.0%} metered or attested "
                                          f"(under {b.params.min_evidence_share:.0%})"}
    if (out["status"] == ON_TRACK and phase["phase"] == RUN and rotu is not None and rotu_target is not None
            and rotu < rotu_target - 1e-9):
        out = {"status": WATCH, "reason": f"{out['reason']}; return on token spend {rotu:+.0%}, under its "
                                          f"{rotu_target:+.0%} target"}
    if phase.get("phase_note"):
        out = {**out, "reason": f"{out['reason']} ({phase['phase_note']})"}
    return out


# Flags: what to know about a project's dot beyond its position. Kinds, in the order shown: ``too_early`` (not
# placed: no history to forecast from), ``ramp_up``, ``no_cost``, ``modelled``, ``behind_plan``, ``net_negative`` (and ``diverges``, added by the service).
# Severity: info (context), warn, bad (the record disagrees with a good forecast).
def project_flags(*, phase: dict, has_project_cost: bool, ytd_realised: float, ytd_plan: float,
                  run_rate_net: float | None, evidence_share: float | None, b: Basis) -> list[dict]:
    def flag(kind: str, label: str, severity: str = "info") -> dict:
        return {"kind": kind, "label": label, "severity": severity}

    if phase["phase"] == BUILD:
        return []
    live = phase["months_live"]
    if live is None:
        return [flag("too_early", "Not live yet")]
    if live < b.params.min_months_live:
        return [flag("too_early", f"Too early to judge: live {live} month{'' if live == 1 else 's'}")]
    out = []
    if phase["phase"] == RAMP_UP:
        out.append(flag("ramp_up", f"Ramping up, {live} of {phase['ramp_up_months']} months"))
    if not has_project_cost:
        out.append(flag("no_cost", "No project cost: tokens only"))
    if evidence_share is not None and evidence_share < b.params.min_evidence_share:
        out.append(flag("modelled", f"Mostly modelled: {evidence_share:.0%} metered or attested", "warn"))
    ratio = ytd_realised / ytd_plan if ytd_plan > 0 else None
    if ratio is not None and ratio < b.params.on_track_min_plan_ratio:
        out.append(flag("behind_plan", f"Behind plan: {ratio:.0%} YTD",
                        "bad" if ratio < b.params.at_risk_max_plan_ratio else "warn"))
    if phase["phase"] == RUN and run_rate_net is not None and run_rate_net < 0:
        out.append(flag("net_negative", f"Net return negative, last {b.params.at_risk_net_return_months} mo", "bad"))
    return out


def _status(*, phase: dict, has_project_cost: bool, breakeven_state: str, ytd_realised: float,
            ytd_plan: float, run_rate_net: float | None, build_spend: float, build_plan: float,
            b: Basis) -> dict:
    ratio = ytd_realised / ytd_plan if ytd_plan > 0 else None
    pct = f"{ratio:.0%}" if ratio is not None else "n/a"
    if not has_project_cost:
        return {"status": INSUFFICIENT, "reason": "No project cost recorded"}

    if phase["phase"] == BUILD:
        if build_plan <= 0:
            return {"status": INSUFFICIENT, "reason": "In build: no project cost planned yet"}
        over = build_spend / build_plan - 1 - 1e-9                    # exactly 5% over is still within 5%
        text = f"In build: spend to date {build_spend / build_plan:.0%} of plan"
        if over > b.params.build_at_risk_overrun:
            return {"status": AT_RISK, "reason": f"{text} (over by more than {b.params.build_at_risk_overrun:.0%})"}
        if over > b.params.build_watch_overrun:
            return {"status": WATCH, "reason": f"{text} (over by more than {b.params.build_watch_overrun:.0%})"}
        if build_spend < b.params.at_risk_max_plan_ratio * build_plan:
            return {"status": WATCH, "reason": f"{text}: well behind plan, check the schedule"}
        return {"status": ON_TRACK, "reason": text}

    live = phase["months_live"]
    if live is None:                    # the register says live, the go-live date is still ahead
        return {"status": INSUFFICIENT, "reason": "Not live yet"}
    if phase["phase"] == RAMP_UP:
        prefix = f"Ramp-up, {live} of {phase['ramp_up_months']} months: "
        if live < b.params.min_months_live:
            return {"status": INSUFFICIENT, "reason": f"{prefix}too early to judge"}
        at_risk = _plan_status(ratio, b, prefix)
        if at_risk:
            return at_risk
        tail = "; net return still negative, as expected while ramping up" \
            if run_rate_net is not None and run_rate_net < 0 else ""
        if ratio is not None and ratio >= b.params.on_track_min_plan_ratio:
            return {"status": ON_TRACK, "reason": f"{prefix}YTD benefits {pct} of plan{tail}"}
        return {"status": WATCH, "reason": f"{prefix}YTD benefits {pct} of plan{tail}"}

    # run
    if live < b.params.min_months_live:
        return {"status": INSUFFICIENT, "reason": f"Live {live} months since go-live (under {b.params.min_months_live})"}
    if run_rate_net is not None and run_rate_net < 0:
        return {"status": AT_RISK,
                "reason": f"Net AI return negative over the last {b.params.at_risk_net_return_months} months"}
    at_risk = _plan_status(ratio, b, "")
    if at_risk:
        return at_risk
    reached = breakeven_state in ("actual", "forecast")
    if reached and ratio is not None and ratio >= b.params.on_track_min_plan_ratio:
        return {"status": ON_TRACK, "reason": f"Breakeven {'reached' if breakeven_state == 'actual' else 'forecast'}; "
                                              f"YTD benefits {pct} of plan"}
    why = "breakeven not within the forecast" if not reached else f"YTD benefits {pct} of plan"
    return {"status": WATCH, "reason": why[0].upper() + why[1:]}
