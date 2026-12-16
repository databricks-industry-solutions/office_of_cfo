import type {
  BacktestRow, CashConfidence, StressBreakingPoint, StressShock, TreasuryBacktest, TreasuryForecast,
  TreasuryItem, TreasuryRow,
} from "../api";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-11-01" → "1 Nov". */
export function dayMonth(iso: string): string {
  const m = Number(iso.slice(5, 7));
  const d = Number(iso.slice(8, 10));
  return m >= 1 && m <= 12 && d ? `${d} ${MONTHS[m - 1]}` : iso;
}

/** "2026-11-01" → "1 Nov '26". */
export function dayMonthYear(iso: string): string {
  const dm = dayMonth(iso);
  return dm === iso ? iso : `${dm} '${iso.slice(2, 4)}`;
}

/** "2026-11" → "Nov 2026". */
export function monthYear(period: string): string {
  const m = Number(period.slice(5, 7));
  return m >= 1 && m <= 12 ? `${MONTHS[m - 1]} ${period.slice(0, 4)}` : period;
}

/** The open invoices behind one AI cell (row × week), biggest first. */
export function cellItems(f: TreasuryForecast, row: TreasuryRow, week: number): TreasuryItem[] {
  const ledger = row.id === "receipts_open" ? "ar" : row.id === "suppliers_open" ? "ap" : null;
  if (!ledger) return [];
  return f.items
    .filter((i) => i.ledger === ledger && i.week === week)
    .sort((a, b) => b.amount - a.amount);
}

/** Minimum-cash read of the weekly closing balances. */
export interface WeeklyOutlook {
  low: number;
  lowIndex: number;
  headroom: number;                 // low − minimum (negative = shortfall)
  firstBreachIndex: number | null;  // first week closing below the minimum
}

export function weeklyOutlook(closing: number[], minCash: number): WeeklyOutlook | null {
  if (!closing.length) return null;
  let lowIndex = 0;
  let firstBreachIndex: number | null = null;
  closing.forEach((c, i) => {
    if (c < closing[lowIndex]) lowIndex = i;
    if (firstBreachIndex === null && c < minCash) firstBreachIndex = i;
  });
  return { low: closing[lowIndex], lowIndex, headroom: closing[lowIndex] - minCash, firstBreachIndex };
}

/** Share of open-invoice value (in the 13 weeks) at each confidence level. */
export function confidenceMix(items: TreasuryItem[], ledger: "ar" | "ap"): Record<CashConfidence, number> {
  const mix: Record<CashConfidence, number> = { high: 0, medium: 0, low: 0 };
  let total = 0;
  for (const i of items) {
    if (i.ledger !== ledger || i.week === null) continue;
    mix[i.confidence] += i.amount;
    total += i.amount;
  }
  if (total) (Object.keys(mix) as CashConfidence[]).forEach((k) => { mix[k] /= total; });
  return mix;
}

/** Default minimum cash rounded to $0.1M (the API's one month of COGS + opex). */
export function roundedMinCash(v: number | null | undefined): number {
  return v ? Math.round(v / 1e5) * 1e5 : 0;
}

// ── Accuracy backtest ───────────────────────────────────────────────────────
/** Weeks holding less than this share of the settled flow are shown greyed: the
 *  open book has mostly run off, so their % error is noise. */
export const THIN_WEEK_SHARE = 0.02;

/** Likely range for each week's closing cash (P10–P90 = eight times in ten), from
 *  the backtest's cumulative net error. error = forecast − actual, so the actual
 *  sits between closing − P90 and closing − P10. Null where the week is unscored. */
export function cashBand(closing: number[], net: TreasuryBacktest["net"]): ({ lo: number; hi: number } | null)[] {
  return closing.map((c, k) => {
    const e = net[k]?.cash_error;
    if (!e || e.p10 === null || e.p90 === null) return null;
    return { lo: c - e.p90, hi: c - e.p10 };
  });
}

/** Weighted error across rows (each row's WAPE weighted by its actual flow). */
export function blendedWape(rows: BacktestRow[], key: "wape" | "due_date_wape"): number | null {
  let err = 0, act = 0;
  for (const r of rows) {
    const w = r[key];
    if (w === null) continue;
    err += w * r.actual;
    act += r.actual;
  }
  return act ? err / act : null;
}

/** "Oct 2024" from an ISO date. */
export function monthYearOf(iso: string | null): string {
  return iso ? monthYear(iso.slice(0, 7)) : "–";
}

// ── Cash stress ─────────────────────────────────────────────────────────────
/** The stress panel's form: every shock keeps its settings; `on` decides if it runs. */
export interface StressDraft {
  customer: { on: boolean; counterparty: string; mode: "late" | "default"; days: number };
  slowdown: { on: boolean; days: number };
  region: { on: boolean; region: string; supplierDaysEarlier: number; salesCutPct: number; fromWeek: number };
  oneOff: { on: boolean; amountM: number; week: number };
}

export function defaultStressDraft(topCustomer = "", region = "APAC"): StressDraft {
  return {
    customer: { on: false, counterparty: topCustomer, mode: "late", days: 30 },
    slowdown: { on: false, days: 15 },
    region: { on: false, region, supplierDaysEarlier: 30, salesCutPct: 30, fromWeek: 3 },
    oneOff: { on: false, amountM: 1, week: 6 },
  };
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, Number.isFinite(v) ? v : lo));

/** The shocks that are switched on, as the API expects them (order = draft order). */
export function buildShocks(d: StressDraft): StressShock[] {
  const out: StressShock[] = [];
  if (d.customer.on && d.customer.counterparty) {
    out.push(d.customer.mode === "default"
      ? { kind: "customer_delay", counterparty: d.customer.counterparty, default: true }
      : { kind: "customer_delay", counterparty: d.customer.counterparty, days: clamp(Math.round(d.customer.days), 0, 180) });
  }
  if (d.slowdown.on) out.push({ kind: "collections_slowdown", days: clamp(Math.round(d.slowdown.days), 0, 180) });
  if (d.region.on && d.region.region) {
    out.push({
      kind: "regional_disruption", region: d.region.region,
      supplier_days_earlier: clamp(Math.round(d.region.supplierDaysEarlier), 0, 120),
      sales_cut_pct: clamp(d.region.salesCutPct, 0, 100),
      from_week: clamp(Math.round(d.region.fromWeek), 1, 13),
    });
  }
  if (d.oneOff.on && d.oneOff.amountM > 0) {
    out.push({ kind: "one_off", amount: d.oneOff.amountM * 1e6, week: clamp(Math.round(d.oneOff.week), 1, 13) });
  }
  return out;
}

/** One line on how far a shock, on its own, can go before cash drops below minimum. */
export function breakingPointText(bp: StressBreakingPoint, money: (v: number) => string): string {
  if (bp.parameter === "default") {
    return bp.breaches ? "On its own, losing this customer breaches minimum cash."
      : "On its own, losing this customer doesn't breach minimum cash.";
  }
  if (bp.already_breached) return "Cash is already below minimum without any shock.";
  if (bp.value === null) {
    return bp.parameter === "sales_cut_pct"
      ? "On its own, no breach even if the region's sales stop entirely."
      : `On its own, no breach even at ${bp.max_tested} days.`;
  }
  if (bp.parameter === "amount") return `On its own, breaks minimum cash above ${money(bp.value)}.`;
  if (bp.parameter === "sales_cut_pct") return `On its own, breaks minimum cash at a ${bp.value}% sales cut.`;
  return `On its own, breaks minimum cash at ${bp.value} days.`;
}
