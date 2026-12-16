import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { AiRoiContributionV2, AiRoiPortfolioProject, AiRoiPortfolioV2, AiRoiQuadrant, AiRoiValue } from "../../api";
import cmPortfolio from "../../test/fixtures/aiRoi/capmarkets.ytd.portfolio.json";
import { getOverlay } from "../../lib/industries";
import { Contribution, contributionBy } from "./Contribution";
import { Portfolio, ProjectTip } from "./Portfolio";
import { LIST_ROWS, MAX_LABELS, PortfolioQuadrants, labelled } from "./PortfolioQuadrants";

const BASE = {
  available: true as const,
  selection: { scope_type: "consolidated" as const, scope_id: "ALL", project: "all", period: "2026-06",
    window: "ytd" as const, compare: "prior_year" as const, close_period: "2026-06", first_period: "2024-07" },
  months: { actual: ["2026-01"], forecast: [], compare: ["2025-01"] },
  missing_months: { actual: [], compare: [] }, units: {},
};

/** Stands in for the server (``ai_roi_engine/portfolio.py``) on hand-built projects: the share of target, the
 *  placement, the median split and the quadrants. The fixture test below checks the card against the real thing. */
const share = (v?: { rotu: AiRoiValue; rotu_target?: AiRoiValue }) =>
  (v?.rotu.value == null ? null : (v.rotu.value + 1) / ((v.rotu_target?.value ?? 0) + 1));
const reached = (a: number | null) => ({ value: a, tone: a == null ? "neutral" as const : a >= 1 ? "good" as const : "bad" as const });
function serve(projects: AiRoiPortfolioProject[]): { projects: AiRoiPortfolioProject[]; split: number | null } {
  const placed = projects.map((p) => {
    const a = share(p.forward ?? p), spend = (p.forward ?? p).ai_spend ?? 0;
    const placement = p.phase === "build" ? "build" as const : p.flags?.some((f) => f.kind === "too_early")
      ? "too_early" as const : a == null || spend <= 0 ? "no_forecast" as const : "placed" as const;
    return { p, a, spend, placement };
  });
  const spends = placed.filter((x) => x.placement === "placed").map((x) => x.spend).sort((x, y) => x - y);
  const n = spends.length;
  const split = n < 2 ? null : n % 2 ? spends[(n - 1) / 2] : (spends[n / 2 - 1] + spends[n / 2]) / 2;
  const quadrant = (a: number, spend: number): AiRoiQuadrant =>
    a >= 1 ? (spend > split! ? "scale" : "grow") : (spend > split! ? "review" : "watch");
  return { split, projects: placed.map(({ p, a, spend, placement }) => ({
    ...p, position: { attainment: a, placement, quadrant: placement === "placed" && split != null ? quadrant(a!, spend) : null },
    attainment: { actual: reached(share(p)), recent: reached(share(p.recent)), forward: reached(share(p.forward)) },
  })) };
}

function project(code: string, over: Partial<AiRoiPortfolioProject> = {}): AiRoiPortfolioProject {
  return {
    project_code: code, project_name: `Project ${code}`, launch_period: "2025-01", has_project_cost: true,
    owner: "CFO", phase: "run", phase_source: "derived", months_live: 17, ramp_up_months: 9,
    project_spend_to_date: { actual: 50_000, plan: 50_000 },
    rotu: { value: 1.5 }, token_spend: 100_000, ai_spend: 150_000, benefits: 250_000,
    net_ai_return: { value: 100_000 }, evidence_floor_share: { value: 0.8 },
    breakeven: { state: "actual", month: "2025-09" },
    status: "on_track", reason: "Breakeven reached; YTD benefits 99% of plan; 80% metered or attested",
    status_as_at: "2026-06", ytd_benefits: 250_000, ytd_plan: 252_000, ytd_vs_plan: { value: 0.99, tone: "good" },
    position: { attainment: null, placement: "no_forecast", quadrant: null },
    attainment: { actual: reached(null), recent: reached(null), forward: reached(null) }, ...over,
  };
}

/** The card for hand-built projects, placed as the server would. */
function Quadrants({ projects, copy }: { projects: AiRoiPortfolioProject[]; copy: Parameters<typeof PortfolioQuadrants>[0]["copy"] }) {
  const served = serve(projects);
  return <PortfolioQuadrants projects={served.projects} split={served.split} copy={copy} />;
}

const PF_PROJECTS = serve([
    project("P1"),
    project("P2", { status: "at_risk", reason: "YTD benefits 40% of plan (under 60%)", rotu: { value: -0.2 },
      flags: [{ kind: "behind_plan", label: "Behind plan: 40% YTD", severity: "bad" }] }),
    project("P3", { status: "insufficient_data", reason: "No project cost recorded", has_project_cost: false,
      net_ai_return: { value: null, na: "no_project_cost" }, breakeven: { state: "na", month: null, na: "no_project_cost" },
      rotu: { value: 4, low_base: true }, ai_spend: 2_000,
      flags: [{ kind: "no_cost", label: "No project cost: tokens only", severity: "info" },
              { kind: "modelled", label: "Mostly modelled: 0% metered or attested", severity: "warn" }] }),
    project("P9", { months_live: 1, status: "insufficient_data", reason: "Live 1 month since go-live (under 3)",
      flags: [{ kind: "too_early", label: "Too early to judge: live 1 month", severity: "info" }] }),
    project("P7", { phase: "ramp_up", months_live: 5, rotu: { value: -0.6 }, net_ai_return: { value: -9_000 },
      reason: "Ramp-up month 6 of 9: YTD benefits 92% of plan; net return still negative, as expected while ramping up",
      flags: [{ kind: "ramp_up", label: "Ramping up, 5 of 9 months", severity: "info" }] }),
    project("P8", { phase: "build", phase_source: "register", months_live: null, launch_period: "2026-12",
      rotu: { value: null, na: "no_data" }, token_spend: 0, ai_spend: 40_000, benefits: 0,
      reason: "In build: spend to date 98% of plan", breakeven: { state: "not_within_forecast", month: null } }),
]);
const PF: AiRoiPortfolioV2 = {
  ...BASE,
  projects: PF_PROJECTS.projects, spend_split: { rule: "median", value: PF_PROJECTS.split }, attention: [],
  buckets: [{ key: "NO_PROJECT", bucket: true, token_spend: 50_000, ai_spend: 50_000, benefits: 0 }],
  programme: { token_spend: 250_000, ai_spend: 352_000, benefits: 500_000, rotu: { value: 1.0 } },
};

describe("Portfolio quadrants", () => {
  it("draws every project where the server placed it, split where the server split", () => {
    const pf = cmPortfolio as AiRoiPortfolioV2;
    const html = renderToStaticMarkup(<PortfolioQuadrants projects={pf.projects} split={pf.spend_split.value}
                                                          copy={getOverlay("capmarkets").aiRoi} />);
    const placed = pf.projects.filter((p) => p.position.quadrant != null);
    expect(placed.length).toBeGreaterThan(1);
    for (const p of placed) {
      expect(html).toMatch(new RegExp(`data-in="${p.position.quadrant}"[^>]*aria-label="${p.project_name.replace(/[&]/g, "&amp;")} `));
    }
    for (const p of pf.projects.filter((x) => x.position.placement === "build")) {
      expect(html).toMatch(new RegExp(`data-list="build"(?:(?!data-list=).)*data-look="${p.project_code}"`, "s"));
    }
    expect(renderToStaticMarkup(<PortfolioQuadrants projects={pf.projects} split={null}
                                                    copy={getOverlay("capmarkets").aiRoi} />)).toBe("");
  });

  it("draws one chart split by target and median spend, and lists the projects in the order to look at them", () => {
    const projects = [
      project("A", { rotu: { value: 3 }, rotu_target: { value: 2 }, ai_spend: 200_000 }),       // scale
      project("B", { rotu: { value: 3 }, rotu_target: { value: 2 }, ai_spend: 5_000 }),         // grow
      project("C", { rotu: { value: 0.5 }, rotu_target: { value: 2 }, ai_spend: 150_000 }),     // review
      project("D", { rotu: { value: 0.5 }, rotu_target: { value: 2 }, ai_spend: 8_000, phase: "ramp_up",
              flags: [{ kind: "ramp_up", label: "Ramping up, 5 of 9 months", severity: "info" }] }),  // watch
      project("E", { phase: "build", rotu: { value: null, na: "no_data" }, ai_spend: 40_000 }),  // not plotted
    ];
    const html = renderToStaticMarkup(<Quadrants projects={projects} copy={getOverlay("software").aiRoi} />);
    for (const q of ["scale", "grow", "review", "watch"]) expect(html).toContain(`data-quadrant="${q}"`);
    for (const [code, q] of [["A", "scale"], ["B", "grow"], ["C", "review"], ["D", "watch"]]) {
      expect(html).toMatch(new RegExp(`data-in="${q}"[^>]*>(?:(?!</g>).)*Project ${code}<`, "s"));
    }
    for (const [code, q] of [["A", "scale"], ["B", "grow"], ["C", "review"]]) {
      expect(html).toMatch(new RegExp(`data-list="${q}"(?:(?!data-list=).)*data-look="${code}"`, "s"));
    }
    // a project ramping up is plotted (hollow, grey: no judgement yet) but not counted in a quadrant
    expect(html).not.toMatch(/data-list="watch"(?:(?!data-list=).)*data-look="D"/s);
    expect(html).toMatch(/data-list="ramping"(?:(?!data-list=).)*data-look="D"/s);
    expect(html).toMatch(/data-phase="ramp_up"[^>]*>[\s\S]*?<circle[^>]*fill="var\(--c-ai-roi-surface\)"[^>]*stroke="#94A3B8"/);
    const order = ["review", "watch", "grow", "scale"].map((q) => html.indexOf(`data-list="${q}"`));
    expect(order).toEqual([...order].sort((a, b) => a - b));               // review first
    expect(html).toContain("Ramping up, 5 of 9 months");
    expect(html).toContain(">100% target<");
    expect(html).toContain("50% of target");
    expect(html).not.toContain('aria-label="Project E');                 // in build: listed, not plotted
    expect(html).toMatch(/data-list="build"(?:(?!data-list=).)*Project E/s);
  });
});

describe("Portfolio quadrants, looking ahead", () => {
  const fwd = (rotu: number, spend: number) => ({ token_spend: spend / 2, ai_spend: spend, benefits: spend,
    benefits_tone: "neutral" as const, rotu: { value: rotu }, rotu_target: { value: 2 } });
  it("place each project by its forecast, not by the window behind it, and say what that suggests", () => {
    const projects = [
      // under target so far, forecast above it (ramping up): it is a project to support, not to review
      project("A", { rotu: { value: 0.2 }, rotu_target: { value: 2 }, ai_spend: 200_000, forward: fwd(3, 300_000) }),
      project("B", { rotu: { value: 3 }, rotu_target: { value: 2 }, ai_spend: 5_000, forward: fwd(0.5, 4_000),
                     evidence_floor_share: { value: 0.25 } }),
      project("C", { forward: fwd(0.5, 250_000) }),
      project("D", { forward: fwd(3, 5_000) }),
    ];
    const html = renderToStaticMarkup(<Quadrants projects={projects} copy={getOverlay("software").aiRoi} />);
    expect(html).toMatch(/data-in="scale"[^>]*>(?:(?!<\/g>).)*Project A</s);
    expect(html).toMatch(/data-in="watch"[^>]*>(?:(?!<\/g>).)*Project B</s);
    expect(html).toMatch(/data-in="review"[^>]*>(?:(?!<\/g>).)*Project C</s);
    for (const name of ["SUPPORT", "KEEP GOING", "REVIEW", "RETHINK OR WIND DOWN"]) expect(html).toContain(`>${name}<`);
    expect(html).toContain("Median project $128K");                     // the breakpoint, named on the axis
    expect(html).toContain("Under target, spend above the median");
    for (const tick of [">$0<", ">0%<", ">100% target<"]) expect(html).toContain(tick);   // round, from 0
    expect(html).toContain("Forecast return, % of target");
    expect(html).toContain("Forecast AI spend");
    expect(html).not.toContain(" stop");
  });

  it("show the forecast and the window in the pop-up", () => {
    const pf = { ...PF, forward_months: ["2026-07", "2026-08", "2026-09"] };
    const html = renderToStaticMarkup(<ProjectTip p={serve([project("A", { forward: fwd(3, 300_000) })]).projects[0]} pf={pf}
                                                  copy={getOverlay("software").aiRoi} />);
    expect(html).toContain("Next 3 months, forecast");
    expect(html).toContain("+300%");
    expect(html).toContain("$300K");
    expect(html).toContain("Jan 2026, actual");
  });
});

describe("Portfolio quadrants, edge cases", () => {
  it("lists a live project without a forecast return rather than dropping it, in the overlay's noun", () => {
    const projects = [project("A"), project("B", { rotu: { value: 3 } }),
      project("N", { rotu: { value: null, na: "no_data" }, forward: undefined })];
    const html = renderToStaticMarkup(<Quadrants projects={projects} copy={getOverlay("capmarkets").aiRoi} />);
    expect(html).toMatch(/data-list="unplaced"(?:(?!data-list=).)*Project N/s);
    expect(html).toContain("1 desk");                                         // the noun is the overlay's
    expect(html).not.toMatch(/\d+ projects? ·/);
  });
});

describe("Portfolio quadrants with a hundred projects", () => {
  // spend 1K..100K; every seventh one far under target, the rest around it
  const many = Array.from({ length: 100 }, (_, i) => project(`Q${String(i).padStart(3, "0")}`, {
    forward: { token_spend: 0, ai_spend: 1_000 * (i + 1), benefits: 0, benefits_tone: "neutral",
               rotu: { value: i % 7 === 0 ? 0.2 : 1 + (i % 5) / 4 }, rotu_target: { value: 2 } },
  }));
  const html = renderToStaticMarkup(<Quadrants projects={many} copy={getOverlay("software").aiRoi} />);

  it("names at most ten on the chart, every one to review first, and keeps the rest as dots with pop-ups", () => {
    const named = [...html.matchAll(/data-label="(Q\d+)"/g)].map((m) => m[1]);
    expect(html.match(/<g data-phase=/g)).toHaveLength(100);
    expect(named).toHaveLength(MAX_LABELS);
    const review = [...html.matchAll(/data-in="review"[^>]*aria-label="Project (Q\d+)/g)].map((m) => m[1]);
    expect(review.length).toBeGreaterThan(0);
    const largest = [...review].sort().reverse().slice(0, MAX_LABELS);                // spend grows with the code
    for (const code of largest) expect(named).toContain(code);                        // review first, largest first
    expect(html).toMatch(/r="3.5"/);                                                  // smaller dots when crowded
  });

  it("sums up each quadrant and lists its largest five, the rest behind Show all", () => {
    const review = html.slice(html.indexOf('data-list="review"'), html.indexOf('data-list="watch"'));
    const n = [...review.matchAll(/data-look=/g)].length;
    expect(n).toBe(LIST_ROWS);
    expect(review).toMatch(/data-summary="review">\d+ projects · \$[\d.]+[KM] forecast AI spend/);
    expect(review).toMatch(/Show all \d+/);
    expect(labelled([{ p: many[0], spend: 1, q: "watch" }, { p: many[1], spend: 2, q: "review" }]))
      .toEqual([many[1].project_code, many[0].project_code]);
  });
});

describe("Portfolio", () => {
  it("plots each live project and lists the ones in build, with no programme line (the other cards have it)", () => {
    const html = renderToStaticMarkup(<Portfolio pf={PF} copy={getOverlay("software").aiRoi} />);
    expect(html).toContain('data-testid="ai-roi-portfolio-quadrants"');
    expect(html.match(/<g (?:data-flags="[a-z_ ]+" )?data-phase=/g)).toHaveLength(4);   // not the one in build, nor too early
    expect(html).toMatch(/data-list="build"(?:(?!data-list=).)*Project P8(?:(?!data-list=).)*In build: spend to date 98% of plan/s);
    expect(html).toContain("Phases as at Jun 2026 · in close");
    expect(html).toContain("Point at a project for its figures");
    expect(html).not.toContain("<table");                              // the figures are in each dot's pop-up
    expect(html).toMatch(/data-phase="ramp_up"[^>]*>[\s\S]*?<circle[^>]*fill="var\(--c-ai-roi-surface\)"/);   // ramp-up hollow
    expect(html).not.toContain("Programme:");
    expect(renderToStaticMarkup(<Portfolio pf={PF} copy={getOverlay("capmarkets").aiRoi} />)).toContain("Desk portfolio");
  });

  it("with one project selected, says the chart compares projects and shows that project's figures", () => {
    const one = { ...PF, selection: { ...PF.selection, project: PF.projects[0].project_code }, projects: [PF.projects[0]] };
    const html = renderToStaticMarkup(<Portfolio pf={one} copy={getOverlay("software").aiRoi} onShowAll={() => {}} />);
    expect(html).toContain("select All projects to see it");
    expect(html).toContain('data-testid="ai-roi-portfolio-show-all"');
    expect(html).toContain(`data-tip="${PF.projects[0].project_code}"`);          // its figures, in place of the chart
    expect(html).not.toContain('data-testid="ai-roi-portfolio-quadrants"');
    const desks = renderToStaticMarkup(<Portfolio pf={{ ...one, projects: [] }} copy={getOverlay("capmarkets").aiRoi} />);
    expect(desks).toContain("select All desks to see it");
  });

  it("shows where to look beside the chart until a dot is pointed at (no pop-up over the chart)", () => {
    const html = renderToStaticMarkup(<Portfolio pf={PF} copy={getOverlay("software").aiRoi} />);
    expect(html).toContain('data-testid="ai-roi-where-to-look"');
    expect(html).not.toContain('role="tooltip"');
    expect(html).toContain("click it to keep them there");
  });

  it("keeps the caveats beside the position: chips on the rows, a ring on the dot, the too-early ones apart", () => {
    const html = renderToStaticMarkup(<Portfolio pf={PF} copy={getOverlay("software").aiRoi} />);
    const row = (code: string) => html.slice(html.indexOf(`data-look="${code}"`)).split("</ul></li>")[0];
    expect(row("P2")).toMatch(/data-flag="behind_plan" data-severity="bad"[^>]*>Behind plan: 40% YTD/);
    expect(row("P3")).toContain("Mostly modelled: 0% metered or attested");
    expect(row("P7")).toContain("Ramping up, 5 of 9 months");
    expect(html.match(/data-ring="modelled"/g)).toHaveLength(1);                     // P3 only
    expect(html).not.toMatch(/data-in="[a-z]+"[^>]*aria-label="Project P9/);          // P9 is not placed
    expect(html).toMatch(/data-list="early"(?:(?!data-list=).)*Project P9(?:(?!data-list=).)*Too early to judge: live 1 month/s);
    expect(html).not.toContain("At risk");                                              // no second verdict beside the quadrant
  });

  it("shows the return falling (or not) from the actuals through the last three months to the forecast", () => {
    const [p] = serve([project("T", { rotu: { value: 2.5 }, rotu_target: { value: 1.5 },
      recent: { rotu: { value: 1.3 }, rotu_target: { value: 1.5 } },
      forward: { token_spend: 1, ai_spend: 10_000, benefits: 20_000, benefits_tone: "neutral", rotu: { value: 0.8 },
                 rotu_target: { value: 1.5 } } })]).projects;
    const html = renderToStaticMarkup(<ProjectTip p={p} copy={getOverlay("software").aiRoi} pf={PF} />);
    const at = (label: string) => html.indexOf(`data-bar="${label}"`);
    expect(at("Actual")).toBeGreaterThan(0);
    expect(at("Actual")).toBeLessThan(at("Last 3 mo"));
    expect(at("Last 3 mo")).toBeLessThan(at("Forecast"));
    expect(html).toContain("the chart follows the forecast");
  });

  it("puts a project's figures, phase and caveats in the pop-up on its dot", () => {
    const tip = (code: string) => renderToStaticMarkup(
      <ProjectTip p={PF.projects.find((x) => x.project_code === code) as AiRoiPortfolioProject}
                  copy={getOverlay("software").aiRoi} pf={PF} />);
    const p1 = tip("P1");
    for (const s of ["Project P1", "P1 · CFO", "Run · live 17 months", "+150%",
                     "$150K", "99%", "Breakeven reached in Sep 2025"]) expect(p1).toContain(s);
    // the measured share is in the benefits bar: 80% dark (metered or attested), the rest light (modelled)
    expect(p1).toMatch(/data-part="measured" style="width:80%/);
    expect(p1).toContain('data-part="modelled"');
    expect(p1).toMatch(/ai-roi-tip-measured[^>]*><span class="num">80%<\/span> metered or attested/);
    expect(p1).not.toContain(">Measured<");                            // no separate bar for it
    expect(tip("P2")).toContain("Behind plan: 40% YTD");
    expect(tip("P3")).toContain("Breakeven n/a: no project cost");
    expect(tip("P7")).toContain("Ramp-up · 5 of 9 months");
    expect(tip("P7")).toContain("Ramping up, 5 of 9 months");
    const build = tip("P8");
    expect(build).toContain("go-live Dec 2026");
    expect(build).toContain("After go-live");
    expect(build).not.toContain("n/a");                                // nothing is expected before go-live
  });
});

const C: AiRoiContributionV2 = {
  ...BASE, by: "entity",
  rows: [
    { business_unit_id: "UNALLOCATED", business_unit_name: "Corporate unallocated", bucket: true,
      token_spend: 10_000, ai_opex: 10_000, ai_capex: 0, benefits: 0, net_token_return: -10_000,
      net_ai_return: { value: null, na: "no_project_cost" }, project_cost_coverage: { value: 0 }, rotu: { value: -1, tone: "neutral" } },
    { business_unit_id: "BU-100", business_unit_name: "North America", bucket: false,
      token_spend: 100_000, ai_opex: 140_000, ai_capex: 5_000, benefits: 400_000, net_token_return: 300_000,
      net_ai_return: { value: 260_000 }, project_cost_coverage: { value: 0.9 }, rotu: { value: 3, tone: "good" } },
  ],
  total: { token_spend: 110_000, ai_opex: 150_000, ai_capex: 5_000, benefits: 400_000, net_token_return: 290_000,
    net_ai_return: { value: 250_000 }, project_cost_coverage: { value: 0.85 }, rotu: { value: 2.64, tone: "good" },
    net_ai_return_not_covered: -10_000 },
};

describe("Contribution", () => {
  it("reads the toggle from the hash", () => {
    expect(contributionBy("by=matrix&window=qtd")).toBe("matrix");
    expect(contributionBy("by=nonsense")).toBe("entity");
  });

  it("puts bucket rows last, adds the reconciling row, and shows the API total", () => {
    const html = renderToStaticMarkup(<Contribution c={C} copy={getOverlay("software").aiRoi} onBy={() => undefined} />);
    expect(html.indexOf("North America")).toBeLessThan(html.indexOf("Corporate unallocated"));
    const notCovered = html.slice(html.indexOf('data-testid="ai-roi-not-covered"'));
    expect(notCovered).toContain("−$10.0K");
    // rows' net AI return ($260K) + not covered (−$10K) = the total ($250K), the headline's figure
    const total = html.slice(html.indexOf('data-testid="ai-roi-contribution-total"'));
    expect(total).toContain("$250K");
    expect(total).toContain("$155K");                                  // all-in AI spend: OpEx + CapEx
    expect(html).toContain("By project");
  });

  it("shows four columns by default, the cost detail on request, and no ratios on buckets", () => {
    const html = renderToStaticMarkup(<Contribution c={C} copy={getOverlay("software").aiRoi} onBy={() => undefined} />);
    for (const h of ["AI spend", "Benefits", "Net AI return", "Return on token spend"]) expect(html).toContain(h);
    expect(html).not.toContain("Net token return<");
    expect(html).toContain("Show cost detail");
    const bucket = html.slice(html.indexOf('data-bucket="true"'), html.indexOf("</tr>", html.indexOf('data-bucket="true"')));
    expect(bucket).not.toMatch(/−100%|Low cost coverage|No project cost/);
    expect(bucket).toContain("—");
  });

  it("shows both sides in the matrix, with the overlay's grouping label", () => {
    const m: AiRoiContributionV2 = { ...C, by: "matrix", rows: [{ ...C.rows[1], project_code: "NO_PROJECT",
      project_name: "No project code", bucket: true }] };
    const html = renderToStaticMarkup(<Contribution c={m} copy={getOverlay("capmarkets").aiRoi} onBy={() => undefined} />);
    expect(html).toContain(">Desk<");
    expect(html).toContain("No desk code");
    expect(html).toContain("By desk");
  });
});
