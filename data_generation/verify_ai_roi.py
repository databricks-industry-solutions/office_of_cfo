"""Post-seed verification of the AI ROI module (v2). Read only; exits non-zero on any failed check.

    uv run --with databricks-sdk --with pyyaml python data_generation/verify_ai_roi.py \
        --profile <profile> [industries...] [--since 2026-10-21T08:00:00Z]

``--since``: the isolation check fails if any table outside ``ai_roi_*`` / ``sys_*``
in the industry's schemas changed after this time (set it to just before the seed).
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

CATALOG = os.environ.get("CFO_CATALOG", "office_of_cfo")
CONTROL_ACCOUNTS = ("20000", "11000", "22000", "12000", "10100", "10200")
LEDGER_KEYS = "period, business_unit_id, business_line, project_code, account_code, source"
CELL = "period, business_unit_id, business_line, account_code"
READ_ONLY = re.compile(r"^\s*(SELECT|WITH|SHOW|DESCRIBE)\b", re.I)


def null_safe(cols: str, a: str = "a", b: str = "b") -> str:
    """Join on every key, NULLs included (USING drops the no-project rows)."""
    return " AND ".join(f"{a}.{c.strip()} <=> {b}.{c.strip()}" for c in cols.split(","))


def checks(industry: str, since: str | None) -> list[tuple[str, str, str]]:
    """(name, SQL returning one number, expectation) — 'zero' or 'positive'."""
    raw, serving = f"{CATALOG}.{industry}_raw", f"{CATALOG}.{industry}_serving"
    led, jt = f"{serving}.ai_roi_token_ledger", f"{serving}.ai_roi_proposed_journals"
    out = [
        ("ledger cells off the truth ledger", f"""
          WITH a AS (SELECT {LEDGER_KEYS}, sum(amount_usd) amt FROM {led} GROUP BY ALL),
               b AS (SELECT {LEDGER_KEYS}, sum(amount_usd) amt FROM {raw}.ai_roi_truth_ledger GROUP BY ALL)
          SELECT count(*) FROM a FULL OUTER JOIN b ON {null_safe(LEDGER_KEYS)}
          WHERE a.amt IS NULL OR b.amt IS NULL OR abs(a.amt - b.amt) >= 0.01""", "zero"),
        ("unbalanced journals", f"""SELECT count(*) FROM (SELECT je_id FROM {jt} GROUP BY je_id
          HAVING abs(sum(CASE dr_cr WHEN 'D' THEN amount ELSE -amount END)) >= 0.005)""", "zero"),
        ("accrual cells off the ledger", f"""
          WITH a AS (SELECT {CELL}, sum(CASE dr_cr WHEN 'D' THEN amount ELSE -amount END) amt FROM {jt}
                     WHERE journal_kind = 'accrual' AND account_code <> '21000' GROUP BY ALL),
               b AS (SELECT {CELL}, sum(amount_usd) amt FROM {led} GROUP BY ALL HAVING sum(amount_usd) <> 0)
          SELECT count(*) FROM a FULL OUTER JOIN b ON {null_safe(CELL)}
          WHERE a.amt IS NULL OR b.amt IS NULL OR abs(a.amt - b.amt) >= 0.01""", "zero"),
        ("accruals without exactly one reversal", f"""
          SELECT count(*) FROM (SELECT DISTINCT je_id FROM {jt} WHERE journal_kind = 'accrual') a
          LEFT JOIN (SELECT reverses_je_id, count(DISTINCT je_id) n FROM {jt} WHERE journal_kind = 'reversal'
                     GROUP BY ALL) r ON r.reverses_je_id = a.je_id
          WHERE r.n IS NULL OR r.n <> 1""", "zero"),
        ("journal lines on control accounts or not positive", f"""SELECT count(*) FROM {jt}
          WHERE amount <= 0 OR account_code IN ({", ".join(f"'{a}'" for a in CONTROL_ACCOUNTS)})""", "zero"),
        ("unallocated token spend outside BU-900",
         f"SELECT count(*) FROM {led} WHERE NOT bu_assigned AND business_unit_id <> 'BU-900'", "zero"),
        # spend by provider / model tier: every row names its model and maker, except PT capacity no traffic used
        ("token rows without a model or maker (other than PT with no traffic)", f"""SELECT count(*) FROM {led}
          WHERE (model IS NULL OR provider IS NULL) AND NOT (source = 'pt' AND tokens IS NULL)""", "zero"),
        ("attribution paths missing (of 3 methods + 3 sources)", f"""
          SELECT 6 - count(DISTINCT method) FILTER (WHERE method IN ('service_tag', 'request_share', 'unassigned'))
                   - count(DISTINCT source) FILTER (WHERE source IN ('hosted', 'external', 'pt')) FROM {led}""",
         "zero"),
        # shared allocations: what the ledger holds per service x usage month = what was billed for it,
        # with the run's own cut-off (rows arriving after the open month's close wait) and multipliers
        ("services x months whose ledger total differs from billed cost", f"""
          WITH s AS (
            SELECT max(CASE WHEN key = 'open_period' THEN value END) AS open_period,
                   CAST(max(CASE WHEN key = 'close_day' THEN value END) AS INT) AS close_day,
                   CAST(max(CASE WHEN key = 'price_multiplier.hosted' THEN value END) AS DOUBLE) AS m_hosted,
                   CAST(max(CASE WHEN key = 'price_multiplier.pt' THEN value END) AS DOUBLE) AS m_pt,
                   CAST(max(CASE WHEN key = 'price_multiplier.external' THEN value END) AS DOUBLE) AS m_external
            FROM {serving}.ai_roi_settings),
          billed AS (
            SELECT coalesce(b.usage_metadata.ai_gateway.endpoint_name, b.usage_metadata.endpoint_name) AS svc,
                   date_format(b.usage_date, 'yyyy-MM') AS usage_period,
                   sum(CAST(b.usage_quantity AS DOUBLE) * CAST(p.pricing.effective_list.`default` AS DOUBLE)
                       * CASE WHEN b.product_features.model_serving.offering_type = 'PROVISIONED_THROUGHPUT'
                              THEN s.m_pt ELSE s.m_hosted END) AS amt
            FROM {raw}.sys_billing_usage b
            CROSS JOIN s
            JOIN {raw}.sys_list_prices p
              ON b.sku_name = p.sku_name AND b.cloud = p.cloud AND b.usage_unit = p.usage_unit
             AND b.usage_start_time >= p.price_start_time
             AND (p.price_end_time IS NULL OR b.usage_start_time < p.price_end_time)
            WHERE b.billing_origin_product = 'MODEL_SERVING' AND p.currency_code = 'USD'
              AND date_format(b.usage_date, 'yyyy-MM') <= s.open_period
              AND date_format(date_sub(coalesce(b.ingestion_date, b.usage_date), s.close_day), 'yyyy-MM')
                  <= s.open_period
            GROUP BY ALL
            UNION ALL
            SELECT e.usage_metadata.endpoint_name, date_format(e.usage_date, 'yyyy-MM'),
                   sum(CAST(e.usage_quantity AS DOUBLE) * s.m_external)
            FROM {raw}.sys_external_model_spend e CROSS JOIN s
            WHERE e.usage_unit = 'USD' AND date_format(e.usage_date, 'yyyy-MM') <= s.open_period
              AND date_format(date_sub(coalesce(e.ingestion_date, e.usage_date), s.close_day), 'yyyy-MM')
                  <= s.open_period
            GROUP BY ALL),
          b AS (SELECT svc, usage_period, sum(amt) amt FROM billed GROUP BY ALL),
          l AS (SELECT model_service AS svc, usage_period, sum(amount_usd) amt FROM {led} GROUP BY ALL)
          SELECT count(*) FROM b FULL OUTER JOIN l ON b.svc <=> l.svc AND b.usage_period <=> l.usage_period
          WHERE abs(coalesce(b.amt, 0) - coalesce(l.amt, 0)) >= 0.05""", "zero"),
        # the ledger and the check above both price through list_prices: a row with no price would
        # drop from both, so count those directly
        ("model-serving DBU rows with no list price", f"""
          SELECT count(*) FROM {raw}.sys_billing_usage b
          WHERE b.billing_origin_product = 'MODEL_SERVING' AND b.usage_unit = 'DBU'
            AND NOT EXISTS (SELECT 1 FROM {raw}.sys_list_prices p
                            WHERE p.sku_name = b.sku_name AND p.cloud = b.cloud AND p.usage_unit = b.usage_unit
                              AND p.currency_code = 'USD' AND b.usage_start_time >= p.price_start_time
                              AND (p.price_end_time IS NULL OR b.usage_start_time < p.price_end_time))""",
         "zero"),
        ("facts view rows", f"SELECT count(*) FROM {serving}.ai_roi_facts", "positive"),
        ("benefit facts with a NULL benefit_counts",
         f"SELECT count(*) FROM {serving}.ai_roi_facts WHERE fact_kind = 'benefit' AND benefit_counts IS NULL",
         "zero"),
        ("rejected or context-only benefit facts that count", f"""SELECT count(*) FROM {serving}.ai_roi_facts
          WHERE fact_kind = 'benefit' AND benefit_counts
            AND (validation_status = 'rejected' OR benefit_type = 'losses_avoided'
                 OR coalesce(benefit_subtype, '') = 'time_saved')""", "zero"),
        ("token facts without a return target", f"""SELECT count(*) FROM {serving}.ai_roi_facts
          WHERE fact_kind = 'token' AND (target_ratio IS NULL OR target_ratio <= 0)""", "zero"),
        ("journal ids that are not unique per line", f"""SELECT count(*) FROM (
          SELECT je_id, je_line FROM {jt} GROUP BY ALL HAVING count(*) > 1)""", "zero"),
        ("facts view: token facts off the ledger", f"""SELECT CASE WHEN abs(
            (SELECT coalesce(sum(amount_usd), 0) FROM {serving}.ai_roi_facts WHERE fact_kind = 'token')
          - (SELECT coalesce(sum(amount_usd), 0) FROM {led})) < 0.01 THEN 0 ELSE 1 END""", "zero"),
    ]
    # each fact kind carries every row and dollar of its table (the API and the metric view read the view)
    for kind, table, amount in (("budget", "ai_roi_token_budget", "budget_usd"),
                                ("benefit", "ai_roi_claims", "benefit_amount"),     # as finance decided
                                ("project_cost", "ai_roi_project_cost", "amount_usd")):
        out.append((f"facts view: {kind} facts off {table}", f"""
          SELECT CASE WHEN f.n = t.n AND abs(f.amt - t.amt) < 0.01 THEN 0 ELSE 1 END
          FROM (SELECT count(*) n, coalesce(sum(amount_usd), 0) amt FROM {serving}.ai_roi_facts
                WHERE fact_kind = '{kind}') f,
               (SELECT count(*) n, coalesce(sum({amount}), 0) amt FROM {serving}.{table}) t""", "zero"))
    if since:
        from ai_roi.v1 import STAGING_METRIC_VIEW, V1_OBJECTS          # no pandas needed
        schemas = ", ".join(f"'{industry}_{k}'" for k in ("raw", "close", "serving", "ops"))
        v1 = ", ".join(f"'{t}'" for t in sorted(V1_OBJECTS))
        out.append(("tables outside the module changed since --since", f"""
          SELECT count(*) FROM {CATALOG}.information_schema.tables
          WHERE table_schema IN ({schemas}) AND last_altered > TIMESTAMP '{since}'
            AND ((table_name NOT LIKE 'ai\\\\_roi\\\\_%' AND table_name NOT LIKE 'sys\\\\_%'
                  AND table_name <> '{STAGING_METRIC_VIEW}')          -- the module's pre-release metric view
                 OR table_name IN ({v1}))          -- v1's ai_roi_metric_registry shares the prefix
            AND table_name NOT LIKE 'competitor\\\\_search%'""", "zero"))
    return out


def main() -> int:
    from databricks.sdk import WorkspaceClient

    from _common import WAREHOUSE_ID
    from ai_roi.settings import load_settings
    from industry_profiles import INDUSTRIES

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("industries", nargs="*", choices=INDUSTRIES)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--since", help="ISO timestamp, UTC (e.g. 2026-10-21T08:00:00Z)")
    args = ap.parse_args()
    w = WorkspaceClient(profile=args.profile)

    def query(stmt: str) -> list[list]:
        if not READ_ONLY.match(stmt):
            raise RuntimeError(f"verify_ai_roi is read only: {stmt[:80]}")
        resp = w.statement_execution.execute_statement(statement=stmt, warehouse_id=WAREHOUSE_ID,
                                                       wait_timeout="50s")
        while resp.status and resp.status.state and resp.status.state.value in ("PENDING", "RUNNING"):
            time.sleep(1.0)
            resp = w.statement_execution.get_statement(str(resp.statement_id))
        if not (resp.status and resp.status.state and resp.status.state.value == "SUCCEEDED"):
            err = resp.status.error.message if resp.status and resp.status.error else "failed"
            raise RuntimeError(err)
        return resp.result.data_array if resp.result and resp.result.data_array else []

    principals = load_settings().grant_principals
    failed = 0
    for ind in args.industries or list(INDUSTRIES):
        serving = f"{CATALOG}.{ind}_serving"
        print(f"\n=== {ind} ===")
        results = []
        for name, sql, expect in checks(ind, args.since):
            try:
                v = float(query(sql)[0][0] or 0)
                ok = v == 0 if expect == "zero" else v > 0
                results.append((name, f"{v:g}", ok))
            except RuntimeError as e:
                results.append((name, str(e).splitlines()[0][:70], False))
        try:
            grants = query(f"SHOW GRANTS ON SCHEMA {serving}")
            have = {r[0] for r in grants if str(r[1]).upper() == "SELECT"}
            missing = [p for p in principals if p not in have]
            results.append(("app principals without SELECT on serving", str(len(missing)), not missing))
        except RuntimeError as e:
            results.append(("app principals without SELECT on serving", str(e)[:70], False))
        try:
            present = {r[0] for r in query(
                f"SELECT table_name FROM {CATALOG}.information_schema.tables WHERE table_schema = "
                f"'{ind}_serving' AND table_name IN ('fact_ai_daily', 'ai_roi_release')")}
            if "ai_roi_release" not in present:     # before cutover: the pre-release copy must answer
                v = query(f"SELECT MEASURE(`Token Spend`) FROM {serving}.mv_ai_roi_v2")[0][0]
                results.append(("mv_ai_roi_v2 answers (pre-release copy)", f"{float(v or 0):,.0f}",
                                float(v or 0) > 0))
            elif "fact_ai_daily" in present:
                results.append(("v1 tables left after cutover", "fact_ai_daily", False))
            else:              # after cutover: v2's metric view must exist and answer
                v = query(f"SELECT MEASURE(`Token Spend`) FROM {serving}.mv_ai_roi")[0][0]
                results.append(("mv_ai_roi answers (after cutover)", f"{float(v or 0):,.0f}", float(v or 0) > 0))
        except RuntimeError as e:
            results.append(("metric view answers", str(e)[:70], False))
        for name, value, ok in results:
            print(f"  {'PASS' if ok else 'FAIL'}  {name:<58} {value}")
        failed += sum(not ok for _, _, ok in results)
    print(f"\n{'All checks passed.' if not failed else f'{failed} check(s) failed.'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
