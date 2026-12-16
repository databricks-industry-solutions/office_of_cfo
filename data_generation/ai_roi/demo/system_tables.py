"""Synthetic Unity Gateway / billing system tables and the truth ledger for one industry.

Top-down: monthly cost targets per model service and PT endpoint (from the
industry's revenue and scale) -> billing / external-spend / request rows ->
the ledger the portable SQL must reproduce (``ai_roi_truth_ledger``).

Shapes follow the real tables (pinned in ``schemas.SYSTEM_TABLES``). The grain
is coarser than real (hosted and external rows daily, PT hourly); the SQL is
grain-agnostic.
"""
from __future__ import annotations

import hashlib
import uuid
from collections import defaultdict

import numpy as np
import pandas as pd

from ..schemas import AI_ROI_TABLES, SYSTEM_TABLES
from .catalogue import ANTHROPIC_SKU, GOOGLE_SKU, MODELS, PT_SKU, XAI_SKU
from .gl import annual_revenue
from .profiles import PROFILES, AiRoiProfile, ModelService, PTEndpoint, Project

PERIODS = [f"{y}-{m:02d}" for y in (2024, 2025, 2026) for m in range(1, 13)
           if "2024-07" <= f"{y}-{m:02d}" <= "2026-06"]
OPEN_PERIOD = "2026-06"
CLOSE_MONTH = "2026-07"      # "today": the open period is being closed
CORRECTED_PERIOD = "2026-02"
# Services with no project behind them (early experimentation) start with the GL, so the module's
# history is the rest of the app's 24 months and every window has a full prior year to compare with.
# Projects launch from 2024-10, keeping each one's pre-AI baseline quarter inside the GL.
DEFAULT_START = PERIODS[0]
CLOUD = "AWS"
TAG_BU, TAG_LINE = "business_unit", "business_line"
UNALLOCATED = ("BU-900", "Shared Services")
OUTPUT_RATIO = 0.25          # output tokens per input token
REQUEST_ROWS = 90_000        # sampled pay-per-token / external requests per industry
PT_ROUTED_SHARE = 0.35       # share of a serving service's requests routed to its PT endpoint once live
PT_START = {"dedicated": "2025-01", "shared": "2025-04"}
CORRECTION_SIZE = 1.2        # erroneous Feb charge, as a multiple of the open-period cell it lands in
CORRECTION_KEEP = 0.10       # share of the erroneous charge the restatement keeps

BASE_DBU_PRICE = 0.07
# (sku, start, end, USD per DBU): one price cut on the Anthropic SKU in 2025-10
LIST_PRICES = [
    (ANTHROPIC_SKU, "2024-01-01", "2025-10-01", 0.070),
    (ANTHROPIC_SKU, "2025-10-01", None, 0.065),
    (GOOGLE_SKU, "2013-01-01", None, 0.070),
    (XAI_SKU, "2013-01-01", None, 0.070),
    (PT_SKU, "2013-01-01", None, 0.070),
]
# assumed: the real destination_type for PT traffic is not visible in the reference workspace
PT_DESTINATION_TYPE = "PROVISIONED_THROUGHPUT_ENDPOINT"

_CACHE: dict[tuple, dict[str, pd.DataFrame]] = {}


# --- helpers -------------------------------------------------------------------
def _seed(industry: str) -> int:
    return int(hashlib.sha256(f"ai-roi-v2:{industry}".encode()).hexdigest()[:8], 16)


def _uid(*parts) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "ai-roi-v2/" + "/".join(map(str, parts))))


def _idx(period: str) -> int:
    return PERIODS.index(period)


def _ramp(start: str, period: str) -> float:
    if period < start:
        return 0.0
    return ((_idx(period) - _idx(start) + 1) / (_idx(OPEN_PERIOD) - _idx(start) + 1)) ** 1.2


def _month_days(period: str) -> pd.DatetimeIndex:
    start = pd.Timestamp(f"{period}-01", tz="UTC")
    return pd.date_range(start, start + pd.offsets.MonthEnd(0), freq="D")


def _price(sku: str, ts: pd.Timestamp) -> float:
    for s, start, end, price in LIST_PRICES:
        if s == sku and pd.Timestamp(start, tz="UTC") <= ts and (end is None or ts < pd.Timestamp(end, tz="UTC")):
            return price
    raise KeyError(f"no list price for {sku} at {ts}")


def _service_tags(svc: ModelService, key: str) -> dict[str, str]:
    tags = {TAG_BU: svc.tag_bu, TAG_LINE: svc.tag_line, key: svc.tag_project}
    return {k: v for k, v in tags.items() if v}


def _pt_tags(ep: PTEndpoint, key: str) -> dict[str, str]:
    tags = {TAG_BU: ep.tag_bu, key: ep.tag_project}
    return {k: v for k, v in tags.items() if v}


def _req_tags(mix_key: tuple, key: str) -> dict[str, str]:
    bu, line, proj = mix_key
    return {k: v for k, v in ((TAG_BU, bu), (TAG_LINE, line), (key, proj)) if v}


def _start(svc: ModelService, projects: dict[str, Project]) -> str:
    codes = [svc.tag_project] + [k[2] for k in (svc.request_tag_mix or {})]
    launches = [projects[c].launch_period for c in codes if c in projects]
    return min(launches) if launches else DEFAULT_START


def resolve(svc_tags: dict, req_tags: dict, projects: dict[str, Project], key: str):
    """Attribution rule (spec "Attribution"): service tags, then request tags, then not assigned.

    Returns (bu, line, project, bu_assigned, project_assigned, account, method). The demo's
    BU and business-line tags are valid by construction; the SQL also rejects unknown ones.
    """
    bu = svc_tags.get(TAG_BU) or req_tags.get(TAG_BU)
    line = svc_tags.get(TAG_LINE) or req_tags.get(TAG_LINE)
    proj = svc_tags.get(key) or req_tags.get(key)
    if proj not in projects:
        proj = None                                   # unknown code -> the BU's "no project code" bucket
    if not bu:
        bu, line = UNALLOCATED
    elif not line:
        line = projects[proj].business_line if proj else "Shared Services"
    bu_assigned, project_assigned = bool(svc_tags.get(TAG_BU) or req_tags.get(TAG_BU)), bool(proj)
    account = "50000" if proj and projects[proj].customer_facing else "67000"
    from_request = ((not svc_tags.get(TAG_BU) and bool(req_tags.get(TAG_BU)))
                    or (bu_assigned and not svc_tags.get(TAG_LINE) and bool(req_tags.get(TAG_LINE)))
                    or (not svc_tags.get(key) and bool(req_tags.get(key)) and project_assigned))
    if not bu_assigned and not project_assigned:
        method = "unassigned"
    else:
        method = "request_share" if from_request else "service_tag"     # a request tag supplied a value
    return bu, line, proj, bu_assigned, project_assigned, account, method


# --- cost targets ----------------------------------------------------------------
def _cost_plan(p: AiRoiProfile, gl_agg: pd.DataFrame, rng: np.random.Generator):
    """Monthly USD per pay-per-token service and per PT endpoint."""
    projects = {pr.code: pr for pr in p.projects}
    close_monthly = p.scale.token_pct_revenue * annual_revenue(gl_agg, OPEN_PERIOD) / 12
    ppt_close = (1 - p.scale.pt_share) * close_monthly

    # reweight so customer-facing spend (incl. the dedicated PT endpoint) hits the target share
    def is_cf(svc: ModelService) -> bool:
        return bool(svc.tag_project and projects[svc.tag_project].customer_facing)
    ded_pt = sum(e.capacity_share for e in p.pt_endpoints
                 if e.tag_project and projects[e.tag_project].customer_facing)
    cf_frac = (p.scale.customer_facing_share * close_monthly - p.scale.pt_share * close_monthly * ded_pt) / ppt_close
    cf_frac = min(max(cf_frac, 0.05), 0.9)
    w_cf = sum(s.weight for s in p.services if is_cf(s))
    w_other = sum(s.weight for s in p.services if not is_cf(s))
    weights = {s.name: s.weight / w_cf * cf_frac if is_cf(s) else s.weight / w_other * (1 - cf_frac)
               for s in p.services}

    # then steer the no-project share: scale the internal services that carry no-project traffic
    def no_project_frac(svc: ModelService) -> float:
        if svc.tag_project:
            return 0.0
        if not svc.request_tag_mix:
            return 1.0
        return sum(v for (_, _, code), v in svc.request_tag_mix.items() if code not in projects)
    carriers = [s for s in p.services if not is_cf(s) and no_project_frac(s) > 0]
    others = [s for s in p.services if not is_cf(s) and no_project_frac(s) == 0]
    target = p.scale.no_project_share * close_monthly * 0.9      # shared PT adds a little more
    k = target / (ppt_close * sum(weights[s.name] * no_project_frac(s) for s in carriers))
    rest = (1 - cf_frac) - k * sum(weights[s.name] for s in carriers)
    w_others = sum(weights[s.name] for s in others)
    k_others = max(rest, 0.2 * w_others) / w_others
    for s in carriers:
        weights[s.name] *= k
    for s in others:
        weights[s.name] *= k_others

    ppt = {s.name: {per: ppt_close * weights[s.name] * _ramp(_start(s, projects), per)
                    * float(rng.lognormal(0, 0.05)) for per in PERIODS} for s in p.services}
    ytd = [per for per in PERIODS if per >= "2026-01"]
    pt_monthly = p.scale.pt_share / (1 - p.scale.pt_share) * np.mean([sum(ppt[s][per] for s in ppt) for per in ytd])
    pt = {}
    for e in p.pt_endpoints:
        start = PT_START["dedicated" if e.tag_project else "shared"]
        pt[e.endpoint_id] = {per: pt_monthly * e.capacity_share if per >= start else 0.0 for per in PERIODS}
    return ppt, pt


# --- builders ------------------------------------------------------------------
def build_system_tables(industry: str, gl_agg: pd.DataFrame, grouping_tag_key: str = "project_code",
                        business_line_map: dict[str, str] | None = None,
                        cache: bool = True) -> dict[str, pd.DataFrame]:
    """``sys_*`` frames + ``ai_roi_truth_ledger`` for one industry (deterministic)."""
    if business_line_map is None:
        from industry_profiles import profile  # demo-only; the portable SQL gets the map as a parameter
        business_line_map = profile(industry)["business_line"]
    ck = (industry, id(gl_agg), len(gl_agg), grouping_tag_key, tuple(sorted(business_line_map.items())))
    if cache and ck in _CACHE:
        return {k: v.copy() for k, v in _CACHE[ck].items()}
    out = _Builder(industry, gl_agg, grouping_tag_key, business_line_map).build()
    if cache:
        _CACHE[ck] = out
        return {k: v.copy() for k, v in out.items()}
    return out


class _Builder:
    def __init__(self, industry: str, gl_agg: pd.DataFrame, key: str, bl_map: dict[str, str]):
        self.ind, self.key, self.bl_map = industry, key, bl_map
        self.p = PROFILES[industry]
        self.projects = {pr.code: pr for pr in self.p.projects}
        self.services = {s.name: s for s in self.p.services}
        self.rng = np.random.default_rng(_seed(industry))
        self.ppt, self.pt = _cost_plan(self.p, gl_agg, self.rng)
        self.billing: list[dict] = []
        self.external: list[dict] = []
        self.requests: list[dict] = []
        self.ledger: list[tuple] = []
        total = sum(sum(m.values()) for m in self.ppt.values())
        self.rows_per_usd = REQUEST_ROWS / total
        self.pt_of = {svc: e for e in self.p.pt_endpoints for svc in e.served_by}
        # PT traffic tokens per endpoint x period x (merged service tags, request tags)
        self.pt_tokens: dict[tuple, float] = defaultdict(float)

    # ledger row: (period, usage_period, bu, line, project, bu_assigned, project_assigned,
    #              account, source, method, model_service, model, provider, tokens, amount)
    def _book(self, period, usage_period, resolved, source, service, model, tokens, amount):
        bu, line, proj, bu_a, proj_a, account, method = resolved
        maker = MODELS[model].maker if model else None
        self.ledger.append((period, usage_period, bu, self.bl_map.get(line, line), proj, bu_a, proj_a,
                            account, source, method, service, model, maker, tokens, amount))

    def _mix_shares(self, svc: ModelService) -> tuple[list[tuple], np.ndarray]:
        keys = list(svc.request_tag_mix)
        base = np.array([svc.request_tag_mix[k] for k in keys])
        return keys, self.rng.dirichlet(base * 400)

    def _token_rows(self, n: int, total_tokens: float) -> np.ndarray:
        w = self.rng.lognormal(0, 0.6, n)
        return np.maximum(1, np.round(w / w.sum() * total_tokens)).astype(np.int64)

    def _requests(self, svc: ModelService, period: str, n: int, total_tokens: float, keys, shares,
                  destination: tuple[str, str, str]):
        """Sampled requests for one service-month; returns token totals per request-tag key."""
        dest_type, dest_name, dest_id = destination
        tokens = self._token_rows(n, total_tokens)
        picks = (self.rng.choice(len(keys), size=n, p=shares) if keys else np.zeros(n, dtype=int))
        days = _month_days(period)
        offsets = self.rng.uniform(0, len(days) * 86400, n)
        failed = self.rng.random(n) < 0.01
        svc_tags = _service_tags(svc, self.key)
        per_key: dict[tuple, int] = defaultdict(int)
        for i in range(n):
            mix_key = keys[picks[i]] if keys else (None, None, None)
            req = _req_tags(mix_key, self.key)
            ok = not failed[i]
            tin = int(tokens[i] / (1 + OUTPUT_RATIO)) if ok else None
            tout = int(tokens[i]) - tin if ok else None
            if ok:
                per_key[mix_key] += tin + tout
            self.requests.append({
                "request_id": _uid(self.ind, svc.name, period, dest_id, i),
                "event_time": days[0] + pd.Timedelta(microseconds=int(offsets[i] * 1e6)),
                "endpoint_id": _uid("svc", svc.name), "endpoint_name": svc.name, "endpoint_tags": svc_tags,
                "destination_type": dest_type, "destination_name": dest_name, "destination_model": svc.model,
                "requester": f"{(req.get(TAG_BU) or svc.tag_bu or 'shared').lower()}-app@{self.p.prefix}.example.com",
                "requester_type": "SERVICE_PRINCIPAL", "api_type": "chat/completions",
                "request_tags": req,
                "input_tokens": tin, "output_tokens": tout, "total_tokens": (tin + tout) if ok else None,
                "token_details": {"cache_read_input_tokens": int(tin * 0.1) if ok else None,
                                  "cache_creation_input_tokens": 0 if ok else None,
                                  "output_reasoning_tokens": 0 if ok else None},
                "status_code": 200 if ok else 429, "latency_ms": int(self.rng.gamma(4, 300)),
                "service_type": "MODEL_SERVICE", "service_id": _uid("svc", svc.name), "service_name": svc.name,
                "service_tags": svc_tags,
            })
        return per_key

    def _hosted(self, svc: ModelService):
        m = MODELS[svc.model]
        sku, dbu_in, dbu_out = m.sku, m.usd_in / BASE_DBU_PRICE, m.usd_out / BASE_DBU_PRICE
        svc_tags = _service_tags(svc, self.key)
        ep = self.pt_of.get(svc.name)
        for period in PERIODS:
            cost = self.ppt[svc.name][period]
            if cost <= 0:
                continue
            days = _month_days(period)
            w = self.rng.gamma(20, 1, len(days))
            dbus = 0.0
            for day, share in zip(days, w / w.sum()):
                dbu = cost * share / _price(sku, day)
                dbus += dbu
                self.billing.append(self._billing_row(svc.name, sku, day, day + pd.Timedelta(days=1), dbu,
                                                      svc_tags, gateway=True, model=svc.model))
            tokens = dbus * 1e6 / (dbu_in + OUTPUT_RATIO * dbu_out) * (1 + OUTPUT_RATIO)
            n = max(30, round(cost * self.rows_per_usd))
            keys, shares = self._mix_shares(svc) if svc.request_tag_mix else ([], None)
            per_key = self._requests(svc, period, n, tokens, keys, shares,
                                     ("PAY_PER_TOKEN_FOUNDATION_MODEL", svc.model, _uid("model", svc.model)))
            self._split(period, period, svc_tags, per_key, cost, "hosted", svc.name, svc.model, bool(keys))
            if ep and period >= PT_START["dedicated" if ep.tag_project else "shared"]:
                n_pt = max(10, round(n * PT_ROUTED_SHARE / (1 - PT_ROUTED_SHARE)))
                pt_keys = self._requests(svc, period, n_pt, tokens * PT_ROUTED_SHARE / (1 - PT_ROUTED_SHARE),
                                         keys, shares, (PT_DESTINATION_TYPE, ep.endpoint_id, _uid("pt", ep.endpoint_id)))
                for mix_key, tok in pt_keys.items():
                    self.pt_tokens[(ep.endpoint_id, period, svc.name, mix_key)] += tok

    def _split(self, period, usage_period, svc_tags, per_key, cost, source, service, model, split):
        """Book a service-month's cost by token share of its request-tag groups (or whole, if unsplit)."""
        if not split:
            self._book(period, usage_period, resolve(svc_tags, {}, self.projects, self.key),
                       source, service, model, sum(per_key.values()) or None, cost)
            return
        total = sum(per_key.values())
        for mix_key, tok in per_key.items():
            req = _req_tags(mix_key, self.key)
            self._book(period, usage_period, resolve(svc_tags, req, self.projects, self.key),
                       source, service, model, tok, cost * tok / total)

    def _billing_row(self, name, sku, start, end, qty, tags, gateway: bool, model=None, record_type="ORIGINAL",
                     ingestion=None, pt_offering=False):
        ep_id = _uid("pt", name) if pt_offering else _uid("svc", name)
        return {
            "record_id": _uid(self.ind, "billing", name, start.isoformat(), record_type),
            "sku_name": sku, "cloud": CLOUD,
            "usage_start_time": start, "usage_end_time": end, "usage_date": start.date(),
            "custom_tags": dict(tags), "usage_unit": "DBU", "usage_quantity": qty,
            "usage_metadata": {"endpoint_name": name, "endpoint_id": ep_id,
                               "ai_gateway": ({"endpoint_name": name, "endpoint_id": ep_id,
                                               "destination_id": _uid("model", model),
                                               "destination_model": model} if gateway else None)},
            "record_type": record_type,
            "ingestion_date": (ingestion or (start + pd.Timedelta(days=1))).date(),
            "billing_origin_product": "MODEL_SERVING",
            "product_features": {"serving_type": "FOUNDATION_MODEL",
                                 "model_serving": {"offering_type": "PROVISIONED_THROUGHPUT" if pt_offering else None}},
            "usage_type": "COMPUTE_TIME" if pt_offering else "TOKEN",
        }

    def _external(self, svc: ModelService):
        m = MODELS[svc.model]
        provider, usd_in, usd_out = m.maker, m.usd_in, m.usd_out
        svc_tags = _service_tags(svc, self.key)
        for period in PERIODS:
            cost = self.ppt[svc.name][period]
            if cost <= 0:
                continue
            keys, shares = self._mix_shares(svc) if svc.request_tag_mix else ([(None, None, None)], np.array([1.0]))
            # the gateway's requests: their tokens, per request-tag group, are the ledger's (cost is not split by them)
            tokens = cost / (usd_in + OUTPUT_RATIO * usd_out) * 1e6 * (1 + OUTPUT_RATIO)
            n = max(30, round(cost * self.rows_per_usd))
            per_key = self._requests(svc, period, n, tokens, keys if svc.request_tag_mix else [], shares
                                     if svc.request_tag_mix else None,
                                     ("EXTERNAL_FOUNDATION_MODEL", svc.model, _uid("model", svc.model)))
            days = _month_days(period)
            for mix_key, share in zip(keys, shares):
                req = _req_tags(mix_key, self.key)
                w = self.rng.gamma(20, 1, len(days))
                for day, d_share in zip(days, w / w.sum()):
                    self.external.append({
                        "record_id": _uid(self.ind, "ext", svc.name, day.isoformat(), mix_key),
                        "usage_date": day.date(), "usage_start_time": day, "usage_end_time": day + pd.Timedelta(days=1),
                        "ingestion_date": (day + pd.Timedelta(days=1)).date(),
                        "usage_metadata": {"provider": provider, "model": svc.model,
                                           "endpoint_id": _uid("svc", svc.name), "endpoint_name": svc.name,
                                           "destination_id": _uid("model", svc.model), "destination_name": svc.model},
                        "custom_tags": {"endpoint_tags": dict(svc_tags), "request_tags": req},
                        "usage_unit": "USD", "usage_quantity": cost * share * d_share,
                    })
                self._book(period, period, resolve(svc_tags, req, self.projects, self.key),
                           "external", svc.name, svc.model, per_key.get(mix_key) or None, cost * share)

    def _pt(self, ep: PTEndpoint):
        tags = _pt_tags(ep, self.key)
        price = _price(PT_SKU, pd.Timestamp("2026-01-01", tz="UTC"))
        for period in PERIODS:
            cost = self.pt[ep.endpoint_id][period]
            if cost <= 0:
                continue
            hours = pd.date_range(_month_days(period)[0], periods=len(_month_days(period)) * 24, freq="h")
            dbu_h = cost / len(hours) / price
            for h in hours:
                self.billing.append(self._billing_row(ep.endpoint_id, PT_SKU, h, h + pd.Timedelta(hours=1), dbu_h,
                                                      tags, gateway=False, pt_offering=True))
            traffic = {k: v for k, v in self.pt_tokens.items() if k[0] == ep.endpoint_id and k[1] == period}
            # the endpoint's model is what its traffic was served by (one model per endpoint); none without traffic
            model = self.services[ep.served_by[0]].model if traffic else None
            if ep.tag_project or not traffic:
                # dedicated, or shared with no traffic: the endpoint's own tags (else unallocated)
                self._book(period, period, resolve(tags, {}, self.projects, self.key), "pt",
                           ep.endpoint_id, model, sum(traffic.values()) or None, cost)
                continue
            total = sum(traffic.values())
            for (_, _, svc_name, mix_key), tok in traffic.items():
                merged = {**_service_tags(self.services[svc_name], self.key), **tags}   # PT tags win
                self._book(period, period,
                           resolve(merged, _req_tags(mix_key, self.key), self.projects, self.key),
                           "pt", ep.endpoint_id, model, tok, cost * tok / total)

    def _correction(self):
        """An erroneous charge in a closed month, retracted and restated during the open period's close."""
        # a dedicated hosted service not routed to PT: its open-period cell holds only its own spend
        svc = next(s for s in self.p.services if s.kind == "hosted" and s.tag_bu and s.tag_project
                   and not s.request_tag_mix and s.name not in self.pt_of)
        sku = MODELS[svc.model].sku
        tags = _service_tags(svc, self.key)
        resolved = resolve(tags, {}, self.projects, self.key)
        bu, line = resolved[0], self.bl_map.get(resolved[1], resolved[1])
        cell = sum(r[-1] for r in self.ledger if r[0] == OPEN_PERIOD and r[2] == bu and r[3] == line
                   and r[7] == resolved[5])
        start = pd.Timestamp(f"{CORRECTED_PERIOD}-14", tz="UTC")
        end = start + pd.Timedelta(days=1)
        wrong = CORRECTION_SIZE * cell
        qty = wrong / _price(sku, start)
        ingested = pd.Timestamp(f"{CLOSE_MONTH}-03", tz="UTC")       # arrives during the open period's close
        self.billing.append(self._billing_row(svc.name, sku, start, end, qty, tags, True, svc.model,
                                              "ORIGINAL", ingestion=end))
        self.billing.append(self._billing_row(svc.name, sku, start, end, -qty, tags, True, svc.model,
                                              "RETRACTION", ingestion=ingested))
        self.billing.append(self._billing_row(svc.name, sku, start, end, qty * CORRECTION_KEEP, tags, True,
                                              svc.model, "RESTATEMENT", ingestion=ingested))
        self._book(CORRECTED_PERIOD, CORRECTED_PERIOD, resolved, "hosted", svc.name, svc.model, None, wrong)
        self._book(OPEN_PERIOD, CORRECTED_PERIOD, resolved, "hosted", svc.name, svc.model, None,
                   -wrong * (1 - CORRECTION_KEEP))

    def _list_prices(self) -> pd.DataFrame:
        return pd.DataFrame([{
            "price_start_time": pd.Timestamp(start, tz="UTC"),
            "price_end_time": pd.Timestamp(end, tz="UTC") if end else None,
            "sku_name": sku, "cloud": CLOUD, "currency_code": "USD", "usage_unit": "DBU",
            "pricing": {"default": price, "effective_list": {"default": price}},
        } for sku, start, end, price in LIST_PRICES])

    def build(self) -> dict[str, pd.DataFrame]:
        for svc in self.p.services:
            (self._hosted if svc.kind == "hosted" else self._external)(svc)
        for ep in self.p.pt_endpoints:
            self._pt(ep)
        self._correction()

        def frame(rows, table):
            return pd.DataFrame(rows, columns=[c.name for c in SYSTEM_TABLES[table]])

        cols = [c.name for c in AI_ROI_TABLES["ai_roi_truth_ledger"]]
        led = pd.DataFrame(self.ledger, columns=cols)
        keys = [c for c in cols if c not in ("tokens", "amount_usd")]
        led = (led.groupby(keys, dropna=False, as_index=False)
                  .agg(tokens=("tokens", lambda s: s.sum(min_count=1)), amount_usd=("amount_usd", "sum")))
        led["amount_usd"] = led.amount_usd.round(2)
        led["tokens"] = led.tokens.astype("Int64")
        led = led[cols].sort_values(keys, ignore_index=True, na_position="first")
        return {
            "sys_ai_gateway_usage": frame(self.requests, "ai_gateway_usage"),
            "sys_billing_usage": frame(self.billing, "billing_usage"),
            "sys_list_prices": frame(self._list_prices().to_dict("records"), "list_prices"),
            "sys_external_model_spend": frame(self.external, "external_model_spend"),
            "ai_roi_truth_ledger": led,
        }
