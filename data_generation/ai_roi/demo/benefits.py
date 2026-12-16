"""Demo benefits ledger (``ai_roi_benefits``): plan + realised, checked against the measured GL change.

Top-down: the group's counted benefits at the seed close are set by the
industry's Return on Tokens Used band; each project gets its share by its
benefit multiple and realisation, split into its benefit streams. Cost and
headcount reductions are claimed only within the measured decline of the
affected account x BU; revenue uplift only within the BU's measured revenue
increase. One claim per industry is deliberately above the measured change
(flagged) and one is rejected by finance, so both paths are exercised. Closed months are
validated; the month in close is partly validated (every other claim), so finance's queue has
work in it. The check itself is the ai_roi_claims view's (portable SQL, any claim).
"""
from __future__ import annotations

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

import numpy as np
import pandas as pd

from ..schemas import AI_ROI_TABLES
from .gl import REVENUE_ACCOUNTS
from .profiles import PROFILES, BenefitStream, Project
from .registers import HORIZON, _bl_map, _periods, _rng, _shift, planned_run_rate
from .system_tables import OPEN_PERIOD

COGS_ACCOUNT, SALARIES_ACCOUNT = "50000", "60000"
CLOSE_QUARTER = _periods(_shift(OPEN_PERIOD, -2), OPEN_PERIOD)
FLAG_PERIOD = REJECT_PERIOD = _shift(OPEN_PERIOD, -1)       # the last closed month
FLAG_CHOICE = {"consumer": 2, "software": 6, "fsi": 5, "energy": 4, "capmarkets": 3}   # varies the story
MATURITY_MONTHS = 9              # benefits ramp from launch to full over this many months
CLAIM_OF_MEASURED = 0.8          # seeded reductions use at most this share of the measured decline
UPLIFT_OF_MEASURED = 0.6         # seeded uplift uses at most this share of the measured revenue increase
REALISED_NOISE = 0.08
HOURLY_RATE = 75.0               # time saved: hours = value / rate (context only)
VALIDATOR = "Group Controller"
FLAG_REASON = "exceeds measured change"
COUNTED_SUBTYPES = ("headcount_reduction", "hiring_savings")


def counts(benefit_type: str, subtype: str | None) -> bool:
    """Whether a benefit counts in the returns (spec "Types")."""
    return benefit_type in ("revenue_uplift", "cost_reduction") or (
        benefit_type == "productivity" and subtype in COUNTED_SUBTYPES)


def family(benefit_type: str, subtype: str | None) -> str | None:
    """The scaling family of a stream: its share of the group target is set by the profile's scale."""
    if benefit_type == "productivity":
        return "productivity" if subtype in COUNTED_SUBTYPES else None
    return benefit_type if benefit_type in ("revenue_uplift", "cost_reduction") else None


def _money(x: float) -> float:
    return float(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def baseline_quarter(first_period: str) -> tuple[str, str, str]:
    """The three months before a project's first spend in a BU."""
    return tuple(_shift(first_period, k) for k in (-3, -2, -1))  # type: ignore[return-value]


def _series(gl_agg: pd.DataFrame, account: str, bu: str) -> pd.Series:
    rows = gl_agg[(gl_agg.account_code == account) & (gl_agg.business_unit_id == bu)]
    return rows.groupby("period").amount.sum()


def measured_reduction(gl_agg: pd.DataFrame, account: str, bu: str, period: str,
                       baseline_quarter: tuple[str, ...]) -> Decimal:
    """Pre-AI baseline - adjusted actual for the account x BU, floored at zero.

    Reads the GL aggregate only (never the project cost register). ``gl_agg`` is
    the GL net of AI cost lines (``ai_cost_gl_filter``; none in the demo).
    """
    s = _series(gl_agg, account, bu)
    base = float(s.reindex(list(baseline_quarter), fill_value=0.0).mean())
    return Decimal(str(max(0.0, base - float(s.get(period, 0.0))))).quantize(Decimal("0.01"))


def benefit_id(industry: str, r) -> str:
    """Stable id from the claim's natural key, so adding or changing one claim never renumbers another."""
    parts = (industry, r.project_code, r.business_unit_id, r.period, r.scenario, r.benefit_type,
             r.benefit_subtype, r.evidence_level, r.affected_account)
    return "-".join(str(x) for x in parts if x is not None and not (isinstance(x, float) and pd.isna(x)))


class _GL:
    """Cached GL lookups for one industry (business lines relabelled)."""

    def __init__(self, gl_agg: pd.DataFrame, bl_map: dict[str, str]):
        self.agg = gl_agg.assign(business_line=gl_agg.business_line.map(lambda b: bl_map.get(b, b)))
        self.shared_line = bl_map.get("Shared Services", "Shared Services")
        self.periods = sorted(self.agg.period.unique())
        by = self.agg.groupby(["account_code", "business_unit_id", "period"]).amount.sum()
        self.cell = by.to_dict()
        rev = self.agg[self.agg.account_code.isin(REVENUE_ACCOUNTS)]
        self.revenue = (-rev.groupby(["business_unit_id", "period"]).amount.sum()).to_dict()
        rev_lines = -rev.groupby(["business_unit_id", "business_line"]).amount.sum()
        self.revenue_lines = {k for k, v in rev_lines.items() if v > 0}
        self.revenue_line = {bu: g.droplevel(0).idxmax() for bu, g in rev_lines.groupby(level=0) if g.max() > 0}
        lines = self.agg.assign(a=self.agg.amount.abs()).groupby(
            ["business_unit_id", "account_code", "business_line"]).a.sum()
        self.account_line = {k: g.droplevel([0, 1]).idxmax() for k, g in lines.groupby(level=[0, 1])}

    def amount(self, account: str, bu: str, period: str) -> float:
        return float(self.cell.get((account, bu, period), 0.0))

    def baseline(self, account: str, bu: str, quarter) -> float:
        return float(np.mean([self.amount(account, bu, q) for q in quarter]))

    def measured(self, account: str, bu: str, period: str, quarter) -> float:
        return max(0.0, self.baseline(account, bu, quarter) - self.amount(account, bu, period))

    def revenue_increase(self, bu: str, period: str, quarter) -> float:
        base = np.mean([self.revenue.get((bu, q), 0.0) for q in quarter])
        return max(0.0, self.revenue.get((bu, period), 0.0) - float(base))

    def margin_rate(self, bu: str, period: str) -> float | None:
        """Trailing-12-month gross margin of the BU (data before the GL starts is not there)."""
        window = [q for q in self.periods if _shift(period, -11) <= q <= period]
        rev = sum(self.revenue.get((bu, q), 0.0) for q in window)
        if rev <= 0:
            return None
        cogs = sum(self.amount(COGS_ACCOUNT, bu, q) for q in window)
        return (rev - cogs) / rev

    def uplift_line(self, bu: str, project_line: str) -> str:
        """The project's line if it has revenue in the BU, else the BU's largest revenue line."""
        return project_line if (bu, project_line) in self.revenue_lines else self.revenue_line[bu]

    def line_of(self, bu: str, account: str) -> str:
        return self.account_line.get((bu, account)) or self.revenue_line.get(bu) or self.shared_line


def _maturity(launch: str, period: str) -> float:
    months = (pd.Period(period, "M") - pd.Period(launch, "M")).n
    return min(max(months / MATURITY_MONTHS, 0.0), 1.0)


def build_benefits(industry: str, gl_agg: pd.DataFrame, truth_ledger: pd.DataFrame,
                   business_line_map: dict[str, str] | None = None) -> pd.DataFrame:
    """``ai_roi_benefits`` for one industry (deterministic)."""
    return _Builder(industry, gl_agg, truth_ledger, _bl_map(industry, business_line_map)).build()


class _Builder:
    def __init__(self, industry, gl_agg, truth_ledger, bl_map):
        self.ind, self.p, self.bl_map = industry, PROFILES[industry], bl_map
        self.gl = _GL(gl_agg, bl_map)
        self.rng = _rng(industry, "benefits")
        tl = truth_ledger.assign(amount=truth_ledger.amount_usd.astype(float))
        self.monthly_spend = planned_run_rate(industry, truth_ledger) / 12
        first = tl[tl.project_code.notna()].groupby(["project_code", "business_unit_id"]).period.min()
        self.first = first.to_dict()
        # the uplift cap's baseline: the quarter before the BU's first *project* spend, never before the GL
        # starts (no-project experimentation spend from the GL's first month would push it outside)
        gl_floor = _shift(min(gl_agg.period), 3)
        first_project = tl[tl.project_code.notna()].groupby("business_unit_id").period.min()
        self.bu_first = {bu: max(p, gl_floor) for bu, p in first_project.items()}
        close_spend = float(tl[tl.period.isin(CLOSE_QUARTER)].amount.sum())
        target = close_spend * (1 + float(np.mean(self.p.scale.rotu_band)))
        sc = self.p.scale
        shares = {"revenue_uplift": sc.revenue_uplift_share, "productivity": sc.productivity_share,
                  "cost_reduction": 1 - sc.revenue_uplift_share - sc.productivity_share}
        raw: dict[str, float] = defaultdict(float)
        for pr in self.p.projects:
            close = sum(self._raw(pr, q) for q in CLOSE_QUARTER) * pr.realisation
            for st in pr.streams:
                if family(st.benefit_type, st.subtype):
                    raw[family(st.benefit_type, st.subtype)] += close * st.share
        self.k = {f: shares[f] * target / raw[f] for f in shares if raw[f] > 0}
        self.k[None] = self.k["revenue_uplift"]                       # context streams
        # (scenario, project, bu, period, type, subtype, account, evidence) -> [amount, evidence, hours]
        self.acc: dict[tuple, list] = {}
        self.used: dict[tuple, float] = defaultdict(float)       # account x BU x period claimed so far

    def margin(self, bu: str, period: str) -> float | None:
        """Margin on uplift revenue: the industry's contribution margin, capped by the BU's GL gross margin."""
        gross = self.gl.margin_rate(bu, period)
        return None if gross is None else min(gross, self.p.scale.uplift_margin_rate)

    def _raw(self, pr: Project, period: str) -> float:
        """Unscaled planned benefit base of a project in a month (all BUs)."""
        return pr.benefit_multiple * float(self.monthly_spend.get(pr.code, 0.0)) * _maturity(pr.launch_period, period)

    def cell_quarter(self, account: str, bu: str):
        """Baseline of an account x BU: the quarter before the earliest rollout among the projects that
        can claim a reduction on it, so claims by several projects share one measured check."""
        firsts = [self.first.get((pr.code, bu), pr.launch_period) for pr in self.p.projects
                  if bu in pr.bu_shares and any(account in st.accounts for st in pr.streams)]
        return baseline_quarter(min(firsts))

    def _add(self, key: tuple, amount: float, evidence: str, hours: float | None = None):
        key = (*key, evidence)
        cur = self.acc.setdefault(key, [0.0, evidence, None])
        cur[0] += amount
        if hours is not None:
            cur[2] = (cur[2] or 0.0) + hours

    def _bounded(self, pr: Project, bu: str, period: str, s: BenefitStream, value: float) -> float:
        """Claim a reduction within the measured decline; return what could not be claimed."""
        for account in s.accounts:
            quarter = self.cell_quarter(account, bu)
            room = CLAIM_OF_MEASURED * self.gl.measured(account, bu, period, quarter) \
                - self.used[(account, bu, period)]
            claim = min(value, max(room, 0.0))
            if claim > 1.0:
                self.used[(account, bu, period)] += claim
                self._add(("realised", pr.code, bu, period, s.benefit_type, s.subtype, account), claim, s.evidence)
                value -= claim
        return value

    def build(self) -> pd.DataFrame:
        periods = _periods(self.p.projects[0].launch_period, HORIZON)
        uplift_claims: dict[tuple, float] = defaultdict(float)      # realised uplift, before the revenue cap
        for pr in self.p.projects:
            for period in (q for q in periods if q > pr.launch_period):
                base = self._raw(pr, period)
                for bu, w in pr.bu_shares.items():
                    noise = float(self.rng.normal(1.0, REALISED_NOISE))
                    real_factor = pr.realisation * noise if period <= OPEN_PERIOD else None
                    has_revenue = bu in self.gl.revenue_line
                    for s in pr.streams:
                        if s.benefit_type == "losses_avoided" and not self.p.scale.losses_avoided_share:
                            continue
                        if s.benefit_type == "revenue_uplift" and not has_revenue:
                            continue
                        fam = family(s.benefit_type, s.subtype) if s.subtype != "time_saved" else "productivity"
                        share = s.share * self.k[fam] * (self.p.scale.losses_avoided_share
                                                         if s.benefit_type == "losses_avoided" else 1.0)
                        plan = base * w
                        real = None if real_factor is None else plan * real_factor
                        account = s.accounts[0] if s.accounts else None
                        context = not counts(s.benefit_type, s.subtype)
                        hours = (plan * share / HOURLY_RATE) if s.subtype == "time_saved" else None
                        self._add(("plan", pr.code, bu, period, s.benefit_type, s.subtype, account),
                                  0.0 if s.subtype == "time_saved" else plan * share, "plan", hours)
                        if real is None:
                            continue
                        value = real * share
                        if s.subtype == "time_saved":
                            self._add(("realised", pr.code, bu, period, s.benefit_type, s.subtype, None),
                                      0.0, s.evidence, value / HOURLY_RATE)
                        elif context:
                            self._add(("realised", pr.code, bu, period, s.benefit_type, s.subtype, None),
                                      value, s.evidence)
                        elif s.accounts:
                            # what the GL can't support is not claimed (never re-typed as another benefit)
                            self._bounded(pr, bu, period, s, value)
                        elif s.benefit_type == "revenue_uplift":
                            uplift_claims[(pr.code, bu, period, s.evidence)] += value
                        else:
                            self._add(("realised", pr.code, bu, period, s.benefit_type, s.subtype, None),
                                      value, s.evidence)
        self._cap_uplift(uplift_claims)
        self._flag_one()
        return self._frame()

    def _cap_uplift(self, claims: dict[tuple, float]):
        """Scale each BU-month's uplift to fit within the measured revenue increase (at revenue)."""
        by_cell: dict[tuple, list] = defaultdict(list)
        for (code, bu, period, evidence), margin in claims.items():
            by_cell[(bu, period)].append((code, evidence, margin))
        for (bu, period), items in by_cell.items():
            rate = self.margin(bu, period)
            quarter = baseline_quarter(self.bu_first.get(bu, period))
            room = UPLIFT_OF_MEASURED * self.gl.revenue_increase(bu, period, quarter)
            revenue = sum(m / rate for _, _, m in items) if rate else 0.0
            scale = min(1.0, room / revenue) if revenue > 0 else 0.0
            for code, evidence, margin in items:
                if margin * scale > 1.0:
                    self._add(("realised", code, bu, period, "revenue_uplift", None, None), margin * scale, evidence)

    def _flag_choice(self) -> tuple[Project, BenefitStream, str, str]:
        """The project, stream, BU and account of the flagged claim: varied by industry (FLAG_CHOICE)."""
        cands = [(pr, s, bu, acct) for pr in self.p.projects for s in pr.streams if s.benefit_type == "cost_reduction"
                 for bu in sorted(pr.bu_shares, key=lambda b: -pr.bu_shares[b]) if bu in self.gl.revenue_line
                 for acct in s.accounts]
        pick = FLAG_CHOICE.get(self.ind, 0) % len(cands)
        for pr, s, bu, acct in cands[pick:] + cands[:pick]:
            # the first with a real baseline and a measured change finance can cut the claim back to
            q = self.cell_quarter(acct, bu)
            if self.gl.baseline(acct, bu, q) > 2_000 and self.gl.measured(acct, bu, FLAG_PERIOD, q) > 2_500:
                return pr, s, bu, acct
        return cands[0]

    def _flag_one(self):
        """One cost-reduction claim deliberately above the measured change."""
        pr, stream, bu, account = self._flag_choice()
        quarter = self.cell_quarter(account, bu)
        # the claimant's own figure, above what the GL shows: attested, never metered
        own = self.acc.pop(("realised", pr.code, bu, FLAG_PERIOD, "cost_reduction", None, account,
                            stream.evidence), [0.0])[0]
        key = ("realised", pr.code, bu, FLAG_PERIOD, "cost_reduction", None, account, "attested")
        others = self.used[(account, bu, FLAG_PERIOD)] - own
        measured = self.gl.measured(account, bu, FLAG_PERIOD, quarter)
        baseline = self.gl.baseline(account, bu, quarter)
        claim = min(baseline - others, measured - others + max(0.15 * baseline, 1000.0))
        self.acc[key] = [claim, "attested", None]
        self.flagged = key

    def _frame(self) -> pd.DataFrame:
        rows = []
        loaded_month = self.p.scale.loaded_cost_fte / 12
        reject = self._pick_rejected()
        in_close = 0
        for key in sorted(self.acc, key=lambda k: tuple("" if v is None else str(v) for v in k)):
            scenario, code, bu, period, btype, subtype, account, _ = key
            amount, evidence, hours = self.acc[key]
            if amount <= 0 and not hours:
                continue
            fte = None
            if subtype in COUNTED_SUBTYPES:
                fte = round(amount / loaded_month, 2)
                amount = fte * loaded_month
            margin_rate = revenue = None
            if btype == "revenue_uplift":
                at = self.p_launch(code) if scenario == "plan" else period
                margin_rate = round(self.margin(bu, at) or 0.0, 6)
                revenue = _money(amount / margin_rate) if margin_rate else None
            line = (self.gl.uplift_line(bu, self.project_line(code)) if btype == "revenue_uplift"
                    else self.gl.line_of(bu, account or SALARIES_ACCOUNT))
            realised = scenario == "realised"
            flagged = key == self.flagged
            status = note = by = at_ts = None
            if realised:
                if key == reject:
                    status, note = "rejected", "Uplift not supported by the control group"
                elif flagged:
                    status, note = "pending", "Exceeds the measured change; evidence requested"
                elif period < OPEN_PERIOD:
                    status = "validated"
                else:                                   # in close: finance has reviewed every other claim
                    status = "validated" if in_close % 2 == 0 else "pending"
                    in_close += 1
                if status in ("validated", "rejected"):
                    by = VALIDATOR
                    day = "05 09:00" if period < OPEN_PERIOD else "03 10:00"
                    at_ts = pd.Timestamp(f"{_shift(period, 1)}-{day}", tz="UTC")
            baseline = _money(self.gl.baseline(account, bu, self.cell_quarter(account, bu))) if account else None
            rows.append({
                "period": period, "project_code": code, "business_unit_id": bu, "business_line": line,
                "benefit_type": btype, "benefit_subtype": subtype, "scenario": scenario,
                "evidence_level": evidence, "revenue_amount": revenue, "margin_rate": margin_rate,
                "benefit_amount": _money(amount), "fte": fte, "hours": None if hours is None else round(hours, 2),
                "affected_account": account, "baseline_amount": baseline,
                "flagged": flagged, "flag_reason": FLAG_REASON if flagged else None,
                "validation_status": status, "validated_by": by, "validated_at": at_ts, "validation_note": note,
            })
        df = pd.DataFrame(rows)
        df.insert(0, "benefit_id", [benefit_id(self.ind, r) for r in df.itertuples(index=False)])
        return df[[c.name for c in AI_ROI_TABLES["ai_roi_benefits"]]]

    def project_line(self, code: str) -> str:
        line = next(p.business_line for p in self.p.projects if p.code == code)
        return self.bl_map.get(line, line)

    def p_launch(self, code: str) -> str:
        return next(p.launch_period for p in self.p.projects if p.code == code)

    def _pick_rejected(self) -> tuple:
        """A modelled uplift claim in the last closed month, mid-sized so the rejection shows: finance rejects it."""
        cands = sorted((k for k in self.acc if k[0] == "realised" and k[3] == REJECT_PERIOD
                        and k[4] == "revenue_uplift" and self.acc[k][1] == "modelled" and self.acc[k][0] > 0),
                       key=lambda k: (self.acc[k][0], k[1], k[2]))
        return cands[len(cands) // 2]
