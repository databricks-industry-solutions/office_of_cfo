import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { AiRoiHttpError } from "../api";
import { AiRoiErrorBoundary } from "../components/aiRoi/ErrorBoundary";
import { AiRoiState, toLoad } from "../components/aiRoi/data";
import { MODULE_GROUPS, PAGES } from "../nav";
import { layoutForPage } from "./pageLayout";
import { INDUSTRIES, getOverlay } from "./industries";

describe("AI ROI overlay copy", () => {
  it("every industry has the v2 fields", () => {
    for (const id of INDUSTRIES) {
      const c = getOverlay(id).aiRoi;
      expect(c.groupingLabel, id).toBeTruthy();
      expect(c.groupingNoun, id).toBeTruthy();
      for (const k of ["revenue_uplift", "cost_reduction", "productivity:headcount_reduction",
        "productivity:hiring_savings"]) expect(c.benefitTypeLabels[k], `${id} ${k}`).toBeTruthy();
      expect(Object.keys(c.bucketLabels).sort()).toEqual(["NO_PROJECT", "SHARED_PROJECT_COST", "UNALLOCATED"]);
      expect(c.customerFacingLabel).toMatch(/^Customer-facing AI \(.+\)$/);
    }
  });

  it("capmarkets groups by desk; every other industry by project", () => {
    for (const id of INDUSTRIES) {
      expect(getOverlay(id).aiRoi.groupingLabel).toBe(id === "capmarkets" ? "Desk" : "Project");
    }
    expect(getOverlay("energy").aiRoi.customerFacingLabel).toBe("Customer-facing AI (Cost of Energy)");
  });
});

describe("AI ROI pages", () => {
  const V1 = ["ai-roi-executive", "ai-roi-roi", "ai-roi-org", "ai-roi-efficiency"];

  it("are the three v2 tabs and the claims, in order, each its own topic", () => {
    expect(MODULE_GROUPS["ai-roi"].map((g) => g.pages)).toEqual(
      [["ai-roi-overview"], ["ai-roi-spend"], ["ai-roi-benefits"], ["ai-roi-claims"]]);
    expect(MODULE_GROUPS["ai-roi"].map((g) => g.label)).toEqual(["Overview", "AI spend", "Benefits", "Claims"]);
    for (const id of ["ai-roi-overview", "ai-roi-spend", "ai-roi-benefits", "ai-roi-claims"] as const) {
      expect(layoutForPage(id)).toBe("wide");
    }
  });

  it("no v1 id is left", () => {
    const ids: string[] = PAGES.map((p) => p.id);
    for (const id of V1) expect(ids).not.toContain(id);
  });
});

describe("AI ROI module states", () => {
  it("classify responses and failures", () => {
    expect(toLoad({ available: true, x: 1 })).toMatchObject({ status: "ready" });
    expect(toLoad({ available: false, reason: "AI ROI tables not seeded", code: "not_seeded" }))
      .toEqual({ status: "unavailable", reason: "AI ROI tables not seeded", code: "not_seeded" });
    expect(toLoad(new AiRoiHttpError(503, "org unavailable"))).toMatchObject({ status: "error", retryable: true });
    expect(toLoad(new AiRoiHttpError(400, "unknown project 'X'")))
      .toMatchObject({ status: "error", retryable: false, message: expect.stringContaining("unknown project") });
    expect(toLoad(new TypeError("Failed to fetch"))).toMatchObject({ status: "error", retryable: true });
  });

  it("render not available, and a retry for transient failures", () => {
    const unavailable = renderToStaticMarkup(
      <AiRoiState load={{ status: "unavailable", reason: "", code: "not_seeded" }}>{() => "data"}</AiRoiState>);
    expect(unavailable).toContain("AI ROI data not available");
    expect(unavailable).not.toContain("data<");
    const retry = renderToStaticMarkup(
      <AiRoiState load={{ status: "error", message: "AI ROI data is temporarily unavailable.", retryable: true,
        retry: () => undefined }}>{() => "data"}</AiRoiState>);
    expect(retry).toContain("Retry");
    const bad = renderToStaticMarkup(
      <AiRoiState load={{ status: "error", message: "This selection can't be shown", retryable: false,
        retry: () => undefined }}>{() => "data"}</AiRoiState>);
    expect(bad).not.toContain("Retry");
    expect(renderToStaticMarkup(<AiRoiState load={{ status: "ready", data: 7 }}>{(n) => `n=${n}`}</AiRoiState>))
      .toContain(">n=7<");
    // while the next payload loads, the last one stays on screen (dimmed), never a blank skeleton
    const refreshing = renderToStaticMarkup(
      <AiRoiState load={{ status: "ready", data: 7, refreshing: true }}>{(n) => `n=${n}`}</AiRoiState>);
    expect(refreshing).toContain(">n=7<");
    expect(refreshing).toContain('aria-busy="true"');
  });

  it("the error boundary keeps a crash inside the module", () => {
    const b = new AiRoiErrorBoundary({ children: "content" });
    expect(renderToStaticMarkup(<>{b.render()}</>)).toBe("content");
    b.state = AiRoiErrorBoundary.getDerivedStateFromError(new Error("boom"));
    const html = renderToStaticMarkup(<>{b.render()}</>);
    expect(html).toContain("The AI ROI module could not be shown");
    expect(html).toContain("rest of the app is unaffected");
  });
});
