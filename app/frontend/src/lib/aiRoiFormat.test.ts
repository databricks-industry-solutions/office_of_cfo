import { describe, expect, it } from "vitest";
import type { AiRoiOptions } from "../api";
import {
  DEFAULT_SELECTION, compareLabel, effectivePeriod, fmtRatio, fmtTarget, lastClosed, fmtShare, fmtUsd, missingNote,
  monthsLabel, naLabel, naTitle, ratioDisplay, selectionFromQuery, selectionToQuery, validSelection,
} from "./aiRoiFormat";

describe("ratios", () => {
  it("render as signed percentages", () => {
    expect(fmtRatio({ value: 2.09 })).toBe("+209%");
    expect(fmtRatio({ value: -0.124 })).toBe("−12%");
    expect(fmtRatio({ value: 0 })).toBe("0%");
    expect(fmtRatio({ value: 0.0004 })).toBe("0%");
  });

  it("give every n/a reason its own label and tooltip", () => {
    const reasons = ["no_data", "below_materiality", "negative_spend", "no_project_cost",
      "low_project_cost_coverage", "not_applicable", "no_revenue", "no_token_spend"] as const;
    const labels = reasons.map(naLabel);
    expect(new Set(labels).size).toBe(reasons.length);
    for (const r of reasons) expect(naTitle(r).length).toBeGreaterThan(20);
    expect(fmtRatio({ value: null, na: "below_materiality" })).toBe("n/a");
    expect(ratioDisplay({ value: null, na: "no_project_cost" })).toMatchObject({
      text: "n/a", tone: "na", label: naLabel("no_project_cost"),
    });
  });

  it("mark low-base ratios", () => {
    const d = ratioDisplay({ value: 3.5, low_base: true });
    expect(d).toMatchObject({ text: "+350%", tone: "low_base" });
    expect(d.title).toMatch(/1%/);
    expect(ratioDisplay({ value: 0.5 }).tone).toBe("normal");
  });

  it("shares are unsigned, with decimals when small", () => {
    expect(fmtShare({ value: 0.3194 })).toBe("32%");
    expect(fmtShare({ value: 0.003621 })).toBe("0.36%");
    expect(fmtShare({ value: null, na: "no_revenue" })).toBe("n/a");
  });
});

describe("targets", () => {
  it("read as ratios, and a zero target as break-even", () => {
    expect(fmtTarget({ value: 1.97 })).toBe("+197%");
    expect(fmtTarget({ value: 0 })).toBe("break-even");
    expect(fmtTarget({ value: 0.004 })).toBe("break-even");
    expect(fmtTarget({ value: null })).toBe("n/a");
  });
});

describe("money", () => {
  it("is compact, and a missing figure is a dash", () => {
    expect(fmtUsd(261_500)).toBe("$262K");
    expect(fmtUsd(1_250_000)).toBe("$1.3M");
    expect(fmtUsd(-4_200)).toBe("−$4.2K");
    expect(fmtUsd(null)).toBe("—");
  });

  // the engine's table (test_ai_roi_engine_explain.py USD): a sentence from the server and a tile here agree
  it.each([
    [null, "—"],
    [0, "$0"],
    [0.4, "$0"],
    [0.5, "$1"],
    [-0.5, "−$1"],
    [-0.3, "−$0"],
    [2.5, "$3"],
    [999.4, "$999"],
    [999.5, "$1.0K"],
    [1234.5, "$1.2K"],
    [1250, "$1.3K"],
    [-4200, "−$4.2K"],
    [9949, "$9.9K"],
    [9950, "$10K"],
    [9999.4, "$10K"],
    [9999.5, "$10K"],
    [10000, "$10K"],
    [10499, "$10K"],
    [10500, "$11K"],
    [-10500, "−$11K"],
    [404321, "$404K"],
    [999499, "$999K"],
    [999500, "$1.0M"],
    [1050000, "$1.1M"],
    [1250000, "$1.3M"],
    [1350000, "$1.4M"],
    [-2450000, "−$2.5M"],
    [12345678.9, "$12.3M"],
    [1000000000, "$1000.0M"],
  ] as [number | null, string][])("writes %s as %s, as the engine does", (v, text) => {
    expect(fmtUsd(v)).toBe(text);
  });
});

describe("month labels", () => {
  it("name the months covered", () => {
    expect(monthsLabel([])).toBe("");
    expect(monthsLabel(["2026-06"])).toBe("Jun 2026");
    expect(monthsLabel(["2026-04", "2026-05", "2026-06"])).toBe("Q2 2026");
    expect(monthsLabel(["2026-01", "2026-02", "2026-03", "2026-04"])).toBe("Jan–Apr 2026");
    expect(monthsLabel(Array.from({ length: 12 }, (_, i) => `2025-${String(i + 1).padStart(2, "0")}`)))
      .toBe("FY 2025");
    expect(monthsLabel(["2025-07", "2025-08", "2026-06"])).toBe("Jul 2025 – Jun 2026");
  });

  it("name the comparison, and budget by name", () => {
    expect(compareLabel("prior", ["2026-04", "2026-05", "2026-06"])).toBe("vs Q2 2026");
    expect(compareLabel("prior_year", ["2025-01", "2025-02"])).toBe("vs Jan–Feb 2025");
    expect(compareLabel("budget", ["2026-01"])).toBe("vs budget");
  });

  it("explain a comparison with no data", () => {
    expect(missingNote({ actual: [], compare: [] }, "2024-10")).toBeNull();
    expect(missingNote({ actual: [], compare: ["2024-08", "2024-09"] }, "2024-10"))
      .toBe("No data before Oct 2024");
  });
});

const OPTIONS: AiRoiOptions = {
  available: true, units: {},
  regions: [{ region: "EMEA", legal_entities: [{ legal_entity_id: "LE-01", legal_entity_name: "Acme BV",
    business_units: [{ business_unit_id: "BU-100", business_unit_name: "Retail" }] }] }],
  business_lines: ["Cloud"],
  projects: [{ project_code: "P1", project_name: "Copilot", launch_period: "2025-03", has_project_cost: true }],
  close_period: "2026-06", first_period: "2024-10", windows: ["mtd", "qtd", "ytd", "t12m", "fy"],
  compares: ["prior", "prior_year", "budget"],
};

describe("selection in the URL hash", () => {
  it("defaults to consolidated, all projects, YTD vs prior year, and leaves defaults out", () => {
    expect(DEFAULT_SELECTION).toEqual({ scope_type: "consolidated", scope_id: "ALL", project: "all",
      window: "ytd", compare: "prior_year" });
    expect(selectionToQuery(DEFAULT_SELECTION)).toBe("");
  });

  it("round-trips, keeping other query keys", () => {
    const sel = { scope_type: "business_unit", scope_id: "BU-100", project: "P1", window: "qtd",
      compare: "budget" } as const;
    const q = selectionToQuery(sel, "tab=matrix");
    expect(q).toContain("tab=matrix");
    expect(selectionFromQuery(q)).toEqual(sel);
    expect(selectionToQuery(DEFAULT_SELECTION, q)).toBe("tab=matrix");
  });

  it("falls back to the defaults on invalid values", () => {
    expect(selectionFromQuery("scope_type=planet&scope_id=X&window=decade&compare=forecast&project=%20"))
      .toEqual(DEFAULT_SELECTION);
    expect(selectionFromQuery("scope_type=business_unit")).toEqual(DEFAULT_SELECTION);
    expect(selectionFromQuery("window=qtd&compare=prior")).toMatchObject({ window: "qtd", compare: "prior" });
    // a year window's "prior" is the year before: shown as "prior year"
    expect(selectionFromQuery("window=t12m&compare=prior")).toMatchObject({ window: "t12m", compare: "prior_year" });
  });

  it("drops ids the industry does not have", () => {
    expect(validSelection({ ...DEFAULT_SELECTION, scope_type: "business_unit", scope_id: "BU-100", project: "P1" },
      OPTIONS)).toMatchObject({ scope_id: "BU-100", project: "P1" });
    expect(validSelection({ ...DEFAULT_SELECTION, scope_type: "business_unit", scope_id: "BU-999", project: "P9" },
      OPTIONS)).toEqual(DEFAULT_SELECTION);
    expect(validSelection({ ...DEFAULT_SELECTION, scope_type: "business_line", scope_id: "Cloud" }, OPTIONS).scope_id)
      .toBe("Cloud");
    expect(validSelection({ ...DEFAULT_SELECTION, project: "none" }, OPTIONS).project).toBe("none");
  });

  it("keeps the global period within the module's data", () => {
    expect(effectivePeriod("", OPTIONS)).toBe("2026-06");
    expect(effectivePeriod("2026-03", OPTIONS)).toBe("2026-03");
    expect(effectivePeriod("2026-09", OPTIONS)).toBe("2026-06");
    expect(effectivePeriod("2023-01", OPTIONS)).toBe("2024-10");
  });

  it("ends the headline windows at the last closed month, not the month in close", () => {
    const closed = { ...OPTIONS, last_closed: "2026-05" };
    expect(lastClosed(closed)).toBe("2026-05");
    expect(lastClosed(OPTIONS)).toBe("2026-06");                          // an older API: the open month
    expect(effectivePeriod("", closed)).toBe("2026-05");
    expect(effectivePeriod("2026-06", closed)).toBe("2026-05");
    expect(effectivePeriod("2026-03", closed)).toBe("2026-03");
  });
});
