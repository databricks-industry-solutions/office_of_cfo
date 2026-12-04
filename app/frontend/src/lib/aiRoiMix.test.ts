import { describe, expect, it } from "vitest";
import { PRICED_TIERS, bandLabel, fmtMixShare, fmtRate, rebalance, sameMix, toDateNote, type Mix } from "./aiRoiMix";

const ALL = PRICED_TIERS;
const sum = (m: Mix) => Math.round(ALL.reduce((a, t) => a + m[t], 0) * 1e4) / 1e4;

describe("the mix simulator's linked sliders", () => {
  it("give the difference to the other tiers in proportion to their shares", () => {
    const next = rebalance({ economy: 0.9, mid: 0.08, premium: 0.02 }, "premium", 0, ALL);
    expect(next.premium).toBe(0);
    expect(next.economy).toBeCloseTo(0.9 + 0.02 * (0.9 / 0.98), 4);
    expect(next.mid).toBeCloseTo(0.08 + 0.02 * (0.08 / 0.98), 4);
    expect(sum(next)).toBe(1);
  });

  it("always add up to 1, at any value and from any start", () => {
    for (const start of [{ economy: 1 / 3, mid: 1 / 3, premium: 1 / 3 }, { economy: 0.6177, mid: 0.2101, premium: 0.1722 }]) {
      for (const v of [0, 0.013, 0.5, 0.987, 1, 1.4, -0.2]) {
        for (const t of ALL) expect(sum(rebalance(start, t, v, ALL))).toBe(1);
      }
    }
  });

  it("share the rest equally when the other tiers have none", () => {
    expect(rebalance({ economy: 1, mid: 0, premium: 0 }, "economy", 0.4, ALL)).toEqual({ economy: 0.4, mid: 0.3, premium: 0.3 });
  });

  it("keep a tier without a price at 0, and can't move it", () => {
    const priced = ["economy", "mid"] as const;
    const start = { economy: 0.7, mid: 0.3, premium: 0 };
    expect(rebalance(start, "mid", 0.5, [...priced])).toEqual({ economy: 0.5, mid: 0.5, premium: 0 });
    expect(rebalance(start, "premium", 0.5, [...priced])).toBe(start);
    expect(rebalance({ economy: 1, mid: 0, premium: 0 }, "economy", 0.2, ["economy"])).toEqual({ economy: 1, mid: 0, premium: 0 });
  });

  it("tell today's mix from a changed one, to the 4 decimals the API returns", () => {
    expect(sameMix({ economy: 0.61774, mid: 0.2101, premium: 0.17216 }, { economy: 0.6177, mid: 0.2101, premium: 0.1722 })).toBe(true);
    expect(sameMix({ economy: 0.62, mid: 0.21, premium: 0.17 }, { economy: 0.6177, mid: 0.2101, premium: 0.1722 })).toBe(false);
  });
});

describe("prices and bands", () => {
  it("read as dollars per million tokens", () => {
    expect(fmtRate(0.24)).toBe("$0.24/M");
    expect(fmtRate(3.6)).toBe("$3.60/M");
    expect(fmtRate(18.17)).toBe("$18.17/M");
    expect(fmtRate(null)).toBe("—");
  });

  it("name each tier's band from the deploy-time lines", () => {
    const bands = { economy_max: 2, premium_min: 10 };
    expect(bandLabel("economy", bands)).toBe("up to $2.00/M");
    expect(bandLabel("mid", bands)).toBe("$2.00/M to $10.00/M");
    expect(bandLabel("premium", bands)).toBe("$10.00/M and above");
    expect(bandLabel("unknown", bands)).toBe("");
    expect(bandLabel("mid", undefined)).toBe("");
  });

  it("give a small tier's share to a tenth of a percent", () => {
    expect([fmtMixShare(0.006), fmtMixShare(0.9412), fmtMixShare(0), fmtMixShare(1)]).toEqual(["0.6%", "94.1%", "0.0%", "100.0%"]);
  });

  it("say when the mix covers only the actual months", () => {
    expect(toDateNote({ mix_to_date: false, mix_months: ["2026-01"] })).toBeNull();
    expect(toDateNote({ mix_to_date: true, mix_months: ["2026-01", "2026-02", "2026-03"] }))
      .toBe("Actual months to date (Q1 2026): the forecast has no model, so it is left out.");
  });
});
