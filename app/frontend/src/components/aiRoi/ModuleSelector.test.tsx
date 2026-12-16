import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { AiRoiOptions } from "../../api";
import { DEFAULT_SELECTION, selectionFromQuery, selectionToQuery, validSelection } from "../../lib/aiRoiFormat";
import { getOverlay } from "../../lib/industries";
import { ModuleSelector, WindowCaption, applyChoice, entityOptions, entityValue, hasData, projectOptions, windowAndComparison } from "./ModuleSelector";
import { applyWindow, compareOptions, windowLabel, windowMonths } from "./PeriodPicker";

const OPTIONS: AiRoiOptions = {
  available: true, units: {},
  regions: [
    { region: "EMEA", legal_entities: [
      { legal_entity_id: "LE-01", legal_entity_name: "Acme BV", business_units: [
        { business_unit_id: "BU-100", business_unit_name: "Retail" },
        { business_unit_id: "BU-200", business_unit_name: "Wholesale" }] }] },
    { region: "AMER", legal_entities: [
      { legal_entity_id: "LE-02", legal_entity_name: "Acme Inc", business_units: [
        { business_unit_id: "BU-300", business_unit_name: "Online" }] }] },
  ],
  business_lines: ["Foods & Nutrition"],
  projects: [{ project_code: "P1", project_name: "Copilot", launch_period: "2025-03", has_project_cost: true },
    { project_code: "P2", project_name: "Pricing agent", launch_period: "2025-09", has_project_cost: false }],
  close_period: "2026-06", first_period: "2024-10", windows: ["mtd", "pm", "qtd", "ytd", "py", "t12m", "fy", "custom"],
  compares: ["prior", "prior_year", "budget"],
};

describe("ModuleSelector", () => {
  it("lists entities as region → legal entity → business unit, then business lines", () => {
    const opts = entityOptions(OPTIONS);
    expect(opts.map((o) => o.value)).toEqual([
      "consolidated:ALL",
      "region:EMEA", "legal_entity:LE-01", "business_unit:BU-100", "business_unit:BU-200",
      "region:AMER", "legal_entity:LE-02",                       // its only unit, BU-300, is the same line
      "business_line:Foods & Nutrition",
    ]);
    expect(opts.find((o) => o.value === "business_unit:BU-100")).toMatchObject({ group: "EMEA", hint: "Business unit" });
    expect(opts.find((o) => o.value === "legal_entity:LE-02")).toMatchObject({ hint: "Online" });   // as the tables name it
    expect(opts.find((o) => o.value === "legal_entity:LE-01")).toMatchObject({ hint: "Legal entity" });
    expect(opts.at(-1)).toMatchObject({ group: "Business line" });
    expect(entityValue({ scope_type: "business_unit", scope_id: "BU-300" }, OPTIONS)).toBe("legal_entity:LE-02");
    expect(entityValue({ scope_type: "business_unit", scope_id: "BU-100" }, OPTIONS)).toBe("business_unit:BU-100");
  });

  it("lists projects under the overlay's grouping label, with the no-code bucket last", () => {
    const capm = projectOptions(OPTIONS, getOverlay("capmarkets").aiRoi);
    expect(capm.map((o) => o.value)).toEqual(["all", "P1", "P2", "none"]);
    expect(capm[0].label).toBe("All desks");
    expect(capm[1].group).toBe("Desk");
    expect(capm.at(-1)?.label).toBe("No desk code");
    expect(projectOptions(OPTIONS, getOverlay("software").aiRoi)[0].label).toBe("All projects");
  });

  it("greys out the projects the chosen entity has no figures for", () => {
    const opts: AiRoiOptions = { ...OPTIONS, projects: [
      { ...OPTIONS.projects[0], business_units: ["BU-100"], business_lines: ["Foods & Nutrition"] },
      { ...OPTIONS.projects[1], business_units: ["BU-300"], business_lines: [] }] };
    const copy = getOverlay("software").aiRoi;
    const at = (scope_type: string, scope_id: string) =>
      projectOptions(opts, copy, { scope_type: scope_type as never, scope_id }).filter((o) => o.value.startsWith("P"));
    expect(at("consolidated", "ALL").map((o) => o.disabled)).toEqual([false, false]);
    expect(at("region", "EMEA")).toMatchObject([{ value: "P1", disabled: false, group: "Project" },
      { value: "P2", disabled: true, group: "No data for All of EMEA" }]);
    expect(at("legal_entity", "LE-02").map((o) => [o.value, o.disabled])).toEqual([["P2", false], ["P1", true]]);
    expect(at("business_unit", "BU-200").every((o) => o.disabled)).toBe(true);
    expect(hasData(opts.projects[0], { scope_type: "business_line", scope_id: "Foods & Nutrition" }, opts)).toBe(true);
    expect(hasData(OPTIONS.projects[1], { scope_type: "business_unit", scope_id: "BU-200" }, OPTIONS)).toBe(true);  // an older server
  });

  it("counts each window's months as the API does, relative to the global month", () => {
    const at = (window: string, extra = {}) => windowMonths({ ...DEFAULT_SELECTION, window, ...extra } as never, "2026-05");
    expect(at("mtd")).toEqual(["2026-05"]);
    expect(at("pm")).toEqual(["2026-04"]);
    expect(at("qtd")).toEqual(["2026-04", "2026-05"]);
    expect(at("ytd")).toHaveLength(5);
    expect(at("py")).toEqual(Array.from({ length: 12 }, (_, i) => `2025-${String(i + 1).padStart(2, "0")}`));
    expect(at("t12m")[0]).toBe("2025-06");
    expect(at("fy").at(-1)).toBe("2026-12");
    expect(at("custom", { start: "2025-11", end: "2026-02" })).toEqual(["2025-11", "2025-12", "2026-01", "2026-02"]);
    expect(windowLabel({ ...DEFAULT_SELECTION, window: "pm" }, "2026-05")).toBe("Last month · Apr 2026");
    expect(windowLabel({ ...DEFAULT_SELECTION, window: "custom", start: "2026-02", end: "2026-04" }, "2026-05"))
      .toBe("Feb–Apr 2026");
  });

  it("offers 'prior' only where it differs from a year earlier, and keeps a comparison the window offers", () => {
    const opts = (window: string, extra = {}) =>
      compareOptions({ ...DEFAULT_SELECTION, window, ...extra } as never, "2026-05").map((o) => `${o.value}:${o.label}`);
    expect(opts("pm")).toEqual(["prior:vs the month before", "prior_year:vs same month last year", "budget:vs budget"]);
    expect(opts("py")).toEqual(["prior_year:vs the year before", "budget:vs budget"]);
    expect(opts("custom", { start: "2026-02", end: "2026-04" })[0]).toBe("prior:vs the 3 months before");
    const mtd = { ...DEFAULT_SELECTION, window: "mtd" as const, compare: "prior" as const };
    expect(applyWindow(mtd, "ytd").compare).toBe("prior_year");
    expect(applyWindow(mtd, "custom", { start: "2026-01", end: "2026-03" })).toMatchObject(
      { window: "custom", compare: "prior", start: "2026-01", end: "2026-03" });
    expect(applyWindow({ ...mtd, window: "custom", start: "2026-01", end: "2026-03" }, "qtd")).not.toHaveProperty("start");
  });

  it("writes the chosen selection to the hash, a custom range as its months", () => {
    let sel = applyChoice(DEFAULT_SELECTION, "entity", "business_line:Foods & Nutrition");
    sel = applyChoice(sel, "project", "P2");
    sel = { ...applyWindow(sel, "qtd"), compare: "budget" };
    const q = selectionToQuery(sel, "by=matrix");
    expect(selectionFromQuery(q)).toEqual({ scope_type: "business_line", scope_id: "Foods & Nutrition", project: "P2",
      window: "qtd", compare: "budget" });
    expect(new URLSearchParams(q).get("by")).toBe("matrix");
    const range = selectionToQuery(applyWindow(DEFAULT_SELECTION, "custom", { start: "2026-02", end: "2026-04" }));
    expect(range).toBe("window=custom&from=2026-02&to=2026-04");
    expect(selectionFromQuery(range)).toMatchObject({ window: "custom", start: "2026-02", end: "2026-04" });
    expect(selectionFromQuery("window=custom&from=2026-05&to=2026-02").window).toBe("ytd");   // no valid range
    expect(validSelection(selectionFromQuery("window=custom&from=2020-01&to=2027-01"), OPTIONS))
      .toMatchObject({ start: "2024-10", end: "2026-06" });                                   // kept within the data
    expect(validSelection(selectionFromQuery("window=custom&from=2022-01&to=2026-06"),
                          { ...OPTIONS, first_period: null }).start).toBe("2023-07");          // at most 36 months
  });

  it("renders the current choices with the industry's grouping label", () => {
    const capm = renderToStaticMarkup(<ModuleSelector sel={{ ...DEFAULT_SELECTION, project: "P1" }} options={OPTIONS}
      period="2026-06" copy={getOverlay("capmarkets").aiRoi} onChange={() => undefined} />);
    expect(capm).toContain("Desk");
    expect(capm).toContain("Copilot");
    expect(capm).toContain("Consolidated");
    expect(capm).toContain("Year to date · Jan–Jun 2026");
    expect(capm).toContain("vs last year");
    const sw = renderToStaticMarkup(<ModuleSelector sel={DEFAULT_SELECTION} options={OPTIONS} period="2026-06"
      copy={getOverlay("software").aiRoi} onChange={() => undefined} against="vs plan" />);
    expect(sw).toContain("vs plan");
    expect(sw).not.toContain('aria-label="Comparison"');
    expect(sw).toContain("Project");
    expect(sw).toContain("All projects");
    expect(sw).not.toContain("Desk");
  });

  it("labels the window with its actual months and its comparison", () => {
    const months = (actual: string[], forecast: string[], compare: string[]) => ({ actual, forecast, compare });
    expect(windowAndComparison({ compare: "prior", months: months(["2026-04", "2026-05", "2026-06"], [],
                                                          ["2026-01", "2026-02", "2026-03"]) })).toBe("Q2 2026 vs Q1 2026");
    expect(windowAndComparison({ compare: "budget", months: months(["2026-01", "2026-02"], ["2026-03"], []),
                         against: "vs plan" })).toBe("Q1 2026 vs plan");
  });

  it("captions only what the label doesn't say: the forecast months and the data-start note", () => {
    const early = renderToStaticMarkup(<WindowCaption
      months={{ actual: ["2025-01"], forecast: [], compare: ["2024-01"] }}
      missing={{ actual: [], compare: ["2024-01"] }} firstPeriod="2024-10" />);
    expect(early).toContain("No data before Oct 2024");
    const fy = renderToStaticMarkup(<WindowCaption
      months={{ actual: ["2026-01", "2026-02"], forecast: ["2026-03", "2026-04"], compare: [] }}
      missing={{ actual: [], compare: [] }} firstPeriod={null} />);
    expect(fy).toContain("Mar–Apr 2026 forecast");
    expect(renderToStaticMarkup(<WindowCaption months={{ actual: ["2026-01"], forecast: [], compare: [] }}
      missing={{ actual: [], compare: [] }} firstPeriod={null} />)).toBe("");      // the label says it all
  });
});
