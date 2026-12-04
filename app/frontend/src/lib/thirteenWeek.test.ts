import { describe, expect, it } from "vitest";
import type { BacktestRow, TreasuryBacktest, TreasuryForecast, TreasuryItem, TreasuryRow } from "../api";
import {
  blendedWape, breakingPointText, buildShocks, cashBand, cellItems, confidenceMix, dayMonth, dayMonthYear, defaultStressDraft,
  monthYear, monthYearOf, roundedMinCash, weeklyOutlook,
} from "./thirteenWeek";

const item = (ledger: "ar" | "ap", amount: number, week: number | null,
              confidence: TreasuryItem["confidence"] = "high"): TreasuryItem => ({
  ledger, invoice_id: `${ledger}-${amount}`, counterparty: "A", amount,
  due_date: "2026-07-01", expected_date: "2026-07-03",
  display_due_date: "2026-11-01", display_expected_date: "2026-11-03",
  week, confidence, past_habit: false,
});

const row = (id: string): TreasuryRow => ({
  id, label: id, direction: "in", method: "ai", values: [], total: 0,
});

describe("labels", () => {
  it("formats day-month and month-year", () => {
    expect(dayMonth("2026-11-01")).toBe("1 Nov");
    expect(dayMonthYear("2026-11-01")).toBe("1 Nov '26");
    expect(monthYear("2027-01")).toBe("Jan 2027");
  });
});

describe("cellItems", () => {
  const f = { items: [item("ar", 5, 0), item("ar", 9, 0), item("ar", 7, 1), item("ap", 3, 0)] } as TreasuryForecast;
  it("returns the ledger's invoices in that week, biggest first", () => {
    expect(cellItems(f, row("receipts_open"), 0).map((i) => i.amount)).toEqual([9, 5]);
    expect(cellItems(f, row("suppliers_open"), 0).map((i) => i.amount)).toEqual([3]);
  });
  it("is empty for non-invoice rows", () => {
    expect(cellItems(f, row("payroll"), 0)).toEqual([]);
  });
});

describe("weeklyOutlook", () => {
  it("finds the low week and the first breach", () => {
    const o = weeklyOutlook([10, 6, 4, 8], 5)!;
    expect(o).toEqual({ low: 4, lowIndex: 2, headroom: -1, firstBreachIndex: 2 });
  });
  it("reports headroom when never below the minimum", () => {
    expect(weeklyOutlook([10, 9], 5)).toEqual({ low: 9, lowIndex: 1, headroom: 4, firstBreachIndex: null });
  });
});

describe("confidenceMix", () => {
  it("weights by amount and skips invoices beyond 13 weeks", () => {
    const mix = confidenceMix([item("ar", 30, 0, "high"), item("ar", 10, 2, "low"), item("ar", 99, null, "low")], "ar");
    expect(mix.high).toBeCloseTo(0.75);
    expect(mix.low).toBeCloseTo(0.25);
    expect(mix.medium).toBe(0);
  });
});

describe("roundedMinCash", () => {
  it("rounds to $0.1M", () => {
    expect(roundedMinCash(3_517_000)).toBe(3_500_000);
    expect(roundedMinCash(null)).toBe(0);
  });
});

describe("backtest helpers", () => {
  const band = (p10: number | null, p90: number | null) => ({
    week: 1, error_share: 0, due_date_error_share: 0,
    cash_error: { p10, p50: 0, p90 }, due_date_cash_error: { p10: 0, p50: 0, p90: 0 },
  });

  it("turns forecast − actual error into a range around closing cash", () => {
    const net = [band(-100, 300), band(null, null)] as TreasuryBacktest["net"];
    expect(cashBand([1000, 2000, 3000], net)).toEqual([{ lo: 700, hi: 1100 }, null, null]);
  });

  it("weights each row's error by its actual flow", () => {
    const r = (actual: number, wape: number | null): BacktestRow =>
      ({ id: "x", label: "x", actual, wape, due_date_wape: 0.5, by_week: [] });
    expect(blendedWape([r(300, 0.1), r(100, 0.5)], "wape")).toBeCloseTo(0.2);
    expect(blendedWape([r(100, null)], "wape")).toBeNull();
    expect(blendedWape([], "due_date_wape")).toBeNull();
  });

  it("labels a replay window", () => {
    expect(monthYearOf("2024-10-01")).toBe("Oct 2024");
    expect(monthYearOf(null)).toBe("–");
  });
});

describe("cash stress helpers", () => {
  it("sends only the shocks that are on, clamped", () => {
    const d = defaultStressDraft("Loblaw");
    expect(buildShocks(d)).toEqual([]);
    d.customer.on = true; d.slowdown.on = true; d.slowdown.days = 400;
    d.region.on = true; d.region.fromWeek = 0; d.oneOff.on = true; d.oneOff.amountM = 2.5;
    expect(buildShocks(d)).toEqual([
      { kind: "customer_delay", counterparty: "Loblaw", days: 30 },
      { kind: "collections_slowdown", days: 180 },
      { kind: "regional_disruption", region: "APAC", supplier_days_earlier: 30, sales_cut_pct: 30, from_week: 1 },
      { kind: "one_off", amount: 2_500_000, week: 6 },
    ]);
    d.customer.mode = "default";
    expect(buildShocks(d)[0]).toEqual({ kind: "customer_delay", counterparty: "Loblaw", default: true });
  });

  it("skips a customer shock with no customer picked", () => {
    const d = defaultStressDraft("");
    d.customer.on = true;
    expect(buildShocks(d)).toEqual([]);
  });

  it("words breaking points", () => {
    const m = (v: number) => `$${v / 1e6}M`;
    expect(breakingPointText({ kind: "collections_slowdown", parameter: "days", value: 59 }, m)).toBe("On its own, breaks minimum cash at 59 days.");
    expect(breakingPointText({ kind: "one_off", parameter: "amount", value: 9.4e6 }, m)).toBe("On its own, breaks minimum cash above $9.4M.");
    expect(breakingPointText({ kind: "regional_disruption", parameter: "sales_cut_pct", value: null, max_tested: 100 }, m))
      .toBe("On its own, no breach even if the region's sales stop entirely.");
    expect(breakingPointText({ kind: "collections_slowdown", parameter: "days", value: 0, already_breached: true }, m))
      .toMatch(/already below minimum without any shock/);
    expect(breakingPointText({ kind: "customer_delay", parameter: "default", value: null, breaches: false }, m))
      .toMatch(/doesn't breach/);
  });
});
