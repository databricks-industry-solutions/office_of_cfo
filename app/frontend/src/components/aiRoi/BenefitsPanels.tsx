import type { ReactNode } from "react";
import type { AiRoiBenefitGroup, AiRoiBenefitsV2, AiRoiOptions } from "../../api";
import { useTerms, type Definition } from "../../lib/aiRoiTerms";
import { TONE_TEXT, fmtShare, fmtUsd, fmtUsdExact, fmtUsdTable, monthsLabel } from "../../lib/aiRoiFormat";
import { SERIES, SIGNAL } from "../../lib/aiRoiPalette";
import { monthLabel } from "../../lib/demoCalendar";
import type { AiRoiCopy } from "../../lib/industries";
import {
  Axes, finalIndex, frame, Legend, linePath, Marker, MonthHits, MonthTip, SignalMark, useChartBox, useMonthTip,
} from "./chartKit";
import { InfoTip } from "./InfoTip";

const sum = (xs: (number | null)[]) => xs.reduce<number>((s, x) => s + (x ?? 0), 0);
const ratio = (a: number, b: number) => (b > 0 ? a / b : null);

function Card({ def, testId, children, aside }: { def: Definition; testId: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0" data-testid={testId}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="flex items-center text-base font-semibold text-fg">{def.title}<InfoTip def={def} /></h3>
        {aside}
      </div>
      {children}
    </section>
  );
}

function Tile({ label, def, value, sub, tone = "neutral", testId }: {
  label: string; def: Definition; value: ReactNode; sub?: ReactNode; tone?: keyof typeof TONE_TEXT; testId?: string;
}) {
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0" data-testid={testId}>
      <h3 className="flex items-center text-[11px] uppercase tracking-wide text-fg-subtle">{label}<InfoTip def={def} /></h3>
      <div className={`mt-2 text-3xl font-semibold tracking-tight num ${TONE_TEXT[tone] || "text-fg"}`} data-tone={tone}>{value}</div>
      {sub && <p className="mt-2 text-xs text-fg-muted">{sub}</p>}
    </section>
  );
}

/** The Claims tab with one claim open. */
export const claimHref = (id: string) => `#/ai-roi-claims?claim=${encodeURIComponent(id)}`;

/** Four headline figures: approved against plan, how much is measured, what waits for finance's review, flagged. */
export function BenefitsTiles({ b, copy }: { b: AiRoiBenefitsV2; copy: AiRoiCopy }) {
  const D = useTerms(copy);
  const real = sum(b.by_type.map((t) => t.realised));
  const plan = sum(b.by_type.map((t) => t.planned));
  const att = b.of_plan.value;
  const measured = (b.by_evidence.metered ?? 0) + (b.by_evidence.attested ?? 0);
  const flagged = sum(b.flagged.map((f) => f.benefit_amount));
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4" data-testid="ai-roi-benefits-tiles">
      <Tile label="Approved benefits" def={D.realised_benefits} value={fmtUsd(real)}
            sub={att == null ? "no plan for these months" : (
              <span className={TONE_TEXT[b.of_plan.tone]} data-tone={b.of_plan.tone}>
                {fmtShare({ value: att })} of the {fmtUsd(plan)} plan
              </span>)} />
      <Tile label="Measured or signed off" def={D.benefits_floor} value={real ? fmtShare({ value: measured / real }) : "n/a"}
            sub={<>{fmtUsd(measured)} metered or attested; {fmtUsd(b.by_evidence.modelled)} model estimates</>} />
      <Tile label="Pending review" def={D.pending} value={fmtUsd(b.validation.pending)} testId="ai-roi-pending-tile"
            sub={<>Not counted until approved
              {(b.validation.pending_in_close ?? 0) > 0 && (
                <span data-testid="ai-roi-pending-in-close">
                  {" "}· {fmtUsd(b.validation.pending_in_close)} more in {monthLabel(b.selection.close_period)}, in close
                </span>)}
              {" "}· {fmtUsd(b.validation.rejected)} declined ·{" "}
              <a href="#/ai-roi-claims" className="underline-offset-2 hover:underline">Open the claims</a></>} />
      <Tile label="Flagged (not counted)" def={D.flagged} value={fmtUsd(flagged)} tone={b.flagged.length ? "warn" : "neutral"}
            testId="ai-roi-flagged-tile"
            sub={b.flagged.length ? (
              <>{b.flagged.length} claim{b.flagged.length > 1 ? "s" : ""} waiting for finance ·{" "}
                <a href={claimHref(b.flagged[0].benefit_id)} className="underline-offset-2 hover:underline">
                  {b.flagged.length > 1 ? "Review the first" : "Review it"}</a></>)
              : "No flagged claims"} />
    </div>
  );
}

const BAR_MAX = 1.5;      // the attainment bar runs to 150% of plan; the marker sits at 100%

/** One row per group: realised as a share of plan (bar, marker at plan), attainment coloured, biggest shortfall first. */
function AttainmentRows({ rows, label }: { rows: AiRoiBenefitGroup[]; label: (key: string) => string }) {
  const sorted = [...rows].sort((a, b) => ((b.planned ?? 0) - (b.realised ?? 0)) - ((a.planned ?? 0) - (a.realised ?? 0)));
  return (
    <table className="mt-3 w-full text-sm">
      <thead className="text-[11px] uppercase tracking-wide text-fg-subtle">
        <tr className="border-b border-line">
          <th className="py-2 text-left font-normal" />
          <th className="py-2 text-right font-normal">Realised</th>
          <th className="py-2 text-right font-normal">Plan</th>
          <th className="py-2 text-right font-normal">Of plan</th>
          <th className="py-2 pl-4 font-normal w-[35%]" aria-label="Realised against plan" />
        </tr>
      </thead>
      <tbody>
        {sorted.map((r) => {
          const a = ratio(r.realised ?? 0, r.planned ?? 0);
          const tone = r.tone;
          return (
            <tr key={r.key ?? "none"} className="border-b border-line/60" data-key={r.key} data-tone={tone}>
              <td className="py-2 pr-3 text-fg">{label(r.key ?? "")}</td>
              <td className="py-2 text-right num">{fmtUsdTable(r.realised)}</td>
              <td className="py-2 text-right num text-fg-muted">{fmtUsdTable(r.planned)}</td>
              <td className={`py-2 text-right num ${TONE_TEXT[tone]}`}>{a == null ? "no plan" : fmtShare({ value: a })}</td>
              <td className="py-2 pl-4" aria-hidden="true">
                <div className="relative h-2.5 w-full rounded-sm bg-black/[0.04]">
                  <div className="absolute left-0 top-0 h-2.5 rounded-sm" style={{
                    width: `${(Math.min(a ?? 0, BAR_MAX) / BAR_MAX) * 100}%`, background: SERIES.benefits }} />
                  <div className="absolute -top-0.5 h-3.5 w-0.5" style={{ left: `${(1 / BAR_MAX) * 100}%`, background: SERIES.plan }} />
                </div>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function BenefitsByType({ b, copy }: { b: AiRoiBenefitsV2; copy: AiRoiCopy }) {
  const D = useTerms(copy);
  return (
    <Card def={D.benefits_by_type} testId="ai-roi-benefits-by-type">
      <AttainmentRows rows={b.by_type} label={(k) => copy.benefitTypeLabels[k] ?? k} />
      <Legend items={[{ label: "Realised, as a share of plan", color: SERIES.benefits, area: true },
                      { label: "Plan (100%)", color: SERIES.plan }]} />
    </Card>
  );
}

export function BenefitsByProject({ b, copy, options }: { b: AiRoiBenefitsV2; copy: AiRoiCopy; options: AiRoiOptions }) {
  const D = useTerms(copy);
  const names = new Map(options.projects.map((p) => [p.project_code, p.project_name]));
  return (
    <Card def={D.benefits_by_project} testId="ai-roi-benefits-by-project">
      <AttainmentRows rows={b.by_project} label={(k) => names.get(k) ?? k} />
    </Card>
  );
}

/** Approved benefits by month against the month's plan; dots where a closed month is under 80% (amber) or 50%
 *  (red). The month in close is dashed and counts its pending claims too: finance is still approving them, so it
 *  is not judged. */
export function BenefitsTrend({ b, copy, wide = false }: { b: AiRoiBenefitsV2; copy: AiRoiCopy; wide?: boolean }) {
  const def = useTerms(copy).benefits_by_month;
  const pts = b.by_month;
  const periods = pts.map((p) => p.period);
  const close = periods.indexOf(b.selection.close_period);
  const final = finalIndex(periods, b.selection.close_period, pts.length - 1);
  const real = pts.map((p, i) => (p.realised ?? 0) + (i === close ? p.pending ?? 0 : 0));
  const plan = pts.map((p) => p.planned ?? 0);
  const box = useChartBox(wide ? 320 : 300);
  const tip = useMonthTip();
  const f = frame(pts.length, [...real, ...plan], box.width, box.height);
  // every judged month with the same mark says nothing month by month: say it once, and mark none
  const judged = pts.map((p) => p.tone).filter((t) => t != null);
  const every = judged.length > 1 && judged.every((t) => t === judged[0]) && (judged[0] === "warn" || judged[0] === "bad")
    ? judged[0] : null;
  const rows = (i: number) => {
    const p = pts[i];
    const a = ratio(p.realised ?? 0, plan[i]);
    return [
      { label: "Approved", value: fmtUsdExact(p.realised), color: SERIES.benefits },
      ...((p.pending ?? 0) > 0 ? [{ label: "Pending review", value: fmtUsdExact(p.pending), color: SERIES.benefits,
                                    dashed: true }] : []),
      { label: "Plan", value: fmtUsdExact(p.planned), color: SERIES.plan, dashed: true },
      { label: "Approved, of plan", value: a == null ? "no plan" : fmtShare({ value: a }),
        tone: p.tone == null ? undefined : TONE_TEXT[p.tone], strong: true },
    ];
  };
  return (
    <Card def={def} testId="ai-roi-benefits-trend">
      <p className="mt-1 text-xs text-fg-muted">
        {monthsLabel(periods)}{close >= 0 ? "; the month in close is dashed, with its pending claims, and not judged yet"
          : ""}. Click a month for its figures.
        {every && <>{" "}
          <span className={TONE_TEXT[every]} data-testid="ai-roi-benefits-every-month" data-tone={every}>
            Every closed month is under {every === "bad" ? "50%" : "80%"} of plan.
          </span></>}
      </p>
      {pts.length > 1 ? (
        <>
          <div ref={(el) => { box.ref(el); tip.box.current = el; }} className="relative mt-3 w-full"
               style={{ height: box.height }}>
          <svg width={f.W} height={f.H} viewBox={`0 0 ${f.W} ${f.H}`} className="block font-sans" role="img"
               aria-label="Approved benefits against plan by month">
            <Axes f={f} periods={periods} />
            <path data-series="plan" d={linePath(plan, f)} fill="none" stroke={SERIES.plan} strokeWidth={2} strokeDasharray="2 3" />
            <path data-series="realised" d={linePath(real, f, 0, Math.max(final, 0))} fill="none" stroke={SERIES.benefits}
                  strokeWidth={2.5} />
            {final < pts.length - 1 && (
              <path data-series="in-close" d={linePath(real, f, Math.max(final, 0), pts.length - 1)} fill="none"
                    stroke={SERIES.benefits} strokeWidth={2} strokeDasharray="5 4" />
            )}
            {pts.map((p, i) => {
              const tone = p.tone;
              return (tone === "bad" || tone === "warn") && tone !== every
                ? <SignalMark key={p.period} x={f.x(i)} y={f.y(real[i])} tone={tone} color={SIGNAL[tone]} />
                : null;
            })}
            {close >= 0 && <Marker f={f} i={close} label="In close" />}
            <MonthHits f={f} periods={periods} tip={tip} label={(i) => `${monthLabel(periods[i])}: show the figures`} />
          </svg>
          {tip.active != null && (
            <MonthTip f={f} i={tip.active} title={monthLabel(periods[tip.active])}
                      note={tip.active === close ? "In close: claims still being approved" : "Closed"}
                      rows={rows(tip.active)} pinned={tip.pinned != null} onClose={tip.close} />
          )}
          </div>
          <Legend items={[
            { label: "Approved benefits", color: SERIES.benefits },
            ...(close >= 0 ? [{ label: "In close (with pending)", color: SERIES.benefits, dashed: true }] : []),
            { label: "Plan", color: SERIES.plan, dashed: true },
            ...(every ? [] : [{ label: "Under 80% of plan", color: SIGNAL.warn, dot: true },
                              { label: "under 50%", color: SIGNAL.bad, triangle: true }]),
          ]} />
        </>
      ) : <p className="mt-3 text-sm text-fg-muted">One month only: see the figures above.</p>}
    </Card>
  );
}

type Part = { label: string; value: number; color: string; hatched?: boolean; outlined?: boolean };

function StackBar({ parts }: { parts: Part[] }) {
  const total = sum(parts.map((p) => p.value)) || 1;
  return (
    <div className="mt-3 flex h-3 w-full overflow-hidden rounded-sm" aria-hidden="true">
      {parts.map((p) => (
        <div key={p.label} style={{
          width: `${(p.value / total) * 100}%`, background: p.outlined ? "transparent" : p.color,
          boxShadow: p.outlined ? `inset 0 0 0 1.5px ${p.color}` : undefined,
          backgroundImage: p.hatched ? `repeating-linear-gradient(45deg, ${SERIES.surface} 0 2px, transparent 2px 6px)` : undefined,
        }} />
      ))}
    </div>
  );
}

/** How solid the benefits are: evidence level, and how far finance has validated them. */
export function EvidenceAndValidation({ b, copy }: { b: AiRoiBenefitsV2; copy: AiRoiCopy }) {
  const D = useTerms(copy);
  const ev: Part[] = [
    { label: "Metered", value: b.by_evidence.metered ?? 0, color: SERIES.benefits },
    { label: "Attested", value: b.by_evidence.attested ?? 0, color: SERIES.attested },
    { label: "Modelled", value: b.by_evidence.modelled ?? 0, color: SERIES.modelled, hatched: true },
  ];
  // pending is outlined, not hatched: hatching means "model estimate" on this tab
  const va: Part[] = [
    { label: "Approved", value: b.validation.validated ?? 0, color: SERIES.benefits },
    { label: "Pending review (not counted)", value: b.validation.pending ?? 0, color: SERIES.benefits, outlined: true },
  ];
  const rows = (parts: typeof ev) => { const total = sum(parts.map((x) => x.value)); return (
    <dl className="mt-2 space-y-1 text-xs">
      {parts.map((p) => (
        <div key={p.label} className="flex justify-between gap-3 text-fg-muted">
          <dt className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2 w-2 rounded-sm" style={p.outlined
              ? { boxShadow: `inset 0 0 0 1.5px ${p.color}` } : { background: p.color }} />{p.label}
          </dt>
          <dd className="num">{fmtUsd(p.value)}{total ? ` (${fmtShare({ value: p.value / total })})` : ""}</dd>
        </div>
      ))}
    </dl>
  ); };
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      <Card def={D.evidence} testId="ai-roi-evidence">
        <StackBar parts={ev} />
        {rows(ev)}
      </Card>
      <Card def={D.validation} testId="ai-roi-validation">
        <StackBar parts={va} />
        {rows(va)}
        <p className="mt-2 text-xs text-fg-subtle">Declined (never counted): {fmtUsd(b.validation.rejected)}</p>
      </Card>
    </div>
  );
}

/** Revenue uplift at revenue and at margin, and the context figures that never count. */
export function UpliftAndContext({ b, copy }: { b: AiRoiBenefitsV2; copy: AiRoiCopy }) {
  const D = useTerms(copy);
  const rev = b.revenue_uplift.revenue ?? 0;
  const margin = b.revenue_uplift.margin ?? 0;
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      <Card def={D.revenue_uplift} testId="ai-roi-uplift">
        <dl className="mt-3 space-y-1 text-sm">
          <div className="flex justify-between gap-3"><dt className="text-fg-muted">Uplift revenue</dt><dd className="num">{fmtUsd(rev)}</dd></div>
          <div className="flex justify-between gap-3"><dt className="text-fg-muted">Counted at margin</dt>
            <dd className="num">{fmtUsd(margin)}{rev ? ` (${fmtShare({ value: margin / rev })})` : ""}</dd></div>
        </dl>
      </Card>
      <Card def={D.context_benefits} testId="ai-roi-context">
        <dl className="mt-3 space-y-1 text-sm text-fg-muted">
          <div className="flex justify-between gap-3"><dt>Hours saved</dt>
            <dd className="num">{Math.round(b.context.hours_saved ?? 0).toLocaleString("en-US")}</dd></div>
          <div className="flex justify-between gap-3"><dt>Losses avoided</dt><dd className="num">{fmtUsd(b.context.losses_avoided)}</dd></div>
        </dl>
        <p className="mt-2 text-xs text-fg-subtle">Not added to benefits or returns.</p>
      </Card>
    </div>
  );
}

/** The flagged claims, one row each, for finance to resolve. */
export function FlaggedClaims({ b, copy, options }: { b: AiRoiBenefitsV2; copy: AiRoiCopy; options: AiRoiOptions }) {
  const D = useTerms(copy);
  const projects = new Map(options.projects.map((p) => [p.project_code, p.project_name]));
  const bus = new Map(options.regions.flatMap((r) => r.legal_entities.flatMap((l) =>
    l.business_units.map((u) => [u.business_unit_id, u.business_unit_name] as const))));
  const cell = "px-3 py-2";
  return (
    <Card def={D.flagged_claims} testId="ai-roi-flagged"
          aside={<span className="text-xs text-fg-muted">{b.flagged.length} claim{b.flagged.length === 1 ? "" : "s"}</span>}>
      {b.flagged.length ? (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-[11px] uppercase tracking-wide text-fg-subtle">
              <tr className="border-b border-line">
                {["Month", copy.groupingLabel, "Entity", "Type", "Amount", "GL account (baseline)", "Reason", "Validation", ""]
                  .map((h) => <th key={h} className={`${cell} font-normal ${h === "Amount" ? "text-right" : "text-left"}`}>{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {b.flagged.map((f) => (
                <tr key={f.benefit_id} className="border-b border-line/60" data-claim={f.benefit_id}>
                  <td className={cell}>{monthLabel(f.period)}</td>
                  <td className={cell} title={f.benefit_id}>{projects.get(f.project_code ?? "") ?? f.project_code}</td>
                  <td className={cell}>{bus.get(f.business_unit_id ?? "") ?? f.business_unit_id}</td>
                  <td className={cell}>{copy.benefitTypeLabels[f.benefit_type] ?? f.benefit_type} · {f.evidence_level}</td>
                  <td className={`${cell} text-right num ${TONE_TEXT.warn}`}>{fmtUsdTable(f.benefit_amount)}</td>
                  <td className={cell}>{f.affected_account ?? "—"}{f.baseline_amount != null ? ` (${fmtUsdTable(f.baseline_amount)})` : ""}</td>
                  <td className={cell}>{f.flag_reason}</td>
                  <td className={cell}>{f.validation_status ?? "—"}</td>
                  <td className={`${cell} text-right`}>
                    <a href={claimHref(f.benefit_id)} className="whitespace-nowrap text-fg underline-offset-2 hover:underline"
                       data-testid="ai-roi-flagged-open">Review the claim</a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="mt-3 text-sm text-fg-muted" data-testid="ai-roi-flagged-none">
          <span className="text-signal-good">No flagged claims in {monthsLabel(b.months.actual)}.</span>{" "}
          A claim is flagged when it is above the measured change in its GL account. A claim the queue marks with a
          warning (a model estimate, or above its business case) is a question, not a flag.{" "}
          <a href="#/ai-roi-claims" className="text-fg underline-offset-2 hover:underline">Open the claims</a>
        </p>
      )}
    </Card>
  );
}
