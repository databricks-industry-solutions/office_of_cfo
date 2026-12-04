import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { AiRoiClaim, AiRoiClaimDetail, AiRoiClaimForm, AiRoiClaimsQueue } from "../../api";
import { getOverlay } from "../../lib/industries";
import { ClaimDetail, ClaimEntryForm, ClaimsTable, ClaimsTotals } from "./Claims";
import { claimsFileStem, claimsTable, toCsv } from "./ClaimsExport";

const COPY = getOverlay("software").aiRoi;

function claim(over: Partial<AiRoiClaim> = {}): AiRoiClaim {
  return {
    id: "software-PRJ-SW-01-BU-200-2026-08-realised-cost_reduction-attested-67000", period: "2026-08",
    project_code: "PRJ-SW-01", project_name: "Service agent", owner: "Head of Support", business_unit_id: "BU-200",
    business_unit_name: "North America", benefit_type: "cost_reduction", benefit_subtype: null,
    evidence_level: "attested", amount: 17_825, submitted_amount: 17_825, submitted_evidence_level: "attested",
    affected_account: "67000", baseline_amount: 56_062, measured_headroom: 9_400, flagged: true,
    flag_reason: "exceeds measured change", workflow: "pending", proposed: null, assignee: null,
    checks: [
      { id: "gl", label: "Measured change", state: "fail",
        detail: "Above the measured change in account 67000: $17,825 claimed, $9,400 available" },
      { id: "plan", label: "Business case", state: "pass", detail: "92% of the business case ($19,400)" },
      { id: "evidence", label: "Evidence", state: "pass", detail: "Attested: signed off by the business owner" },
      { id: "duplicate", label: "Duplicates", state: "pass", detail: "No other claim with the same owner, unit, month, type and evidence" },
    ],
    check: "fail", decided_by: null, decided_at: null, decision_note: null,
    ...over,
  };
}

function queue(claims: AiRoiClaim[]): AiRoiClaimsQueue {
  return {
    available: true, status: "open", workflow_available: true, close_period: "2026-09", claims,
    totals: { open: { count: 2, amount: 20_000 }, approved: { count: 40, amount: 800_000 },
      declined: { count: 1, amount: 3_000 }, flagged: { count: 1, amount: 17_825 } },
  };
}

function detail(c: AiRoiClaim, over: Partial<AiRoiClaimDetail> = {}): AiRoiClaimDetail {
  return { available: true, workflow_available: true, claim: c, history: [], ...over };
}

describe("Claims sign-off", () => {
  it("lists what needs finance, with checks and status, in the industry's words", () => {
    const q = queue([claim(), claim({ id: "b", flagged: false, check: "pass", workflow: "in_review",
      assignee: "Controller", proposed: { benefit_amount: 9_000, evidence_level: null, note: "cut", by: "Controller", at: null } })]);
    const html = renderToStaticMarkup(<ClaimsTable q={q} copy={COPY} selected={null} onSelect={() => {}}
                                                   status="open" onStatus={() => {}} />);
    expect(html).toContain("Service agent");
    expect(html).toContain('data-check="fail"');
    expect(html).toContain("flagged");
    expect(html).toContain('data-workflow="in_review"');
    expect(html).toContain("In review · changed");
    expect(html).toMatch(/inline-flex whitespace-nowrap rounded-full[^>]*data-workflow="in_review"/);   // one line
    expect(html).toContain("Flagged: above the measured change in its GL account");          // the key: a flag
    expect(html).toContain("a model estimate, or above the business case (not a flag)");     // and a question
    expect(html).toContain("$9,000");                                  // the change waiting for approval
    const desk = renderToStaticMarkup(<ClaimsTable q={q} copy={getOverlay("capmarkets").aiRoi} selected={null}
                                                   onSelect={() => {}} status="open" onStatus={() => {}} />);
    expect(desk).toContain(">Desk<");
  });

  it("says where a late-decided claim counts", () => {
    const late = claim({ workflow: "approved", flagged: false, decided_by: "Controller", counted_period: "2026-09" });
    const html = renderToStaticMarkup(<ClaimDetail d={detail(late)} copy={COPY} canApprove onDone={() => {}} />);
    expect(html).toMatch(/Counts in<\/dt><dd[^>]*>Sep 2026/);
    expect(html).toContain("decided after Aug 2026 closed");
    const own = claim({ workflow: "approved", flagged: false, decided_by: "Controller", counted_period: "2026-08" });
    expect(renderToStaticMarkup(<ClaimDetail d={detail(own)} copy={COPY} canApprove onDone={() => {}} />))
      .not.toContain("Counts in");
  });

  it("shows the totals, flagged in amber", () => {
    const html = renderToStaticMarkup(<ClaimsTotals q={queue([claim()])} status="open" onStatus={() => {}} />);
    for (const t of ["Waiting for review", "Not counted until approved", "Approved", "Declined", "$800K"]) {
      expect(html).toContain(t);
    }
    expect(html).toMatch(/text-signal-warn">1</);
    // waiting for review leaves the flagged claim out (it has its tile), as the headline's pending figure does
    expect(html).toMatch(/Waiting for review<\/span><span[^>]*>1<\/span><span[^>]*>\$2.2K · Not counted until approved; flagged apart/);
  });

  it("gives the Controller the actions, and everyone else a read-only view", () => {
    const html = renderToStaticMarkup(<ClaimDetail d={detail(claim())} copy={COPY} canApprove onDone={() => {}} />);
    for (const a of ["approve", "change", "decline", "review"]) expect(html).toContain(`data-action="${a}"`);
    expect(html).toContain("Above the measured change in account 67000");
    expect(html).toContain("exceeds measured change");
    expect(html).toContain("Approving or declining is final");
    const ro = renderToStaticMarkup(<ClaimDetail d={detail(claim())} copy={COPY} canApprove={false} onDone={() => {}} />);
    expect(ro).not.toContain("data-action=");
    expect(ro).toContain("Read-only: the Controller or the CFO signs off claims.");
  });

  it("pauses actions while the sign-off trail is down", () => {
    const html = renderToStaticMarkup(<ClaimDetail d={detail(claim(), { workflow_available: false })} copy={COPY}
                                                   canApprove onDone={() => {}} />);
    expect(html).toContain("actions are paused");
    expect(html).toMatch(/disabled=""[^>]*data-action="approve"|data-action="approve"[^>]*disabled=""/);
  });

  it("shows a decided claim's decision, what changed and its history, with no actions", () => {
    const c = claim({ workflow: "approved", flagged: false, amount: 9_400, evidence_level: "metered", checks: [],
      check: "na", decided_by: "Controller", decided_at: "2026-10-22T10:00:00Z", decision_note: "Cut to the GL" });
    const html = renderToStaticMarkup(<ClaimDetail copy={COPY} canApprove onDone={() => {}} d={detail(c, { history: [
      { action: "change", actor: "Controller", at: "2026-10-22T09:00:00Z", note: "Cut to the GL", benefit_amount: 9_400,
        evidence_level: "metered" },
      { action: "approve", actor: "Controller", at: "2026-10-22T10:00:00Z", note: null },
    ] })} />);
    expect(html).toContain('data-workflow="approved"');
    expect(html).toContain("$9,400");
    expect(html).toContain("(claimed $17,825)");
    expect(html).toContain("(claimed attested)");
    expect(html).toContain("Approved by Controller");
    expect(html).toContain("Changed</span> by Controller");
    expect(html).not.toContain("data-action=");
    expect(html).not.toContain('data-testid="ai-roi-claim-checks"');
  });
});

describe("Entering a claim", () => {
  const FORM: AiRoiClaimForm = {
    available: true,
    projects: [{ project_code: "P1", project_name: "Service agent", owner: "Head of Support", launch_period: "2025-01" }],
    business_units: [{ business_unit_id: "BU-200", business_unit_name: "North America" }],
    months: ["2026-07", "2026-08", "2026-09"], kinds: ["revenue_uplift", "cost_reduction",
      "productivity:headcount_reduction", "productivity:hiring_savings"],
    evidence_levels: ["metered", "attested", "modelled"],
    accounts: { cost_reduction: ["63000", "67000"], "productivity:headcount_reduction": ["60000"] },
    margin_rates: { "BU-200": 0.6 },
  };

  it("asks for project, unit, month, type, evidence and amount, in the industry's words", () => {
    const html = renderToStaticMarkup(<ClaimEntryForm form={FORM} copy={getOverlay("capmarkets").aiRoi}
                                                      onDone={() => {}} onCancel={() => {}} />);
    for (const f of ["project", "unit", "period", "kind", "evidence", "amount", "note"]) {
      expect(html).toContain(`data-field="${f}"`);
    }
    expect(html).toContain(">Desk<");
    expect(html).toContain("Uplift revenue (USD)");                       // the first kind: uplift, as revenue
    expect(html).toContain("Counted at the unit&#x27;s 60% margin");
    expect(html).not.toContain('data-field="account"');                   // uplift needs no account
    expect(html).toContain("Sep 2026");
    expect(html).toMatch(/disabled=""[^>]*data-submit="entry"|data-submit="entry"[^>]*disabled=""/);   // no amount yet
  });

  it("shows who entered a claim and when", () => {
    const c = claim({ submitted_by: "CFO", flagged: false });
    const html = renderToStaticMarkup(<ClaimDetail copy={COPY} canApprove onDone={() => {}} d={detail(c, { history: [
      { action: "submit", actor: "CFO", at: "2026-10-22T09:00:00Z", note: "Vendor contract cut", benefit_amount: 17_825,
        evidence_level: "attested" },
    ] })} />);
    expect(html).toContain("Entered by");
    expect(html).toContain("Entered</span> by CFO");
    expect(html).toContain(": $17,825 (attested)");
    const own = renderToStaticMarkup(<ClaimDetail copy={COPY} canApprove actor="CFO" onDone={() => {}} d={detail(c)} />);
    expect(own).toContain("You entered this claim: someone else approves or declines it.");
    expect(own).toMatch(/disabled=""[^>]*data-action="approve"/);
    expect(own).not.toMatch(/disabled=""[^>]*data-action="change"/);     // a correction is still fine
  });
});

describe("Claims export", () => {
  it("lists each claim with its checks and decision, in the overlay's words", () => {
    const t = claimsTable([claim(), claim({ id: "b", flagged: false, check: "pass", workflow: "approved",
      decided_by: "Controller", decided_at: "2026-09-03T10:00:00Z", decision_note: "Checked, \"GL\" agrees, fine" })], COPY);
    expect(t.headers.slice(0, 6)).toEqual(["Claim", "Month", "Counted in", "Project", "Project code", "Entity"]);
    expect(t.rows[0]).toContain("Failed");
    expect(t.rows[0]).toContain("Yes: exceeds measured change");
    expect(t.rows[1]).toEqual(expect.arrayContaining(["Approved", "Controller", "2026-09-03", "No"]));
    expect(claimsTable([claim()], getOverlay("capmarkets").aiRoi).headers[3]).toBe("Desk");
    const csv = toCsv(t);
    expect(csv.split("\r\n")[0]).toBe(t.headers.join(","));
    expect(csv).toContain('"Checked, ""GL"" agrees, fine"');                        // quoted, quotes doubled
    expect(claimsFileStem("Software & SaaS", "open", new Date("2026-11-05T09:00:00Z")))
      .toBe("ai-roi-claims_software-saas_waiting-for-review_2026-11-05");
  });
});
