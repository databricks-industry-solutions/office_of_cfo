import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { AiRoiBreakevenV2, AiRoiEvolutionV2, AiRoiSummaryV2 } from "../../api";
import type { AiRoiDefinitionsV2 } from "../../api";
import { termsFor } from "../../lib/aiRoiTerms";
import DEFS from "../../test/fixtures/aiRoi/software.definitions.json";

const definitions = (copy: Parameters<typeof termsFor>[1]) => termsFor(DEFS as AiRoiDefinitionsV2, copy);
import { getOverlay } from "../../lib/industries";
import { BreakevenGraph, breakevenHeadline } from "./BreakevenGraph";
import { Evolution } from "./Evolution";
import { Headline } from "./Headline";

const COPY = getOverlay("software").aiRoi;

const BASE = {
  available: true as const,
  selection: { scope_type: "consolidated" as const, scope_id: "ALL", project: "all", period: "2026-06", window: "ytd" as const,
    compare: "prior_year" as const, close_period: "2026-06", first_period: "2024-10" },
  months: { actual: ["2026-01", "2026-02"], forecast: [], compare: ["2025-01", "2025-02"] },
  missing_months: { actual: [], compare: [] },
  units: {},
};

function summary(over: Partial<AiRoiSummaryV2> = {}): AiRoiSummaryV2 {
  return {
    ...BASE,
    rotu: { value: 2.09, floor: { value: 1.5 }, with_pending: { value: 2.45 }, compare: { value: 1.2 } },
    net_ai_return: { value: 553_000, floor: { value: 408_000 }, compare: { value: 300_000 } },
    token_spend: { value: 283_000, compare: 200_000, pt: 102_000, pt_share: { value: 0.36 } },
    benefits: { realised: 903_000, pending: 101_000, forecast: 0, flagged: 6_059, floor: 700_000,
      planned: 950_000, compare: 650_000, by_evidence: { metered: 400_000, attested: 300_000, modelled: 203_000, forecast: 0 } },
    ai_opex: 349_000, ai_capex: 22_000,
    full_year: {} as AiRoiSummaryV2["full_year"],
    context: { pct_of_revenue: { value: 0.0036 }, project_code_coverage: { value: 0.9 }, project_cost_coverage: { value: 0.85 } },
    ...over,
  };
}

describe("Headline", () => {
  it("shows ROTU on approved claims with its floor and the pending upside, net AI return, and the comparison", () => {
    const html = renderToStaticMarkup(<Headline copy={COPY} s={summary()} />);
    expect(html).toContain("+209%");
    expect(html).toContain("+150%");
    expect(html).toContain("If pending claims are approved");
    expect(html).toContain("+245%");                   // upside, not the figure
    expect(html).toContain('href="#/ai-roi-claims"');  // the pending claims, for review
    expect(html).toContain("Pending review (not counted)");
    expect(html).toContain("$553K");
    expect(html).toContain("$408K");
    expect(html).toContain("vs Jan–Feb 2025");
    expect(html).toMatch(/data-testid="ai-roi-rotu-compare"[^]*?\+120%[^]*?\(\+89 pts\)/);   // 2.09 vs 1.20: the earlier
                                                                                         // return, then the change
    expect(html).toContain("+$253K (+84%)");           // net AI return 553K vs 300K
    expect(html).toContain("+$83K (+42%)");            // token spend 283K vs 200K
    expect(html).toContain("0.36%");
    expect(html).toContain("95% of $950K");            // benefits against plan, whatever the comparison
    expect(html).toContain("Measured or signed off");
    expect(html).not.toContain("Floor (metered + attested)");     // the old label
  });

  it("drops provisioned throughput, a delivery detail", () => {
    const html = renderToStaticMarkup(<Headline copy={COPY} s={summary()} />);
    expect(html).not.toMatch(/provisioned|throughput|\bPT\b/i);
  });

  it("defines every KPI and row in an info tip", () => {
    const html = renderToStaticMarkup(<Headline copy={COPY} s={summary()} />);
    const D = definitions(COPY);
    for (const t of ["rotu", "rotu_floor", "rotu_with_pending", "net_ai_return", "token_spend", "pct_of_revenue",
      "ai_opex", "ai_capex", "realised_benefits", "benefits_vs_plan", "pending", "flagged", "comparison"] as const) {
      expect(html, t).toContain(`data-term="${D[t].title}"`);
    }
    expect(html).toContain("(approved benefits − token spend) ÷ token spend");   // the formula, for screen readers
  });

  it("counts approved claims (and forecast), with pending and flagged shown apart and not in the total", () => {
    const s = summary({ benefits: { ...summary().benefits, realised: 1_000_000, pending: 100_000,
      forecast: 400_000, flagged: 50_000 } });
    const html = renderToStaticMarkup(<Headline copy={COPY} s={s} />);
    expect(html).toContain("$1.0M");             // 600K approved + 400K forecast: pending and flagged not added in
    expect(html).toContain("Forecast");
    expect(html).toContain("Flagged (not counted)");
    expect(html).toContain("$50K");
    expect(html).not.toContain("$1.1M");
  });

  it("shows n/a with its reason, and greys a low-base return", () => {
    const html = renderToStaticMarkup(<Headline copy={COPY} s={summary({
      rotu: { value: 3.5, low_base: true, floor: { value: null, na: "below_materiality" }, with_pending: null,
        compare: { value: null, na: "no_data" } },
      net_ai_return: { value: null, na: "low_project_cost_coverage", floor: { value: null, na: "low_project_cost_coverage" },
        compare: { value: null, na: "no_data" } },
    })} />);
    expect(html).toContain("Low cost coverage");
    expect(html).toContain("Below materiality");
    expect(html).toMatch(/data-low-base="true"[^>]*>\+350%/);
  });

  it("explains a comparison reaching before the data", () => {
    const html = renderToStaticMarkup(<Headline copy={COPY} s={summary({
      missing_months: { actual: [], compare: ["2024-09"] },
      rotu: { ...summary().rotu, compare: { value: null, na: "no_data" } },
    })} />);
    expect(html).toContain("No data before Oct 2024");
  });
});

function be(over: Partial<AiRoiBreakevenV2>): AiRoiBreakevenV2 {
  const series = ["2026-04", "2026-05", "2026-06", "2026-07", "2026-08"].map((period, i) => ({
    period, actual: i < 3, benefits: 100, capex: 0, opex: 50,
    cum_benefits: 100 * (i + 1), cum_capex: 200, cum_opex: 50 * (i + 1),
  }));
  return { ...BASE, state: "forecast", month: "2026-08", payback_months: 4, project_cost_coverage: 0.85, series, ...over };
}

describe("BreakevenGraph", () => {
  it("marks actual vs forecast and the breakeven month", () => {
    const html = renderToStaticMarkup(<BreakevenGraph copy={COPY} be={be({})} />);
    expect(html).toContain("Breakeven forecast for Aug 2026 · payback 4 months");
    expect(html).toContain('data-forecast="true"');
    expect(html).toContain("stroke-dasharray");
    expect(html).toMatch(/<text[^>]*>In close<\/text>/);
    expect(html).toMatch(/<text[^>]*>Breakeven<\/text>/);
    expect(html).toContain("85%");
  });

  it("states each outcome", () => {
    expect(breakevenHeadline(be({ state: "actual", month: "2025-11", payback_months: 13 })).text)
      .toBe("Breakeven reached in Nov 2025 · payback 13 months");
    expect(breakevenHeadline(be({ state: "not_within_forecast", month: null })).text)
      .toBe("Not reached within the forecast (to Aug 2026)");
    expect(breakevenHeadline(be({ state: "no_data", month: null, series: [] })).text).toMatch(/No AI spend/);
  });

  it("shows n/a when no project cost is recorded, still drawing the series", () => {
    const html = renderToStaticMarkup(<BreakevenGraph copy={COPY} be={be({ state: "na", na: "no_project_cost", month: null })} />);
    expect(html).toContain("Breakeven n/a: no project cost");
    expect(html).toContain("<svg");
    expect(html).not.toMatch(/<text[^>]*>Breakeven<\/text>/);
  });
});

describe("Evolution", () => {
  it("stacks all-in AI spend against benefits by month, forecast hatched after the close", () => {
    const ev: AiRoiEvolutionV2 = { ...BASE, points: [
      { period: "2026-01", actual: true, token_spend: 100, other_opex: 50, capex: 30, benefits: 0 },
      { period: "2026-02", actual: true, token_spend: 120, other_opex: 50, capex: 0, benefits: 40 },
      { period: "2026-03", actual: false, token_spend: 130, other_opex: 50, capex: 0, benefits: 90 },
    ] };
    const html = renderToStaticMarkup(<Evolution copy={COPY} ev={ev} />);
    expect(html.match(/<rect /g)?.length).toBeGreaterThanOrEqual(7);   // 3 + 2 + 2 bars, plus the hatch
    expect(html).toContain('data-series="benefits"');
    expect(html).toMatch(/data-stack="2026-03"[^>]*data-forecast="true"|data-forecast="true"[^>]*data-stack="2026-03"/);
    for (const label of ["Token spend", "Other project OpEx", "AI CapEx", "Approved benefits"]) expect(html).toContain(label);
    expect(html).toContain(`data-term="${definitions(COPY).evolution.title}"`);
  });

  it("draws the month in close as an estimate, with its pending claims, so it doesn't dip", () => {
    const ev: AiRoiEvolutionV2 = { ...BASE, points: [
      { period: "2026-05", actual: true, token_spend: 100, other_opex: 0, capex: 0, benefits: 300, pending: 0 },
      { period: "2026-06", actual: true, token_spend: 100, other_opex: 0, capex: 0, benefits: 60, pending: 240 },
      { period: "2026-07", actual: false, token_spend: 100, other_opex: 0, capex: 0, benefits: 300 },
    ] };
    const html = renderToStaticMarkup(<Evolution copy={COPY} ev={ev} />);
    expect(html).toMatch(/data-close="true"[^>]*data-stack="2026-06"/);
    expect(html).toContain("In close (with pending) and forecast");
    expect(html).toContain("the month in close and the forecast hatched and dashed");
    // the dashed line starts at May and runs level through June (60 approved + 240 pending = May's 300)
    const dashed = html.match(/<path data-forecast="true" d="M([\d.]+),([\d.]+) L([\d.]+),([\d.]+)/);
    expect(dashed && dashed[2]).toBe(dashed && dashed[4]);
  });
});
