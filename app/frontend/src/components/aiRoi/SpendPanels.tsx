import type { ReactNode } from "react";
import type { AiRoiCoverage, AiRoiSpendV2, AiRoiValue } from "../../api";
import { useTerms, type Definition } from "../../lib/aiRoiTerms";
import {
  TONE_BG, TONE_TEXT, fmtShare, fmtUsd, fmtUsdTable, monthsLabel, type Tone,
} from "../../lib/aiRoiFormat";
import type { AiRoiCopy } from "../../lib/industries";
import { Figure } from "./Figure";
import { InfoTip } from "./InfoTip";

function Tile({ def, value, children, testId }: { def: Definition; value: ReactNode; children?: ReactNode; testId: string }) {
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0" data-testid={testId}>
      <h3 className="flex items-center text-[11px] uppercase tracking-wide text-fg-subtle">{def.title}<InfoTip def={def} /></h3>
      <div className="mt-2 text-3xl font-semibold tracking-tight text-fg num">{value}</div>
      <dl className="mt-3 space-y-1 text-xs">{children}</dl>
    </section>
  );
}

function Row({ label, def, children, muted = false }: { label: string; def?: Definition; children: ReactNode; muted?: boolean }) {
  return (
    <div className={`flex items-baseline justify-between gap-3 ${muted ? "text-fg-subtle" : "text-fg-muted"}`}>
      <dt className="flex items-center">{label}{def && <InfoTip def={def} />}</dt>
      <dd className="num text-right">{children}</dd>
    </div>
  );
}

/** The variance in words ("$31K (9%) over budget"), unsigned so the direction is said once; within 1%, on plan. */
export function vsPlan(actual: number | null, plan: number | null, noun = "budget"): string {
  if (actual == null || plan == null || plan === 0) return `no ${noun}`;
  const d = actual - plan;
  if (Math.abs(d) < 0.01 * Math.abs(plan)) return `on ${noun}`;
  const pct = Math.round(Math.abs(d / plan) * 100);
  return `${fmtUsd(Math.abs(d))} (${pct}%) ${d > 0 ? "over" : "under"} ${noun}`;
}

/** A variance in words, coloured by how far over it is (the server's tone). */
function Variance({ actual, plan, tone, noun = "budget" }: {
  actual: number | null; plan: number | null; tone: Tone; noun?: string;
}) {
  return <span className={TONE_TEXT[tone]} data-tone={tone}>{vsPlan(actual, plan, noun)}</span>;
}

function Bar({ v }: { v: AiRoiCoverage }) {
  const pct = v.value == null ? 0 : Math.max(0, Math.min(1, v.value)) * 100;
  const tone = v.tone;
  return (
    <div className="h-1.5 w-full rounded-full bg-black/[0.06]" aria-hidden="true">
      <div className={`h-1.5 rounded-full ${TONE_BG[tone]}`} style={{ width: `${pct}%` }} />
    </div>
  );
}

/** Which spend panels apply: coverage and buckets describe the whole programme, not one project. */
export function spendScope(project: string) {
  const all = project === "all", none = project === "none";
  return { coverage: all, noProject: all || none, unallocated: all || none, byProject: all };
}

/** Token spend and other project spend against budget and plan, full-year forecast, coverage, buckets. */
export function SpendPanels({ s, copy }: { s: AiRoiSpendV2; copy: AiRoiCopy }) {
  const scope = spendScope(s.selection.project);
  const D = useTerms(copy);
  const t = s.token_spend;
  const fy = s.full_year;
  const ps = s.project_spend;
  const allIn = (s.ai_opex ?? 0) + (s.ai_capex ?? 0);
  const { actual: fyAllIn, plan: fyPlan } = fy.all_in;
  const noProjectTotal = s.no_project_by_bu.reduce((sum, r) => sum + (r.token_spend ?? 0), 0);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4" data-testid="ai-roi-spend-tiles">
        <Tile testId="ai-roi-spend-total" def={D.ai_spend} value={fmtUsd(allIn)}>
          <Row label="Token spend" def={D.token_spend}>{fmtUsd(t.value)}</Row>
          <Row label={D.other_opex.title} def={D.other_opex}>{fmtUsd(ps.opex.value)}</Row>
          <Row label="AI CapEx" def={D.ai_capex}>{fmtUsd(ps.capex.value)}</Row>
          <Row label="Token spend, % of revenue" def={D.pct_of_revenue}><Figure v={s.pct_of_revenue} fmt={fmtShare} /></Row>
        </Tile>
        <Tile testId="ai-roi-token-budget" def={D.token_budget} value={fmtUsd(t.value)}>
          <Row label="Budget">{fmtUsd(t.budget)}</Row>
          <Row label="Variance" def={D.token_budget}><Variance actual={t.value} plan={t.budget} tone={t.tone} /></Row>
        </Tile>
        <Tile testId="ai-roi-project-spend" def={D.project_spend} value={fmtUsd((ps.opex.value ?? 0) + (ps.capex.value ?? 0))}>
          <Row label="OpEx vs plan">{fmtUsd(ps.opex.value)} · <Variance actual={ps.opex.value} plan={ps.opex.plan} tone={ps.opex.tone} noun="plan" /></Row>
          <Row label="CapEx vs plan">{fmtUsd(ps.capex.value)} · <Variance actual={ps.capex.value} plan={ps.capex.plan} tone={ps.capex.tone} noun="plan" /></Row>
        </Tile>
        <Tile testId="ai-roi-fy" def={D.fy_forecast} value={fmtUsd(fyAllIn)}>
          <Row label="All-in vs plan"><Variance actual={fyAllIn} plan={fyPlan} tone={fy.tones.all_in} noun="plan" /></Row>
          <Row label="Token spend vs budget">{fmtUsd(fy.token_spend)} · <Variance actual={fy.token_spend} plan={fy.token_budget} tone={fy.tones.token_spend} /></Row>
          <Row label="Other OpEx vs plan"><Variance actual={fy.project_spend.opex} plan={fy.project_spend.opex_plan} tone={fy.tones.opex} noun="plan" /></Row>
          <Row label="CapEx vs plan"><Variance actual={fy.project_spend.capex} plan={fy.project_spend.capex_plan} tone={fy.tones.capex} noun="plan" /></Row>
          {fy.forecast_months.length > 0 && <Row label="Forecast months" muted>{monthsLabel(fy.forecast_months)}</Row>}
        </Tile>
      </div>

      {(scope.coverage || scope.noProject || (scope.unallocated && s.unallocated)) && (
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        {scope.coverage && (
        <section className="tile ring-1 ring-line p-5 min-w-0" data-testid="ai-roi-coverage">
          <h3 className="text-base font-semibold text-fg">Data coverage</h3>
          <p className="mt-1 text-xs text-fg-muted">How much of the spend the returns can see.</p>
          <dl className="mt-3 space-y-3 text-sm">
            {([[D.code_coverage_tokens, s.coverage.project_code.token_spend],
               [D.code_coverage_other, s.coverage.project_code.other_project_spend],
               [D.cost_coverage, s.coverage.project_cost]] as [Definition, AiRoiCoverage][]).map(([def, v]) => (
              <div key={def.title}>
                <div className="flex items-baseline justify-between gap-3 text-fg-muted">
                  <dt className="flex items-center">{def.title}<InfoTip def={def} /></dt>
                  <dd className={`num ${TONE_TEXT[v.tone] || "text-fg"}`}><Figure v={v} fmt={fmtShare} /></dd>
                </div>
                <div className="mt-1"><Bar v={v} /></div>
              </div>
            ))}
          </dl>
        </section>
        )}

        {scope.noProject && (
        <section className="tile ring-1 ring-line p-5 min-w-0" data-testid="ai-roi-no-project">
          <h3 className="flex items-center text-base font-semibold text-fg">{D.no_project.title}<InfoTip def={D.no_project} /></h3>
          {s.no_project_by_bu.length ? (
            <table className="mt-3 w-full text-sm">
              <tbody>
                <tr className="text-[11px] uppercase tracking-wide text-fg-subtle">
                  <th className="py-1 text-left font-normal">Entity</th>
                  <th className="py-1 text-right font-normal">Token spend</th>
                  <th className="py-1 text-right font-normal">Of its spend</th>
                </tr>
                {s.no_project_by_bu.map((r) => {
                  const tone = r.tone;
                  return (
                    <tr key={r.business_unit_id} className="border-b border-line/60">
                      <td className="py-1.5 text-fg">{r.business_unit_name}</td>
                      <td className="py-1.5 text-right num">{fmtUsdTable(r.token_spend)}</td>
                      <td className={`py-1.5 text-right num ${TONE_TEXT[tone]}`}><Figure v={r.share_of_bu} fmt={fmtShare} /></td>
                    </tr>
                  );
                })}
                <tr className="font-medium"><td className="py-1.5">Total</td><td className="py-1.5 text-right num">{fmtUsdTable(noProjectTotal)}</td><td /></tr>
              </tbody>
            </table>
          ) : <p className="mt-3 text-sm text-fg-muted">Every dollar of token spend carries a {copy.groupingLabel.toLowerCase()} code.</p>}
        </section>
        )}

        {scope.unallocated && s.unallocated && (
          <section className="tile ring-1 ring-line p-5 min-w-0" data-testid="ai-roi-unallocated">
            <h3 className="flex items-center text-base font-semibold text-fg">{D.unallocated.title}<InfoTip def={D.unallocated} /></h3>
            <div className="mt-2 text-2xl font-semibold text-fg num">{fmtUsdTable(s.unallocated.value)}</div>
            <dl className="mt-3 space-y-1 text-xs">
              {s.unallocated.expected != null && (
                <>
                  <Row label="Expected (budgeted)" def={D.expected_unallocated}>{fmtUsdTable(s.unallocated.expected)}</Row>
                  <Row label="Above expected">
                    <span className={(s.unallocated.excess ?? 0) > 0 ? TONE_TEXT.warn : ""}>{fmtUsdTable(s.unallocated.excess)}</span>
                  </Row>
                </>
              )}
              <Row label="Share of token spend" muted>
                {t.value ? fmtShare({ value: (s.unallocated.value ?? 0) / t.value }) : "n/a"}
              </Row>
            </dl>
          </section>
        )}
      </div>
      )}
    </div>
  );
}
