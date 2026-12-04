import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { AiRoiBenefitsV2, AiRoiOptions } from "../../api";
import { attentionOf } from "../../lib/aiRoiAttention";
import { DEFAULT_SELECTION } from "../../lib/aiRoiFormat";
import { getOverlay } from "../../lib/industries";
import { NeedsAttention } from "./NeedsAttention";
import softwareYtd from "../../test/fixtures/aiRoi/software.ytd.benefits.json";
import {
  BenefitsByProject, BenefitsByType, BenefitsTiles, BenefitsTrend, EvidenceAndValidation, FlaggedClaims, UpliftAndContext,
} from "./BenefitsPanels";

const COPY = getOverlay("software").aiRoi;
const OPTIONS: AiRoiOptions = {
  available: true, units: {},
  regions: [{ region: "AMER", legal_entities: [{ legal_entity_id: "LE-US", legal_entity_name: "Acme Inc",
    business_units: [{ business_unit_id: "BU-100", business_unit_name: "North America" }] }] }],
  business_lines: [], close_period: "2026-06", first_period: "2024-07", windows: [], compares: [],
  projects: [{ project_code: "P1", project_name: "Service agent", launch_period: "2024-10", has_project_cost: true },
    { project_code: "P4", project_name: "Finance copilot", launch_period: "2025-07", has_project_cost: true }],
};

function benefits(over: Partial<AiRoiBenefitsV2> = {}): AiRoiBenefitsV2 {
  return {
    available: true,
    selection: { ...DEFAULT_SELECTION, period: "2026-06", close_period: "2026-06", first_period: "2024-07" },
    months: { actual: ["2026-05", "2026-06"], forecast: [], compare: [] },
    missing_months: { actual: [], compare: [] }, units: {},
    // tones as the server sets them: under 50% of plan bad, under 80% warn
    by_type: [
      { key: "revenue_uplift", realised: 768_000, planned: 727_000, tone: "good" },
      { key: "cost_reduction", realised: 32_800, planned: 70_600, tone: "bad" },
      { key: "productivity:headcount_reduction", realised: 23_300, planned: 72_600, tone: "bad" },
      { key: "productivity:hiring_savings", realised: 74_700, planned: 104_500, tone: "warn" },
    ],
    of_plan: { value: 898_800 / 974_700, tone: "good" },
    by_project: [{ key: "P1", realised: 548_600, planned: 548_500, tone: "good" },
      { key: "P4", realised: 55_100, planned: 125_100, tone: "bad" }],
    by_evidence: { metered: 478_000, attested: 274_000, modelled: 147_000 },
    validation: { validated: 899_000, pending: 101_000, rejected: 14 },
    flagged: [{ benefit_id: "software-P1-BU-100-2026-05-realised-cost_reduction-attested-67000", period: "2026-09",
      project_code: "P1", business_unit_id: "BU-100", benefit_type: "cost_reduction", evidence_level: "attested",
      benefit_amount: 6_059, affected_account: "67000", baseline_amount: 40_393, flag_reason: "exceeds measured change",
      validation_status: "pending" }],
    revenue_uplift: { revenue: 861_600, margin: 768_000 },
    by_month: [{ period: "2026-05", realised: 40_000, planned: 100_000, tone: "bad" },
      { period: "2026-06", realised: 75_000, planned: 100_000, tone: null },
      { period: "2026-07", realised: 98_000, planned: 100_000, tone: "good" }],
    context: { losses_avoided: 0, hours_saved: 1_106.4 },
    attention: [],
    ...over,
  };
}

describe("Benefits tab", () => {
  it("headlines approved vs plan, the measured share, what waits for review, and flagged apart", () => {
    const html = renderToStaticMarkup(<BenefitsTiles b={benefits()} copy={COPY} />);
    expect(html).toContain("Approved benefits");
    expect(html).toContain("$899K");                                   // the four types' approved
    expect(html).toMatch(/data-tone="good"[^>]*>92% of the \$975K plan/);
    expect(html).toContain("84%");                                     // (478 + 274) / 899
    expect(html).toMatch(/data-testid="ai-roi-pending-tile"[\s\S]*\$101K[\s\S]*Not counted until approved/);
    expect(html).toContain('href="#/ai-roi-claims"');
    expect(html).toMatch(/data-tone="warn"[^>]*>\$6.1K/);
    expect(html).toContain("1 claim waiting for finance");
  });

  it("shows the month in close's pending claims beside the window's, so an empty window is not an empty queue", () => {
    const b = benefits({ validation: { validated: 899_000, pending: 0, rejected: 14, pending_in_close: 30_000 } });
    const html = renderToStaticMarkup(<BenefitsTiles b={b} copy={COPY} />);
    expect(html).toMatch(/data-testid="ai-roi-pending-in-close">[^<]*\$30K more in Jun 2026, in close/);
    expect(renderToStaticMarkup(<BenefitsTiles b={benefits()} copy={COPY} />)).not.toContain("ai-roi-pending-in-close");
  });

  it("shows types and projects against plan, biggest shortfall first, coloured by attainment", () => {
    const html = renderToStaticMarkup(<BenefitsByType b={benefits()} copy={COPY} />);
    const order = ["productivity:headcount_reduction", "cost_reduction", "productivity:hiring_savings", "revenue_uplift"]
      .map((k) => html.indexOf(`data-key="${k}"`));
    expect(order).toEqual([...order].sort((a, b) => a - b));
    expect(html).toMatch(/data-key="productivity:headcount_reduction" data-tone="bad"/);   // 32%
    expect(html).toMatch(/data-key="productivity:hiring_savings" data-tone="warn"/);       // 71%
    expect(html).toMatch(/data-key="revenue_uplift" data-tone="good"/);
    expect(html).toContain("Productivity: headcount reduction");
    const proj = renderToStaticMarkup(<BenefitsByProject b={benefits()} copy={COPY} options={OPTIONS} />);
    expect(proj.indexOf("Finance copilot")).toBeLessThan(proj.indexOf("Service agent"));
    expect(proj).toContain("44%");
  });

  it("says it once when every closed month is under plan, rather than marking each", () => {
    const b = benefits({ by_month: [{ period: "2026-04", realised: 75_000, planned: 100_000, tone: "warn" },
      { period: "2026-05", realised: 70_000, planned: 100_000, tone: "warn" },
      { period: "2026-06", realised: 30_000, pending: 50_000, planned: 100_000, tone: null }] });
    const html = renderToStaticMarkup(<BenefitsTrend b={b} copy={COPY} />);
    expect(html).toContain("Every closed month is under 80% of plan.");
    expect(html).not.toMatch(/<circle[^>]*data-tone="warn"/);
    expect(html).not.toContain("Under 80% of plan<");                        // no legend entry for a mark not drawn
  });

  it("marks closed months under plan in the trend, and draws the month in close dashed, with its pending claims", () => {
    const b = benefits({ by_month: [{ period: "2026-04", realised: 75_000, planned: 100_000, tone: "warn" },
      { period: "2026-05", realised: 40_000, planned: 100_000, tone: "bad" },
      { period: "2026-06", realised: 30_000, pending: 50_000, planned: 100_000, tone: null }] });
    const html = renderToStaticMarkup(<BenefitsTrend b={b} copy={COPY} />);
    expect(html.match(/<path[^>]*data-tone="bad"/g)).toHaveLength(1);      // May: 40%, a triangle
    expect(html.match(/<circle[^>]*data-tone="warn"/g)).toHaveLength(1);   // April: 75%, a dot; June (30%) not judged
    expect(html).toContain('data-series="in-close"');
    expect(html).toContain("In close (with pending)");
    expect(html.match(/data-month="2026-0[4-6]"/g)).toHaveLength(3);       // a pop-up behind every month
  });

  it("splits evidence and validation, keeping 'pending' distinct from 'model estimate'", () => {
    const html = renderToStaticMarkup(<EvidenceAndValidation b={benefits()} copy={COPY} />);
    for (const t of ["Metered", "Attested", "Modelled", "Approved", "Pending review (not counted)", "Declined", "$14"]) {
      expect(html).toContain(t);
    }
    expect(html).toContain("$899K (90%)");                             // shares of approved + pending, not of approved
    const validation = html.slice(html.indexOf('data-testid="ai-roi-validation"'));
    expect(validation).not.toContain("repeating-linear-gradient");      // hatching means "model estimate"
    expect(validation).toContain("inset 0 0 0 1.5px");
  });

  it("lists flagged claims with month, project, BU, amount, account and reason", () => {
    const html = renderToStaticMarkup(<FlaggedClaims b={benefits()} copy={COPY} options={OPTIONS} />);
    for (const t of ["Sep 2026", "Service agent", "North America", "Cost reduction · attested", "$6.1K", "67000 ($40.4K)",
      "exceeds measured change", "pending"]) expect(html).toContain(t);
    expect(renderToStaticMarkup(<FlaggedClaims b={benefits({ flagged: [] })} copy={COPY} options={OPTIONS} />))
      .toContain("No flagged claims");
  });

  it("shows uplift at revenue and at margin, and context figures that are never counted", () => {
    const html = renderToStaticMarkup(<UpliftAndContext b={benefits()} copy={COPY} />);
    expect(html).toContain("$862K");
    expect(html).toContain("$768K (89%)");
    expect(html).toContain("1,106");
    expect(html).toContain("Not added to benefits or returns");
    // the tiles' total is the counted types only: context never reaches it
    expect(renderToStaticMarkup(<BenefitsTiles b={benefits({ context: { losses_avoided: 50_000, hours_saved: 9_999 } })}
      copy={COPY} />)).toContain("$899K");
  });

  it("puts the server's attention in the industry's words, worst first", () => {
    const items = attentionOf([[
      { kind: "type_short", tone: "warn", amount: 49_300, target: "ai-roi-benefits-by-type",
        text: "{benefit_type.productivity:headcount_reduction} is 32% of plan, $49K short" },
      { kind: "project_short", tone: "bad", amount: 70_000, target: "ai-roi-benefits-by-project",
        text: "Finance copilot is 44% of plan, $70K short" }]], COPY);
    expect(items.map((i) => i.text)).toEqual(["Finance copilot is 44% of plan, $70K short",
      "Productivity: headcount reduction is 32% of plan, $49K short"]);
    // a real payload: every placeholder filled
    const html = renderToStaticMarkup(<NeedsAttention items={attentionOf([(softwareYtd as AiRoiBenefitsV2).attention], COPY)}
                                                      clear="" copy={COPY} />);
    expect(html).toContain("data-tone=");
    expect(html).not.toMatch(/\{(group|bucket|benefit_type)/);
    expect(html).toContain("About Needs attention");                            // how the list is picked
  });

  it("opens the rest of the list in place rather than pointing below", () => {
    const items = Array.from({ length: 6 }, (_, i) => ({ tone: "warn" as const, text: `Item ${i}`, amount: 6 - i,
                                                          target: "x" }));
    const html = renderToStaticMarkup(<NeedsAttention items={items} clear="" copy={COPY} />);
    expect(html).toContain("Item 3");
    expect(html).not.toContain("Item 4");
    expect(html).toMatch(/aria-expanded="false"[^>]*>Show 2 more</);
    expect(html).not.toContain("more below");
  });
});
