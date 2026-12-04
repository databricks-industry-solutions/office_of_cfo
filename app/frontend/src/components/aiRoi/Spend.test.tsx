import { renderToStaticMarkup } from "react-dom/server";
import * as XLSX from "xlsx";
import { describe, expect, it } from "vitest";
import type { AiRoiExportV2, AiRoiMethodologyV2, AiRoiPortfolioV2, AiRoiSpendV2, AiRoiSummaryV2 } from "../../api";
import { buildExportWorkbook, exportFileStem } from "../../lib/aiRoiExport";
import { DEFAULT_SELECTION } from "../../lib/aiRoiFormat";
import { getOverlay } from "../../lib/industries";
import { AssetLinks } from "./AssetLinks";
import { ExportButton, exportProjectNote } from "./ExportButton";
import { SpendByProject } from "./SpendByProject";
import { SpendTrend } from "./SpendTrend";
import { attentionOf } from "../../lib/aiRoiAttention";
import cmSpend from "../../test/fixtures/aiRoi/capmarkets.ytd.ai-spend.json";
import cmSummary from "../../test/fixtures/aiRoi/capmarkets.ytd.summary.json";
import cmPortfolio from "../../test/fixtures/aiRoi/capmarkets.ytd.portfolio.json";
import { Methodology } from "./Methodology";
import { ReferenceItem, paramValue } from "./CalculationReference";
import { SpendPanels, spendScope, vsPlan } from "./SpendPanels";

const COPY = getOverlay("software").aiRoi;
const BASE = {
  available: true as const,
  selection: { ...DEFAULT_SELECTION, period: "2026-06", close_period: "2026-06", first_period: "2024-07" },
  months: { actual: ["2026-01", "2026-02"], forecast: [], compare: [] },
  missing_months: { actual: [], compare: [] }, units: { money: "USD" },
};

/** Tones as the server sets them: over plan by more than 5% amber, 15% red; coverage under 80% amber. */
function spend(over: Partial<AiRoiSpendV2> = {}): AiRoiSpendV2 {
  return {
    ...BASE,
    token_spend: { value: 283_718, budget: 271_214, variance: 12_504, pt: 101_839, pay_per_token: 181_879,
      pt_share: { value: 0.3589 }, tone: "neutral" },
    full_year: { forecast_months: ["2026-11", "2026-12"], token_spend: 371_983, token_budget: 340_837,
      benefits: 1_091_628, planned_benefits: 1_190_197, rotu: { value: 1.93 }, rotu_budget: { value: 2.49 },
      project_spend: { capex: 35_051, capex_plan: 35_590, opex: 81_050, opex_plan: 81_015 },
      all_in: { actual: 488_084, plan: 457_442 },
      tones: { all_in: "warn", token_spend: "warn", opex: "neutral", capex: "neutral" } },
    project_spend: { capex: { value: 27_598, plan: 28_137, tone: "neutral" },
      opex: { value: 66_498, plan: 66_464, tone: "neutral" } },
    ai_capex: 27_598, ai_opex: 350_217,
    pct_of_revenue: { value: 0.003613 },
    coverage: { project_code: { token_spend: { value: 0.8117, tone: "neutral" }, other_project_spend: { value: 1, tone: "neutral" } },
      project_cost: { value: 0.8056, tone: "neutral" } },
    no_project_by_bu: [
      { business_unit_id: "BU-300", business_unit_name: "APAC", token_spend: 22_597, share_of_bu: { value: 0.34 }, tone: "warn" },
      { business_unit_id: "BU-100", business_unit_name: "North America", token_spend: 12_094, share_of_bu: { value: 0.08 },
        tone: "neutral" }],
    unallocated: { value: 13_038, expected: 10_459, excess: 2_579 },
    by_month: [
      { period: "2026-09", actual: true, token_spend: 30_000, token_budget: 29_000, other_opex: 6_000, opex_plan: 6_000,
        capex: 2_000, capex_plan: 2_000, total: 38_000, plan: 37_000, tone: "neutral" },
      { period: "2026-10", actual: true, token_spend: 36_000, token_budget: 30_000, other_opex: 6_000, opex_plan: 6_000,
        capex: 2_000, capex_plan: 2_000, total: 44_000, plan: 38_000, tone: "bad" },
      { period: "2026-11", actual: false, token_spend: 40_000, token_budget: 31_000, other_opex: 6_000, opex_plan: 6_000,
        capex: 2_000, capex_plan: 2_000, total: 48_000, plan: 39_000, tone: "bad" },
    ],
    by_project: [
      { project_code: "P5", project_name: "In-product assistant", bucket: false, token_spend: 40_000, token_budget: 30_000,
        other_opex: 5_000, opex_plan: 5_000, capex: 0, capex_plan: 0, total: 45_000, plan: 35_000, variance: 10_000, tone: "bad" },
      { project_code: "NO_PROJECT", project_name: "NO_PROJECT", bucket: true, token_spend: 50_000, token_budget: 49_000,
        other_opex: 0, opex_plan: 0, capex: 0, capex_plan: 0, total: 50_000, plan: 49_000, variance: 1_000, tone: "neutral" },
      { project_code: "P8", project_name: "Pricing agent", bucket: false, token_spend: 0, token_budget: 0,
        other_opex: 0, opex_plan: 0, capex: 6_800, capex_plan: 7_500, total: 6_800, plan: 7_500, variance: -700, tone: "neutral" },
    ],
    attention: [],
    ...over,
  };
}

describe("AI spend panels", () => {
  it("shows all-in AI spend, token spend vs budget, other spend vs plan and the full-year forecast", () => {
    const html = renderToStaticMarkup(<SpendPanels s={spend()} copy={COPY} />);
    expect(html).toContain("$378K");                                   // 350K OpEx + 28K CapEx
    expect(html).toContain("$13K (5%) over budget");
    expect(html).toContain("$488K");                                   // FY all-in: 372 + 81 + 35
    expect(html).toContain("$31K (9%) over budget");
    expect(html).toContain("Nov–Dec 2026");
    expect(html).toContain("on plan");                                 // OpEx within 1%
    expect(html).toContain("0.36%");
  });

  it("never breaks out provisioned throughput", () => {
    expect(renderToStaticMarkup(<SpendPanels s={spend()} copy={COPY} />)).not.toMatch(/provisioned|throughput|\bPT\b/i);
  });

  it("states a variance once, in words", () => {
    expect(vsPlan(27_598, 28_137, "plan")).toBe("$539 (2%) under plan");
    expect(vsPlan(100, 100.5)).toBe("on budget");
    expect(vsPlan(5, 0)).toBe("no budget");
  });

  it("labels the three coverages, lists no-project spend by BU, and shows unallocated only when present", () => {
    const html = renderToStaticMarkup(<SpendPanels s={spend()} copy={getOverlay("capmarkets").aiRoi} />);
    expect(html).toContain("Desk-code coverage of token spend");
    expect(html).toContain("Desk-code coverage of other spend");
    expect(html).toContain("Project-cost coverage");
    expect(html).toContain("No desk code by entity");
    expect(html).toContain("$34.7K");                                  // the no-project total
    expect(html).toContain('data-testid="ai-roi-unallocated"');
    const none = renderToStaticMarkup(<SpendPanels s={spend({ unallocated: null })} copy={COPY} />);
    expect(none).not.toContain('data-testid="ai-roi-unallocated"');
  });

  it("hides the programme-level panels for a project, keeps the buckets for 'no project code'", () => {
    expect(spendScope("all")).toEqual({ coverage: true, noProject: true, unallocated: true, byProject: true });
    expect(spendScope("P1")).toEqual({ coverage: false, noProject: false, unallocated: false, byProject: false });
    expect(spendScope("none")).toEqual({ coverage: false, noProject: true, unallocated: true, byProject: false });
    const one = spend({ selection: { ...BASE.selection, project: "P1" } });
    const html = renderToStaticMarkup(<SpendPanels s={one} copy={COPY} />);
    for (const id of ["ai-roi-coverage", "ai-roi-no-project", "ai-roi-unallocated"]) expect(html).not.toContain(id);
  });

  it("shows % of revenue as not applicable for a project selection", () => {
    const html = renderToStaticMarkup(<SpendPanels s={spend({ pct_of_revenue: { value: null, na: "not_applicable" } })} copy={COPY} />);
    expect(html).toContain("Not applicable");
  });
});

const METHOD: AiRoiMethodologyV2 = {
  ...BASE,
  parameters: { materiality_usd: 1000, project_cost_coverage_threshold: 0.5, close_day: 5, open_period: "2026-06",
    pricing_basis: "list price x price_multiplier", price_multiplier: { hosted: 0.8, pt: 1, external: 1 },
    low_base_share: 0.01,
    status: { on_track_min_plan_ratio: 0.8, at_risk_max_plan_ratio: 0.5, at_risk_net_return_months: 3, min_months_live: 3,
      ramp_up_months: 9, build_watch_overrun: 0.05, build_at_risk_overrun: 0.15, as_at: "2026-06" },
  },
  data_quality: { project_code_coverage: { value: 0.81 }, project_cost_coverage: { value: 0.8 },
    unallocated_share: { value: 0.046 }, pending_share: { value: 0.11 }, modelled_share: { value: 0.16 }, flagged_claims: 1 },
};

describe("Methodology", () => {
  it("links the calculation reference, which shows each figure's parameters and where it is computed", () => {
    expect(renderToStaticMarkup(<Methodology m={METHOD} copy={COPY} />)).toContain('data-testid="ai-roi-reference-open"');
    const html = renderToStaticMarkup(<ReferenceItem copy={getOverlay("capmarkets").aiRoi} it={{
      term: "cost_coverage", title: "Project-cost coverage", body: "Share of token spend on {groups} with cost.",
      formula: null, na: [{ reason: "low_project_cost_coverage", label: "Low cost coverage", title: "" }],
      params: [{ key: "project_cost_coverage_threshold", value: 0.5, unit: "share", meaning: "n/a below this" }],
      computed_in: { python: "ai_roi_engine.measures.coverage", metric_view: "Project Cost Coverage", sql: null } }} />);
    for (const t of ["on desks with cost", "project_cost_coverage_threshold", ">50%<", "n/a: low cost coverage",
      "ai_roi_engine.measures.coverage", "Project Cost Coverage"]) expect(html, t).toContain(t);
    expect(html).not.toContain("SQL");
    expect([paramValue({ key: "a", value: 1000, unit: "USD", meaning: "" }),
      paramValue({ key: "b", value: 3, unit: "months", meaning: "" })]).toEqual(["$1,000", "3 months"]);
  });

  it("says how much of the AI spend return on token spend covers", () => {
    const m: AiRoiMethodologyV2 = { ...METHOD, data_quality: { ...METHOD.data_quality, token_share_of_ai_spend: { value: 0.68 } } };
    const html = renderToStaticMarkup(<Methodology m={m} copy={getOverlay("energy").aiRoi} />);
    expect(html).toMatch(/ai-roi-rotu-scope[^>]*>Token spend is 68% of all-in AI/);
    expect(renderToStaticMarkup(<Methodology m={METHOD} copy={getOverlay("energy").aiRoi} />))
      .not.toContain("ai-roi-rotu-scope");
  });

  it("shows where the consolidated target comes from, so a move in it can be explained", () => {
    const m: AiRoiMethodologyV2 = { ...METHOD, parameters: { ...METHOD.parameters, targets: {
      default_return: 2, business_units: [], projects: [], rule: "",
      mix: [{ kind: "unit", token_spend: 80_000, share: { value: 0.8 }, target: { value: 2.4 } },
            { kind: "untagged", token_spend: 15_000, share: { value: 0.15 }, target: { value: 2 } },
            { kind: "unallocated", token_spend: 5_000, share: { value: 0.05 }, target: { value: 0 } }] } } };
    const html = renderToStaticMarkup(<Methodology m={m} copy={getOverlay("energy").aiRoi} />);
    const mix = html.slice(html.indexOf('data-testid="ai-roi-target-mix"'));
    for (const t of ["80%", "+240%", "Spend with no", "15%", "Corporate unallocated spend", "target break-even"]) {
      expect(mix, t).toContain(t);
    }
  });

  it("states the parameters and disclosures from the API in plain language", () => {
    const html = renderToStaticMarkup(<Methodology m={METHOD} copy={getOverlay("energy").aiRoi} />);
    // the parameters are rendered on the server (test_ai_roi_engine_explain); these are the defaults
    for (const t of ["day 5", "9 months", "over plan by more than 5%", "15%",
      "Customer-facing AI (Cost of Energy)", "capped at 150%", "synthetic", "never posted"]) {
      expect(html, t).toContain(t);
    }
    expect(html).not.toMatch(/\bPT\b|per cell/);                       // the API's terse wording is restated
    expect(html).toMatch(/^<details/);                                // collapsed by default
    expect(html).not.toContain('data-testid="ai-roi-data-quality"');   // the coverage panel shows it
    expect(html).not.toContain("When a figure shows n/a");             // each figure's ⓘ says it
  });
});

const EXPORT: AiRoiExportV2 = {
  ...BASE,
  journals: [
    { je_id: "JE-1", je_line: 1, period: "2026-02", account_code: "67000", dr_cr: "D", amount: 10, extra_col: "x" },
    { je_id: "JE-1", je_line: 2, period: "2026-02", account_code: "21000", dr_cr: "C", amount: 10, extra_col: "x" },
  ],
  ledger: [{ period: "2026-02", business_unit_id: "BU-100", amount_usd: 10 }],
  note: "Journals are filtered by posting period.",
};

describe("Export workbook", () => {
  it("has Journals, Ledger and Notes sheets with the right row counts", () => {
    const wb = buildExportWorkbook(XLSX, EXPORT, { industry: "Software & SaaS", entity: "Consolidated", project: "All projects" });
    expect(wb.SheetNames).toEqual(["Journals", "Ledger", "Notes"]);
    const rows = (name: string) => XLSX.utils.sheet_to_json<unknown[]>(wb.Sheets[name], { header: 1 });
    expect(rows("Journals")).toHaveLength(3);                          // header + 2 lines
    expect(rows("Journals")[0]).toEqual(["je_id", "je_line", "period", "account_code", "dr_cr", "amount", "extra_col"]);
    expect(rows("Ledger")).toHaveLength(2);
    const notes = JSON.stringify(rows("Notes"));
    expect(notes).toContain("Journals are filtered by posting period.");
    expect(notes).toContain("2 lines (not posted)");
    expect(exportFileStem(EXPORT)).toBe("ai_roi_all_ytd_2026-06");
  });

  it("says, for a project selection, that the journals cover the whole entity", () => {
    expect(exportProjectNote({ ...DEFAULT_SELECTION, project: "P1" }, COPY, "Service agent"))
      .toMatch(/not by project: .* the ledger covers Service agent/);
    expect(exportProjectNote(DEFAULT_SELECTION, COPY, "All projects")).toBeNull();
    const ctx = { industry: "Software & SaaS", entity: "Consolidated", project: "All projects" };
    expect(renderToStaticMarkup(<ExportButton sel={DEFAULT_SELECTION} period="2026-06" copy={COPY} context={ctx} />))
      .toContain("Export journals &amp; ledger");                      // a visible button in the module header
  });
});

describe("Monthly spend and variance by project", () => {
  it("plots all-in spend against the month's plan, marking months over plan by more than 5%", () => {
    const html = renderToStaticMarkup(<SpendTrend s={spend()} copy={COPY} />);
    expect(html).toContain('data-series="plan"');
    expect(html).toMatch(/data-stack="2026-10"[^>]*data-over="true"/);   // 44K vs 38K
    expect(html).not.toMatch(/data-stack="2026-09"[^>]*data-over/);      // 38K vs 37K: within 5%
    expect(html).toMatch(/data-stack="2026-11"[^>]*data-forecast="true"/);
    expect(html).toMatch(/data-stack="2026-10"[\s\S]*?<path[^>]*data-tone="bad"/);     // 16% over: red triangle
    expect(html).toMatch(/data-stack="2026-11"[\s\S]*?<path[^>]*data-tone="bad"/);     // 23% over
  });

  it("ranks projects by overspend, colours how far over, and keeps the bucket last", () => {
    const html = renderToStaticMarkup(<SpendByProject s={spend()} copy={getOverlay("capmarkets").aiRoi} />);
    expect(html).toMatch(/data-project="P5" data-tone="bad"/);           // 29% over
    expect(html.indexOf('data-project="P8"')).toBeLessThan(html.indexOf('data-project="NO_PROJECT"'));
    expect(html).toContain("No desk code");
    expect(html).toContain("Variance by desk");
    expect(html).toContain("+$10.0K (+29%)");
  });
});

describe("Needs attention", () => {
  const desk = getOverlay("capmarkets").aiRoi;

  it("on AI spend: the server's list in the industry's words, worst first", () => {
    const items = attentionOf([(cmSpend as AiRoiSpendV2).attention], desk);
    expect(items[0]).toMatchObject({ tone: "bad", text: "Corporate unallocated is $962 (20%) over plan" });
    expect(items.map((i) => i.text)).not.toContain("No desk code is $1.3K (7%) over plan");   // a small Watch line
    expect(items.every((i) => !/[{}]/.test(i.text))).toBe(true);
    expect(items.filter((i) => i.text.startsWith("Corporate unallocated"))).toHaveLength(1);   // listed once
    // each line says what to do, in the industry's words, and names its row in the panel it leads to
    expect(items.every((i) => i.next && !/[{}]/.test(i.next))).toBe(true);
    expect(items[0]).toMatchObject({ key: "UNALLOCATED", target: "ai-roi-spend-by-project" });
  });

  it("on the Overview: the headline's and the portfolio's lists merged, red first, then by money at stake", () => {
    const items = attentionOf([(cmSummary as AiRoiSummaryV2).attention, (cmPortfolio as AiRoiPortfolioV2).attention], desk);
    expect(items.map((i) => i.text).slice(0, 3)).toEqual(["ETF desk: Review, 67% of target on $160K forecast AI spend",
      "Finance & control: Review, 84% of target on $29K forecast AI spend",
      "Approved benefits are 70% of plan, $194K short"]);
    expect(attentionOf([(cmSummary as AiRoiSummaryV2).attention, null], desk)).toHaveLength(2);   // portfolio loading
  });
});

describe("Genie and dashboard links", () => {
  it("are shown only once the API sends them, each opening in a new tab", () => {
    expect(renderToStaticMarkup(<AssetLinks links={null} />)).toBe("");
    expect(renderToStaticMarkup(<AssetLinks links={undefined} />)).toBe("");
    const html = renderToStaticMarkup(<AssetLinks links={{ genie: "https://w/genie/rooms/1", dashboard: null }} />);
    expect(html).toContain('href="https://w/genie/rooms/1"');
    expect(html).toContain('target="_blank"');
    expect(html).toContain('rel="noopener noreferrer"');
    expect(html).toContain("Ask Genie");
    expect(html).not.toContain("Dashboard");
  });
});
