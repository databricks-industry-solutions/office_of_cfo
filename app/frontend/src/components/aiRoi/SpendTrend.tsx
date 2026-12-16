import type { AiRoiSpendV2 } from "../../api";
import { useTerms } from "../../lib/aiRoiTerms";
import { CHART_COLORS } from "../../lib/chartPalette";
import { SERIES, SIGNAL } from "../../lib/aiRoiPalette";
import { TONE_TEXT, fmtShare, fmtUsdExact, monthsLabel } from "../../lib/aiRoiFormat";
import { monthLabel } from "../../lib/demoCalendar";
import type { AiRoiCopy } from "../../lib/industries";
import {
  Axes, finalIndex, frame, Legend, linePath, Marker, MonthHits, MonthTip, SignalMark, StackedBar, useChartBox,
  useMonthTip,
} from "./chartKit";
import { InfoTip } from "./InfoTip";

const C = { token: SERIES.token, opex: SERIES.otherOpex, capex: SERIES.capex, plan: SERIES.plan };

/** All-in AI spend by month (stacked bars; the month in close and the forecast hatched) against the month's
 *  budget and plan (line). */
export function SpendTrend({ s, copy, wide = false }: { s: AiRoiSpendV2; copy: AiRoiCopy; wide?: boolean }) {
  const D = useTerms(copy);
  const def = D.spend_by_month;
  const pts = s.by_month;
  const periods = pts.map((p) => p.period);
  const stack = pts.map((p) => [p.token_spend ?? 0, p.other_opex ?? 0, p.capex ?? 0]);
  const totals = stack.map((x) => x[0] + x[1] + x[2]);
  const plan = pts.map((p) => p.plan ?? 0);
  const last = pts.reduce((k, p, i) => (p.actual ? i : k), -1);
  const final = finalIndex(periods, s.selection.close_period, last);
  const close = final < last ? last : -1;
  const end = pts.length - 1;
  const ups = stack.map((x) => x.reduce((a, v) => a + Math.max(v, 0), 0));
  const downs = stack.map((x) => x.reduce((a, v) => a + Math.min(v, 0), 0));      // credits stack below zero
  const vals = [...ups, ...downs, ...plan];
  const box = useChartBox(wide ? 320 : 300);
  const tip = useMonthTip();
  const f = frame(pts.length, vals, box.width, box.height, wide ? 24 : 18);
  const slot = pts.length > 1 ? f.x(1) - f.x(0) : 40;
  const bw = Math.min(28, slot * 0.6);
  const rows = (i: number) => {
    const p = pts[i];
    const tone = p.tone;
    return [
      { label: "Token spend", value: fmtUsdExact(p.token_spend), color: C.token },
      { label: D.other_opex.title, value: fmtUsdExact(p.other_opex), color: C.opex },
      { label: "AI CapEx", value: fmtUsdExact(p.capex), color: C.capex },
      { label: "All-in AI spend", value: fmtUsdExact(totals[i]), strong: true },
      { label: "Budget and plan", value: fmtUsdExact(p.plan), color: C.plan, dashed: true },
      { label: "Of plan", value: plan[i] ? fmtShare({ value: totals[i] / plan[i] }) : "no plan", tone: TONE_TEXT[tone] },
    ];
  };
  const state = (i: number) => (i === close ? "In close: accruals provisional" : i > last ? "Forecast" : "Closed");
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0" data-testid="ai-roi-spend-trend">
      <h3 className="flex items-center text-base font-semibold text-fg">{def.title}<InfoTip def={def} /></h3>
      <p className="mt-1 text-xs text-fg-muted">
        {monthsLabel(periods)}{final < end ? `; ${close >= 0 ? "the month in close and " : ""}the forecast hatched` : ""}.
        Click a month for its figures.
      </p>
      {pts.length <= 1 && <p className="mt-3 text-sm text-fg-muted">Not enough months for a trend.</p>}
      {pts.length > 1 && (
        <>
          <div ref={(el) => { box.ref(el); tip.box.current = el; }} className="relative mt-3 w-full"
               style={{ height: box.height }}>
          <svg width={f.W} height={f.H} viewBox={`0 0 ${f.W} ${f.H}`} className="block font-sans" role="img"
               aria-label="Monthly all-in AI spend against budget and plan">
            <defs>
              <pattern id="ai-roi-spend-hatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <line x1="0" y1="0" x2="0" y2="5" stroke={SERIES.surface} strokeWidth="2" opacity="0.6" />
              </pattern>
            </defs>
            <Axes f={f} periods={periods} />
            {stack.map((parts, i) => {
              const est = i > final;
              const tone = pts[i].tone;                            // the same rule as every variance
              const over = tone !== "neutral";
              return (
                <g key={periods[i]} data-stack={periods[i]} data-forecast={i > last || undefined}
                   data-close={i === close || undefined} data-over={over || undefined}>
                  <StackedBar f={f} i={i} parts={parts} colors={[C.token, C.opex, C.capex]} width={bw} faded={est} />
                  {est && totals[i] > 0 && (
                    <rect x={f.x(i) - bw / 2} y={f.y(totals[i])} width={bw} height={f.y(0) - f.y(totals[i])}
                          fill="url(#ai-roi-spend-hatch)" />
                  )}
                  {over && <SignalMark x={f.x(i)} y={f.y(ups[i]) - 7} tone={tone === "bad" ? "bad" : "warn"}
                                       color={SIGNAL[tone === "bad" ? "bad" : "warn"]} />}
                </g>
              );
            })}
            <path data-series="plan" d={linePath(plan, f)} fill="none" stroke={C.plan} strokeWidth={2} strokeDasharray="2 3" />
            {close >= 0 && <Marker f={f} i={close} label="In close" />}
            <MonthHits f={f} periods={periods} tip={tip} label={(i) => `${monthLabel(periods[i])}: show the figures`} />
          </svg>
          {tip.active != null && (
            <MonthTip f={f} i={tip.active} title={monthLabel(periods[tip.active])} note={state(tip.active)}
                      rows={rows(tip.active)} pinned={tip.pinned != null} onClose={tip.close} />
          )}
          </div>
          <Legend items={[
            { label: "Token spend", color: C.token, area: true },
            { label: D.other_opex.title, color: C.opex, area: true },
            { label: "AI CapEx", color: C.capex, area: true },
            { label: "Budget and plan", color: C.plan, dashed: true },
            { label: "Over plan by 5–15%", color: SIGNAL.warn, dot: true },
            { label: "by more than 15%", color: SIGNAL.bad, triangle: true },
          ]} />
        </>
      )}
    </section>
  );
}
