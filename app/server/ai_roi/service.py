"""Endpoint payloads for the v2 API. Each function takes the raw selection parameters,
validates them (``SelectionError`` -> 400; ``Unavailable`` -> the empty state or 503, in the
route) and returns plain JSON.

Conventions: months in and out are display months; money is USD as a float (``None`` when
there is nothing to compare with); ratios are ``{"value": fraction}`` (2.09 = +209%) or
``{"value": None, "na": reason}``, with ``low_base: true`` when the spend under them is small.
"""
from __future__ import annotations

import csv
import dataclasses
import io
import os
import re
from collections import defaultdict
from datetime import date

from ..config import AI_ROI_DASHBOARD_URL, AI_ROI_GENIE_URL, current_industry
from ..demo_calendar import month_offset, seed_months, shift_date, to_display_period, ytd_months
from ..ai_roi_engine import attention as A
from ..ai_roi_engine import benefits as BN
from ..ai_roi_engine import breakeven as BE
from ..ai_roi_engine import explain as X
from ..ai_roi_engine import forecast as F
from ..ai_roi_engine import headline as H
from ..ai_roi_engine import measures as M
from ..ai_roi_engine import mix as MX
from ..ai_roi_engine import portfolio as P
from ..ai_roi_engine import spend as SP
from ..ai_roi_engine.basis import Basis
from ..ai_roi_engine.spend import NO_PROJECT, SHARED, UNALLOCATED
from . import reads, selection, settings
from .errors import SelectionError

ALIAS = {t: {"region": "o.region", "legal_entity": "o.legal_entity_id", "business_unit": f"{t}.business_unit_id",
             "business_line": f"{t}.business_line"} for t in ("b", "l", "j")}
UNITS = {"money": "USD", "ratios": "fraction (2.09 = +209%)", "months": "display calendar"}
JOURNAL_NOTE = ("Proposed journals, for review: nothing is posted. They are filtered by posting period. Each "
                "accrual is dated its month end and reverses on the first day of the next month, so a window's file "
                "holds the reversal of the month before it, not that of its own last month. The latest month is "
                "still in close, so its accrual is provisional. Journal and claim ids are stable keys built from "
                "their accrual month.")


@dataclasses.dataclass
class Ctx:
    s: settings.Settings
    b: Basis                             # the engine's parameters, month in close and not-live projects
    sel: selection.Selection
    rows: list[dict]                     # facts for the selection, every period
    months: dict[str, list[str]]         # seed months: actual / forecast / compare
    disp: dict[str, list[str]]           # the same in display months
    missing: dict[str, list[str]]        # display months before the first data
    _programme: float | None = None
    _programme_rows: list[dict] | None = None

    @property
    def close_ytd(self) -> list[str]:
        """Seed months of the close year to date (status is always as at the close)."""
        return seed_months(ytd_months(self.sel.close_display))

    def programme_rows(self) -> list[dict]:
        """The whole programme's facts, every period (the selection's own when it is the programme)."""
        if self._programme_rows is None:
            self._programme_rows = self.rows if (self.sel.scope_type == "consolidated" and self.sel.project == "all") \
                else reads.facts("")
        return self._programme_rows

    def programme_spend(self) -> float:
        """Token spend of the whole programme over the window (the base for ``low_base``)."""
        if self._programme is None:
            self._programme = M.token_spend(_window_rows(self, self.programme_rows()))
        return self._programme

    def model_history(self) -> list[dict]:
        """The programme's actual token facts to the month in close: what prices a model, so its tier doesn't move
        with the window or the scope."""
        return [r for r in self.programme_rows() if r["fact_kind"] == "token" and r["period"] <= self.b.as_at]


def _ctx(params: dict, entity_only: bool = False) -> Ctx:
    s = settings.load()
    sel = selection.parse(open_period=s.open_period, data_start=reads.data_start(), **params)
    # projects not live at the close, from the register: the forecast must not depend on the selected scope
    b = s.basis(p["project_code"] for p in reads.projects() if p["launch_period"] > s.open_period)
    rows = reads.facts(selection.where(sel, entity_only=entity_only))
    disp = selection.display_months(sel)
    return Ctx(s, b, sel, rows, selection.months(sel), disp, selection.missing_months(sel, disp))


def _window_rows(c: Ctx, rows: list[dict] | None = None) -> list[dict]:
    """The window's rows: actual months, plus forecast rows for ``fy``'s remaining months."""
    return F.window_rows(c.rows if rows is None else rows, c.b, c.months["actual"], c.months["forecast"])


def _base(c: Ctx) -> dict:
    return {"available": True, "selection": c.sel.echo(), "months": c.disp, "missing_months": c.missing,
            "units": UNITS}


_r = M.money


def _cmp_ok(c: Ctx) -> bool:
    return not c.missing["compare"]


# --- full year (actual to close + forecast to December) -----------------------------------------
def _fy(c: Ctx) -> dict:
    fy = dataclasses.replace(_year_of_window(c, through_close=False), compare="budget")
    ms, disp = selection.months(fy), selection.display_months(fy)
    return {"forecast_months": disp["forecast"], **H.full_year(c.rows, c.b, ms["actual"], ms["forecast"])}


def _pct_of_revenue(c: Ctx, act: list[dict]) -> dict:
    if c.sel.project != "all":
        return H.pct_of_revenue(act, 0.0, project_selected=True)          # projects have no revenue
    ms = set(c.months["actual"])
    rev = sum(r["amount"] or 0.0 for r in reads.revenue(selection.where(c.sel, project_col=None)) if r["period"] in ms)
    return H.pct_of_revenue(act, rev, project_selected=False)


# --- endpoints ----------------------------------------------------------------------------------
def summary(**params) -> dict:
    c = _ctx(params)
    out = H.summary(c.rows, c.months, c.b, compare_budget=c.sel.compare == "budget", compare_ok=_cmp_ok(c),
                    programme_spend=c.programme_spend)
    out["context"] = {"pct_of_revenue": _pct_of_revenue(c, _window_rows(c)), **out["context"]}
    return {**_base(c), **out, "full_year": _fy(c), "attention": A.summary(out, c.b)}


def _display_series(out: dict) -> dict:
    for p in out["series"]:
        p["period"] = to_display_period(p["period"])
    out["month"] = to_display_period(out["month"]) if out["month"] else None
    return out


def breakeven(**params) -> dict:
    c = _ctx(params)
    return {**_base(c), **_display_series(BE.build(c.rows, c.b))}


def _project_status(p: dict, rows: list[dict], be: dict, c: Ctx) -> dict:
    """Phase, status and caveats as at the close, whatever period is selected (``portfolio.project_status``)."""
    months = P.closed_ytd(c.close_ytd, c.b.as_at)
    return {**P.project_status(p, rows, be["state"], c.b, months), "status_as_at": c.sel.close_display,
            "ytd_to": to_display_period(months[-1])}


def portfolio(**params) -> dict:
    c = _ctx(params, entity_only=True)
    ahead = P.ahead(c.rows, c.b)
    by_project: dict = defaultdict(list)
    for r in c.rows:
        by_project[r["project_code"]].append(r)
    wanted = c.sel.project
    out = []
    for p in reads.projects():
        rows = by_project.get(p["project_code"])
        if not rows or wanted not in ("all", p["project_code"]):
            continue
        if not M.has_actuals(M.in_months(rows, P.closed_ytd(c.close_ytd, c.b.as_at)), c.b.as_at):
            continue          # no activity this year in this entity scope; the closed year, not the selected window
        be = BE.build(rows, c.b)
        item = {"project_code": p["project_code"], "project_name": p["project_name"],
                "launch_period": to_display_period(p["launch_period"]), "owner": p.get("owner"),
                "has_project_cost": bool(p["has_project_cost"]),
                **P.project_figures(_window_rows(c, rows), c.b, c.programme_spend),
                "breakeven": {"state": be["state"], "month": to_display_period(be["month"]) if be["month"] else None,
                              **({"na": be["na"]} if "na" in be else {})},
                "forward": P.forward(rows, c.b, ahead),
                **_project_status(p, rows, be, c)}
        item["recent"] = P.recent(rows, c.b)
        item["flags"] = item["flags"] + P.diverges(item)
        item["attainment"] = P.attainments(item)
        out.append(item)
    placed, split = P.positions(out)
    for item, position in zip(out, placed):
        item["position"] = position
    buckets = []
    if wanted in ("all", "none") and by_project.get(None):
        buckets = P.buckets(_window_rows(c, by_project[None]))
    scope = [r for r in c.rows if wanted == "all" or r["project_code"] == (None if wanted == "none" else wanted)]
    return {**_base(c), "projects": out, "buckets": buckets, "spend_split": split,
            "forward_months": [to_display_period(m) for m in ahead],
            "programme": P.programme(_window_rows(c, scope), scope, c.b, ahead), "attention": A.portfolio(out)}


def contribution(by: str = "entity", **params) -> dict:
    if by not in ("entity", "project", "matrix"):
        raise SelectionError("by must be entity, project or matrix")
    c = _ctx(params)
    out = SP.contribution(_window_rows(c), by, c.b, c.programme_spend)
    names = {o["business_unit_id"]: o["business_unit_name"] for o in reads.org_units()}
    pnames = {p["project_code"]: p["project_name"] for p in reads.projects()}
    bucket_names = {UNALLOCATED: "Corporate unallocated", SHARED: "Corporate shared project cost",
                    NO_PROJECT: "No project code"}
    rows = []
    for r in out["rows"]:
        item: dict = {}
        if "business_unit_id" in r:
            k = r["business_unit_id"]
            item.update(business_unit_id=k, business_unit_name=bucket_names.get(k) or names.get(k, k))
        if "project_code" in r:
            k = r["project_code"]
            item.update(project_code=k, project_name=bucket_names.get(k) or pnames.get(k, k))
        rows.append({**r, **item})
    return {**_base(c), "by": by, "rows": rows, "total": out["total"]}


def _year_of_window(c: Ctx, through_close: bool = True) -> selection.Selection:
    """The full year the window ends in (last month's year for "last month", last year for "last year").

    ``through_close``: the year's actuals run through the month in close, which the charts show as an estimate;
    off, they stop at the last closed month and the forecast starts with it, as in the headline's full year."""
    return dataclasses.replace(c.sel, window="fy", period=selection.end_month(c.sel), start=None,
                               last_closed=c.sel.close_display if through_close else c.sel.last_closed)


def evolution(**params) -> dict:
    c = _ctx(params)
    fy = _year_of_window(c)
    ms, disp = selection.months(fy), selection.display_months(fy)
    by_month: dict[str, list] = defaultdict(list)
    for r in M.in_months(c.rows, ms["actual"]) + F.rows_for(c.rows, c.b, ms["forecast"]):
        by_month[r["period"]].append(r)
    fc = set(ms["forecast"])
    return {**_base(c), "points": [{"period": shown, "actual": seed not in fc, **H.month_point(by_month[seed])}
                                   for seed, shown in zip(ms["actual"] + ms["forecast"],
                                                          disp["actual"] + disp["forecast"])]}


def _contains_corporate(c: Ctx) -> bool:
    sel = c.sel
    if sel.scope_type == "consolidated":
        return True
    if sel.scope_type == "business_line":
        return any(r["fact_kind"] == "token" and not r["bu_assigned"] for r in c.rows)
    corp = next((o for o in reads.org_units() if o["business_unit_id"] == "BU-900"), None)
    key = {"region": "region", "legal_entity": "legal_entity_id", "business_unit": "business_unit_id"}[sel.scope_type]
    return bool(corp) and corp[key] == sel.scope_id


def _spend_by_month(c: Ctx) -> list[dict]:
    """The full year by month, actuals then forecast, each against its budget and plan: split as the headline's
    full year is, so the months add up to it."""
    fy = _year_of_window(c, through_close=False)
    ms, disp = selection.months(fy), selection.display_months(fy)
    act = M.in_months(c.rows, ms["actual"]) + F.rows_for(c.rows, c.b, ms["forecast"])
    fc = set(ms["forecast"])
    points = SP.spend_by_month(act, c.rows, ms["actual"] + ms["forecast"], c.b)
    return [{**p, "period": shown, "actual": p["period"] not in fc}
            for p, shown in zip(points, disp["actual"] + disp["forecast"])]


def ai_spend(**params) -> dict:
    c = _ctx(params)
    act = _window_rows(c)
    plan = M.in_months(c.rows, c.months["actual"] + c.months["forecast"])
    names = {o["business_unit_id"]: o["business_unit_name"] for o in reads.org_units()}
    pnames = {p["project_code"]: p["project_name"] for p in reads.projects()}
    unallocated = SP.unallocated(act, plan, c.sel.project == "all") if _contains_corporate(c) else None
    out = {**_base(c), **SP.ai_spend(act, plan, c.b),
           "full_year": _fy(c),
           "pct_of_revenue": _pct_of_revenue(c, act),
           "no_project_by_bu": [{**x, "business_unit_name": names.get(x["business_unit_id"], x["business_unit_id"])}
                                for x in SP.no_project_by_bu(act, c.b)],
           "unallocated": unallocated,
           "by_month": _spend_by_month(c),
           "by_project": [{**x, "project_name": pnames.get(x["project_code"], x["project_code"])}
                          for x in SP.spend_by_project(act, plan, c.b)],
           **_model_mix(c)}
    return {**out, "attention": A.spend(out, c.b)}


# the makers' names as they write them (the ledger holds them lowercase); others are title-cased
MAKERS = {"openai": "OpenAI", "anthropic": "Anthropic", "google": "Google", "meta": "Meta", "xai": "xAI",
          "moonshot": "Moonshot AI", "deepseek": "DeepSeek", "zhipu": "Zhipu AI", "alibaba": "Alibaba (Qwen)",
          "mistral": "Mistral AI", "databricks": "Databricks", "other": "Other", MX.UNKNOWN: "Unknown"}


def maker_name(provider: str) -> str:
    return MAKERS.get(provider) or provider.replace("-", " ").title()


_UPPER = {"gpt", "oss", "glm"}


def model_name(model: str | None) -> str:
    """A model's name to read, from its endpoint or model id: "databricks-claude-sonnet-5-5" -> "Claude Sonnet 5.5",
    "databricks-gpt-oss-120b" -> "GPT OSS 120B". The id itself stays on the row (``model``)."""
    if not model:
        return MAKERS[MX.UNKNOWN]
    words: list[str] = []
    for part in model.removeprefix("databricks-").split("-"):
        if words and part.isdigit() and len(part) <= 2 and re.fullmatch(r"[vV]?\d+(\.\d+)?", words[-1]):
            words[-1] += "." + part                                  # "5-5" -> "5.5", "v4-1" -> "V4.1"
        elif part in _UPPER or re.fullmatch(r"\d+b", part):
            words.append(part.upper())                               # "GPT", "120B"
        else:
            words.append(MAKERS.get(part) if not words and part in MAKERS else part[:1].upper() + part[1:])
    return " ".join(words)


def _named(models: list[dict]) -> list[dict]:
    return [{**m, "model_name": model_name(m["model"]),
             "provider_name": maker_name(m["provider"]) if m["provider"] else MAKERS[MX.UNKNOWN]} for m in models]


def _has_models(history: list[dict]) -> bool:
    """The ledger names its models: an industry seeded before the model mix (29 Oct) has none until reseeded."""
    return any(r.get("model") is not None for r in history)


def _model_mix(c: Ctx) -> dict:
    """Token spend by maker and by tier over the window's actual months (never the forecast: it has no model);
    nothing until the ledger names its models, so the tab shows no mix rather than one that is all unknown."""
    act, history = M.in_months(c.rows, c.months["actual"]), c.model_history()
    if not _has_models(history):
        return {}
    return {"by_provider": [{**p, "provider_name": maker_name(p["provider"]), "models": _named(p["models"])}
                            for p in MX.by_provider(act, history, c.b)],
            "by_tier": [{**t, "models": _named(t["models"])} for t in MX.by_tier(act, history, c.b)],
            "mix_baseline": MX.baseline_mix(act, history, c.b), "mix_bands": MX.bands(c.b),
            "mix_move": MX.cheaper_move(act, history, c.b), **_to_date(c)}


def _to_date(c: Ctx) -> dict:
    """The mix covers the window's actual months only: in a window with forecast months (the full year) it is to
    date, not the tab's full-year figure; ``mix_months`` are the display months it covers."""
    return {"mix_to_date": bool(c.months["forecast"]), "mix_months": c.disp["actual"]}


def mix_simulation(mix: str | None = None, **params) -> dict:
    """The window's token spend and return if its movable tokens were split ``mix`` (None: today's mix)."""
    c = _ctx(params)
    target = selection.parse_mix(mix) if mix else None
    act, history = M.in_months(c.rows, c.months["actual"]), c.model_history()
    why = MX.unavailable(act, history, c.b) if _has_models(history) else "no_data"
    if why:
        return {**_base(c), "simulated": False, "na": why, **_to_date(c)}
    # the low-base caveat against the programme over the same (actual) months
    programme = (lambda: M.token_spend(M.in_months(c.programme_rows(), c.months["actual"])))
    try:
        out = MX.simulate_mix(act, history, target, c.b, programme)
    except MX.MixError as e:
        raise SelectionError(str(e)) from e
    return {**_base(c), "simulated": True, **out, **_to_date(c)}


def _claims(c: Ctx) -> list[dict]:
    # by the period a claim counts in (a late decision counts in the month it was made), as the facts do
    return reads.benefit_rows(selection.where(c.sel, ALIAS["b"], "b.project_code", period_col="b.counted_period",
                                              periods=c.months["actual"]))


def benefits(**params) -> dict:
    c = _ctx(params)
    act = M.in_months(c.rows, c.months["actual"])           # realised claims only: no forecast here
    real = [r for r in _claims(c) if r["scenario"] == "realised"]
    flagged = [{**{k: r[k] for k in ("benefit_id", "project_code", "business_unit_id", "benefit_type",
                                    "evidence_level", "benefit_amount", "affected_account", "baseline_amount",
                                    "flag_reason", "validation_status")},
                "period": to_display_period(r["period"]), "benefit_id": _display_id(r["benefit_id"])}
               for r in real if r["flagged"]]
    by_month = [{**m, "period": to_display_period(m["period"])}
                for m in BN.by_month(c.rows, act, c.b, c.months["actual"])]
    out = {**_base(c), **BN.figures(act, real, c.b), "flagged": flagged, "by_month": by_month}
    out["validation"]["pending_in_close"] = BN.pending_in_close(c.rows, c.b, c.months["actual"])
    names = {p["project_code"]: p["project_name"] for p in reads.projects()}
    return {**out, "attention": A.benefits(out, names, c.b)}


def _to_display(row: dict, periods: tuple[str, ...], dates: tuple[str, ...] = ()) -> dict:
    out = dict(row)
    for k in periods:
        if out.get(k):
            out[k] = to_display_period(out[k])
    off = month_offset()
    for k in dates:
        if out.get(k) and off:
            out[k] = shift_date(date.fromisoformat(str(out[k])[:10]), off).isoformat()
    if row.get("prior_period") and out.get("description"):
        out["description"] = out["description"].replace(f"(usage {row['prior_period']})",
                                                        f"(usage {out['prior_period']})")
    for k in ("je_id", "reverses_je_id", "benefit_id"):
        if out.get(k):
            out[k] = _display_id(out[k])
    return out


_ID_PERIOD = re.compile(r"(?<![0-9])(\d{4}-(?:0[1-9]|1[0-2]))(?!\d)(?!-\d)")   # a month, never part of a date


def _display_id(value: str) -> str:
    """Natural-key ids carry months: show them in the display calendar, like every other month."""
    return _ID_PERIOD.sub(lambda m: to_display_period(m.group(1)), value)


def _export_rows(c: Ctx) -> dict:
    ms = c.months["actual"]
    ledger = reads.ledger_rows(selection.where(c.sel, ALIAS["l"], "l.project_code", period_col="l.period",
                                               periods=ms))
    journals = reads.journal_rows(selection.where(c.sel, ALIAS["j"], None, period_col="j.period", periods=ms))
    return {"ledger": [_to_display(r, ("period", "usage_period")) for r in ledger],
            "journals": [_to_display(r, ("period", "ledger_period", "prior_period"), ("entry_date",))
                         for r in journals]}


def _export_note(c: Ctx, data: dict) -> str:
    if c.sel.project == "all":
        return JOURNAL_NOTE
    selected = sum(r["amount_usd"] or 0 for r in data["ledger"])
    what = "the no-project spend" if c.sel.project == "none" else f"project {c.sel.project}"
    return (f"Proposed journals carry entity x business line x account, not project: they cover the "
            f"entity selection, while the ledger rows cover {what} (${selected:,.2f}). " + JOURNAL_NOTE)


def export(dataset: str | None = None, format: str = "json", **params):
    """JSON (both datasets, for the browser's XLSX) or CSV of one dataset."""
    if format not in ("json", "csv"):
        raise SelectionError("format must be json or csv")
    if format == "csv" and dataset not in ("journals", "ledger"):
        raise SelectionError("dataset must be journals or ledger for CSV")
    c = _ctx(params)
    data = _export_rows(c)
    if format == "json":
        return {**_base(c), **data, "note": _export_note(c, data)}
    rows = data[dataset]
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    sel = c.sel
    parts = ("ai_roi", dataset, sel.scope_id if sel.scope_type != "consolidated" else "all",
             sel.project if sel.project != "all" else "", sel.window, sel.start or "", sel.period)
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", "_".join(x for x in parts if x)).strip("-")
    return buf.getvalue(), f"{name}.csv"


def methodology(**params) -> dict:
    c = _ctx(params)
    act = M.in_months(c.rows, c.months["actual"])
    s, p = c.s, c.s.params
    flagged = sum(1 for r in _claims(c) if r["scenario"] == "realised" and r["flagged"])
    return {**_base(c),
            "parameters": {"materiality_usd": p.materiality_usd, "project_cost_coverage_threshold": p.coverage_threshold,
                           "close_day": s.close_day, "open_period": to_display_period(s.open_period),
                           "pricing_basis": s.pricing_basis, "price_multiplier": s.price_multiplier,
                           "low_base_share": p.low_base_share, "params_applied_at": s.params_applied_at,
                           "status": {"on_track_min_plan_ratio": p.on_track_min_plan_ratio,
                                      "at_risk_max_plan_ratio": p.at_risk_max_plan_ratio,
                                      "at_risk_net_return_months": p.at_risk_net_return_months,
                                      "min_months_live": p.min_months_live, "ramp_up_months": p.ramp_up_months,
                                      "build_watch_overrun": p.build_watch_overrun,
                                      "build_at_risk_overrun": p.build_at_risk_overrun,
                                      "min_evidence_share": p.min_evidence_share,
                                      "as_at": c.sel.close_display},
                           "targets": {**_targets(), "mix": SP.target_mix(act, _own_targets(), c.b)}},
            "data_quality": H.data_quality(act, flagged)}


def _explained() -> tuple[settings.Settings, dict]:
    """The industry's settings, and what the explanations are rendered with."""
    s = settings.load()
    return s, {"close_day": s.close_day, "price_multiplier": s.price_multiplier, "targets": _targets()}


def definitions() -> dict:
    """The tips, n/a reasons and Methodology, at the industry's configured parameters (copy placeholders kept for
    the browser). Not window-scoped: the browser fetches them once per industry."""
    s, kw = _explained()
    return {"available": True, **X.render_definitions(s.params, **kw)}


def reference() -> dict:
    """The calculation reference at the industry's parameters: sections for the panel, Markdown for the download."""
    s, kw = _explained()
    sections = X.reference_sections(s.params, **kw)
    return {"available": True, "sections": sections, "params_applied_at": s.params_applied_at,
            "markdown": X.reference_markdown(sections, applied_at=s.params_applied_at)}


def _targets() -> dict:
    """The return targets as set, as returns on token spend (the table's $ per $1 of spend, less the $1)."""
    rows = reads.targets()
    default = next((r["target_ratio"] for r in rows if r["target_level"] == "default"), None)
    names = {**{o["business_unit_id"]: o["business_unit_name"] for o in reads.org_units()},
             **{p["project_code"]: p["project_name"] for p in reads.projects()}}
    def pick(level: str) -> list[dict]:      # the industry's own units and projects, by name
        return [{"key": r["target_key"], "name": names[r["target_key"]], "return": SP.target_return(r["target_ratio"])}
                for r in rows if r["target_level"] == level and r["target_key"] in names]
    return {"default_return": None if default is None else SP.target_return(default),
            "business_units": pick("business_unit"), "projects": pick("project"),
            "rule": "each dollar of token spend carries its project's target, else its entity's, else "
                    "the default; any wider scope is their roll-up, weighted by token spend"}


def _own_targets() -> set[str]:
    """Projects with a target of their own (it replaces their units' for their spend)."""
    return {r["target_key"] for r in reads.targets() if r["target_level"] == "project"}


def asset_links() -> dict | None:
    """The industry's Genie space and AI/BI dashboard (``AI_ROI_{GENIE,DASHBOARD}_URL_<INDUSTRY>``), once
    cutover has put v2's ``mv_ai_roi`` under them; before that they still answer on v1."""
    if not reads.released():
        return None
    ind = current_industry().upper()
    links = {"genie": os.environ.get(f"AI_ROI_GENIE_URL_{ind}") or AI_ROI_GENIE_URL,
             "dashboard": os.environ.get(f"AI_ROI_DASHBOARD_URL_{ind}") or AI_ROI_DASHBOARD_URL}
    return links if any(links.values()) else None


def selection_options() -> dict:
    s = settings.load()
    regions: dict[str, dict] = {}
    for o in reads.org_units():
        reg = regions.setdefault(o["region"], {"region": o["region"], "legal_entities": {}})
        le = reg["legal_entities"].setdefault(o["legal_entity_id"], {
            "legal_entity_id": o["legal_entity_id"], "legal_entity_name": o["legal_entity_name"],
            "business_units": []})
        le["business_units"].append({"business_unit_id": o["business_unit_id"],
                                     "business_unit_name": o["business_unit_name"]})
    # where each project has figures: the project picker greys out the projects the chosen entity has none for
    units: dict[str, tuple[set, set]] = {}
    for r in reads.project_units():
        bus, lines = units.setdefault(r["project_code"], (set(), set()))
        bus.add(r["business_unit_id"])
        lines.add(r["business_line"])

    def where(code: str, i: int) -> list[str]:
        return sorted(x for x in units.get(code, (set(), set()))[i] if x)
    projects = [{"project_code": p["project_code"], "project_name": p["project_name"],
                 "launch_period": to_display_period(p["launch_period"]), "has_project_cost": bool(p["has_project_cost"]),
                 "business_units": where(p["project_code"], 0), "business_lines": where(p["project_code"], 1)}
                for p in reads.projects()]
    start = reads.data_start()
    return {"available": True, "units": UNITS,
            "regions": [{**r, "legal_entities": list(r["legal_entities"].values())} for r in regions.values()],
            "business_lines": reads.business_lines(), "projects": projects,
            "close_period": to_display_period(s.open_period),
            "last_closed": selection.last_closed_of(s.open_period, start),
            "first_period": to_display_period(start) if start else None,
            "windows": list(selection.WINDOWS), "compares": list(selection.COMPARES),
            "links": asset_links()}
