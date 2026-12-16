import type { ReactNode } from "react";
import type { AiRoiPortfolioProject, AiRoiPortfolioV2, AiRoiValue } from "../../api";
import { useTerms } from "../../lib/aiRoiTerms";
import {
  PHASE_LABEL, TONE_TEXT, fmtRatio, fmtShare, fmtUsdTable, fmtTarget, monthsLabel, type Tone } from "../../lib/aiRoiFormat";
import { monthLabel } from "../../lib/demoCalendar";
import type { AiRoiCopy } from "../../lib/industries";
import { breakevenHeadline } from "./BreakevenGraph";
import { Figure } from "./Figure";
import { InfoTip } from "./InfoTip";
import { SERIES, SIGNAL } from "../../lib/aiRoiPalette";
import { FlagChips, PortfolioQuadrants, flagsOf } from "./PortfolioQuadrants";

const PHASE_ORDER = ["run", "ramp_up", "build"];
const fmtSigned = (v: number) => `${v >= 0 ? "+" : ""}${fmtUsdTable(v)}`;

/** Months since go-live, as the status reasons count them: "5 of 9 months", "go-live Dec 2026", "live 20 months". */
export function phaseDetail(p: AiRoiPortfolioProject): string {
  if (p.phase === "build" || p.months_live == null) return `go-live ${monthLabel(p.launch_period)}`;
  const live = p.months_live;
  if (live === 0) return "went live this month";
  if (p.phase === "ramp_up") return `${live} of ${p.ramp_up_months} months`;
  return `live ${live} month${live === 1 ? "" : "s"}`;
}

/** A bar against a track, with a tick where the line to beat is (target, plan, 100%): the figure in words at its end. */
function Bar({ label, value, max, mark, color, text, title, measured }: {
  label: string; value: number | null; max: number; mark?: number | null; color: string; text: ReactNode; title?: string;
  /** the share of the bar that is evidenced (metered or attested): drawn in ``color``, the rest as modelled */
  measured?: number | null;
}) {
  const at = (v: number) => `${Math.min(Math.max(v / max, 0), 1) * 100}%`;
  return (
    <div className="grid grid-cols-[4.75rem_minmax(0,1fr)_auto] items-center gap-2 text-xs" data-bar={label} title={title}>
      <span className="truncate text-fg-muted">{label}</span>
      <span className="relative h-2 rounded-full bg-black/[0.06]" aria-hidden="true">
        {value != null && (
          <span className="absolute inset-y-0 left-0 flex overflow-hidden rounded-full" style={{ width: at(value) }}>
            {measured != null ? (
              <>
                <span data-part="measured" style={{ width: `${Math.min(Math.max(measured, 0), 1) * 100}%`, background: color }} />
                <span data-part="modelled" className="flex-1" style={{ background: SERIES.modelled }} />
              </>
            ) : <span className="flex-1" style={{ background: color }} />}
          </span>
        )}
        {mark != null && <span className="absolute -inset-y-[3px] w-px" style={{ left: at(mark), background: SERIES.plan }} />}
      </span>
      <span className="num min-w-[3.25rem] text-right">{text}</span>
    </div>
  );
}

const toneColor = (t: Tone) => (t === "neutral" ? SIGNAL.none : SIGNAL[t]);

const Caption = ({ children }: { children: ReactNode }) => (
  <div className="text-[11px] uppercase tracking-wide text-fg-subtle">{children}</div>
);

/** One project's pop-up on its dot: the return against its target and the spend against the benefits as bars (the
 *  forecast beside the actual), the evidence as two more, and the few figures that need words. */
export function ProjectTip({ p, copy, pf }: { p: AiRoiPortfolioProject; copy: AiRoiCopy; pf: AiRoiPortfolioV2 }) {
  const D = useTerms(copy);
  const build = p.phase === "build";
  const f = !build ? p.forward : undefined;
  const ahead = forwardLabel(pf);
  const line = (label: string, value: ReactNode, cls = "") => (
    <div className="flex items-baseline justify-between gap-3 text-xs">
      <dt className="text-fg-muted">{label}</dt>
      <dd className={`num text-right ${cls}`}>{value}</dd>
    </div>
  );
  const attF = f ? p.attainment.forward.value : null;
  const attA = !build ? p.attainment.actual.value : null;
  const attR = !build ? p.attainment.recent.value : null;
  const reach = Math.min(Math.max(attF ?? 0, attA ?? 0, attR ?? 0, 1.5) * 1.1, 4);   // one scale for the bars
  const money = f ? Math.max(f.ai_spend ?? 0, f.benefits ?? 0, f.target_benefits ?? 0) : 0;
  const plan = p.project_spend_to_date;
  return (
    <div data-tip={p.project_code}>
      <div className="text-sm font-medium text-fg">{p.project_name}</div>
      <div className="text-[11px] text-fg-subtle">{p.project_code}{p.owner ? ` · ${p.owner}` : ""}</div>
      <div className="mt-2 text-xs text-fg-muted" data-phase={p.phase}>{PHASE_LABEL[p.phase]} · {phaseDetail(p)}</div>
      {/* in build, the spend against plan; later, the caveats on the dot (its position is the verdict) */}
      {build ? <p className="mt-1 text-[11px] leading-snug text-fg-subtle">{p.reason}</p>
        : <FlagChips flags={flagsOf(p).filter((f) => f.kind !== "diverges")} className="mt-1" />}   {/* the bars show it */}
      {build && plan.plan != null && plan.plan > 0 && (
        <div className="mt-2 space-y-1.5 border-t border-line pt-2">
          <Caption>Project spend to date</Caption>
          <Bar label="Spent" value={plan.actual} max={Math.max(plan.actual ?? 0, plan.plan) * 1.1} mark={plan.plan}
               color={SERIES.token} text={fmtUsdTable(plan.actual)} title={`Plan to date ${fmtUsdTable(plan.plan)}`} />
        </div>
      )}
      {!build && (attF != null || attA != null) && (
        <div className="mt-2 space-y-1.5 border-t border-line pt-2" data-testid="ai-roi-tip-return">
          <Caption>{D.rotu.title}, % of target</Caption>
          {attA != null && <Bar label="Actual" value={attA} max={reach} mark={1} color={toneColor(p.attainment.actual.tone)}
                                text={fmtShare({ value: attA })} title={`Return on token spend ${fmtRatio(p.rotu)}`} />}
          {attR != null && <Bar label="Last 3 mo" value={attR} max={reach} mark={1} color={toneColor(p.attainment.recent.tone)}
                                text={fmtShare({ value: attR })}
                                title={`Return on token spend ${fmtRatio(p.recent!.rotu)}, the last three closed months`} />}
          {attF != null && <Bar label="Forecast" value={attF} max={reach} mark={1} color={toneColor(p.attainment.forward.tone)}
                                text={fmtShare({ value: attF })} title={`Return on token spend ${fmtRatio(f!.rotu)}`} />}
          <p className="text-[11px] text-fg-subtle">
            {(f?.rotu_target ?? p.rotu_target)?.value != null
              && <>Target <span className="num">{fmtTarget((f?.rotu_target ?? p.rotu_target) as AiRoiValue)}</span> · </>}
            {attF != null ? "the chart follows the forecast" : "no forecast yet"}
          </p>
        </div>
      )}
      {f && money > 0 && (
        <div className="mt-2 space-y-1.5 border-t border-line pt-2" data-testid="ai-roi-tip-forward">
          <Caption>{ahead}, forecast</Caption>
          <Bar label="AI spend" value={f.ai_spend} max={money * 1.1} color={SERIES.token} text={fmtUsdTable(f.ai_spend)} />
          <Bar label="Benefits" value={f.benefits} max={money * 1.1} mark={f.target_benefits ?? null} color={SERIES.benefits}
               text={fmtUsdTable(f.benefits)} title="The tick is what the return target asks of this spend" />
          {f.target_benefits != null && f.benefits != null && (
            <p className="text-[11px] text-fg-subtle">
              <span className={`num ${TONE_TEXT[f.benefits_tone]}`}>
                {fmtSigned(f.benefits - f.target_benefits)}</span> against the target (the tick)
            </p>
          )}
        </div>
      )}
      <div className="mt-2 space-y-1.5 border-t border-line pt-2">
        <Caption>{monthsLabel(pf.months.actual)}, actual</Caption>
        {(() => {
          const top = Math.max(p.ai_spend ?? 0, p.benefits ?? 0) * 1.1;
          const share = build ? null : p.evidence_floor_share.value;
          return top > 0 && (
            <>
              <Bar label="AI spend" value={p.ai_spend} max={top} color={SERIES.token} text={fmtUsdTable(p.ai_spend)} />
              <Bar label="Benefits" value={p.benefits} max={top} color={SERIES.benefits} measured={share}
                   text={fmtUsdTable(p.benefits)}
                   title={share != null ? `${fmtShare({ value: share })} of the benefits metered or attested` : undefined} />
              {share != null && (
                <p className="text-[11px] text-fg-subtle" data-testid="ai-roi-tip-measured">
                  <span className="num">{fmtShare({ value: share })}</span> metered or attested (dark), the rest modelled
                </p>
              )}
            </>
          );
        })()}
        {!build && p.ytd_vs_plan.value != null && (
          <Bar label="Of plan" value={p.ytd_vs_plan.value} max={1.25} mark={1}
               color={toneColor(p.ytd_vs_plan.tone)}
               text={fmtShare(p.ytd_vs_plan)}
               title={p.ytd_to ? `Benefits against plan, year to date to ${monthLabel(p.ytd_to)}` : "Benefits against plan, year to date"} />
        )}
        <dl className="space-y-1">
          {!build && line("Net AI return", <Figure v={p.net_ai_return} fmt={(v) => fmtUsdTable(v.value)} />)}
          {line("Breakeven", build ? "After go-live"
            : breakevenHeadline({ ...pf, ...p.breakeven, project_cost_coverage: null, series: [] }).text, "text-fg-muted")}
        </dl>
      </div>
    </div>
  );
}

/** "Next 11 months": the forward view's months (the forecast runs as far as the plans do). */
export function forwardLabel(pf: AiRoiPortfolioV2): string {
  const n = pf.forward_months?.length ?? 0;
  return n ? `Next ${n} month${n === 1 ? "" : "s"}` : "Ahead";
}

/** Every project with activity in the entity scope in four quadrants, looking ahead, with where to look first;
 *  each project's figures, phase and caveats as at the close beside the chart when its dot is pointed at. The
 *  quadrants compare projects: with one project selected (or only one in the entity), its figures alone, and the
 *  way back to all of them. */
export function Portfolio({ pf, copy, onShowAll }: { pf: AiRoiPortfolioV2; copy: AiRoiCopy; onShowAll?: () => void }) {
  const D = useTerms(copy);
  const projects = [...pf.projects].sort((a, b) =>
    PHASE_ORDER.indexOf(a.phase) - PHASE_ORDER.indexOf(b.phase)
    || (b.ai_spend ?? 0) - (a.ai_spend ?? 0));
  const asAt = projects[0]?.status_as_at;
  const g = copy.groupingLabel.toLowerCase();
  const one = pf.selection.project !== "all" || projects.length < 2;
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0" data-testid="ai-roi-portfolio">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="flex items-center text-base font-semibold text-fg">{D.portfolio.title}<InfoTip def={D.portfolio} /></h3>
        {/* a chip, dashed like the charts' "In close" marker: the phases are read in the month still in close */}
        {asAt && (
          <span className="inline-flex items-center rounded-full border border-dashed border-fg/30 px-2 py-0.5 text-[11px]
                           font-medium text-fg" data-testid="ai-roi-portfolio-as-at">
            Phases as at {monthLabel(asAt)} · in close
          </span>
        )}
      </div>
      {one ? (
        <>
          <p className="mt-1 text-xs text-fg-muted" data-testid="ai-roi-portfolio-one">
            The portfolio compares {copy.groupingNoun} with each other, so its chart needs two or more:{" "}
            {pf.selection.project !== "all" ? <>select All {copy.groupingNoun} to see it.</>
              : <>this entity has {projects.length ? "only one" : "none"} with activity.</>}
            {pf.selection.project !== "all" && onShowAll && (
              <>{" "}<button type="button" onClick={onShowAll} data-testid="ai-roi-portfolio-show-all"
                             className="text-fg underline-offset-2 hover:underline">Show all {copy.groupingNoun}</button></>
            )}
          </p>
          {projects.slice(0, 1).map((p) => (
            <div key={p.project_code} className="mt-3 max-w-md rounded-lg bg-black/[0.03] p-3 ring-1 ring-line">
              <ProjectTip p={p} copy={copy} pf={pf} />
            </div>
          ))}
        </>
      ) : (<>
      <p className="mt-1 text-xs text-fg-muted">
        Looking ahead, {forwardLabel(pf).toLowerCase()}{pf.forward_months?.length
          ? ` (${monthsLabel(pf.forward_months)})` : ""} if each {g} carries on: its forecast return against its target
        (up) and its forecast AI spend against the median {g}'s (right). Start with Review: under target, with
        above-median spend. Hollow grey dot: ramping up, not judged against a full-benefit target yet. Dashed ring: benefits mostly modelled, not metered or attested.
        Point at a {g} for its figures beside the chart; click it to keep them there.
      </p>
      <div className="mt-3">
        <PortfolioQuadrants projects={projects} split={pf.spend_split.value} copy={copy} horizon={forwardLabel(pf)}
                            tip={(p) => <ProjectTip p={p} copy={copy} pf={pf} />} />
      </div>
      </>)}
    </section>
  );
}
