import type { AiRoiEvolutionV2 } from "../../api";
import { useTerms } from "../../lib/aiRoiTerms";
import { CHART_COLORS } from "../../lib/chartPalette";
import { SERIES } from "../../lib/aiRoiPalette";
import { fmtUsdExact, monthsLabel } from "../../lib/aiRoiFormat";
import { monthLabel } from "../../lib/demoCalendar";
import type { AiRoiCopy } from "../../lib/industries";
import {
  Axes, finalIndex, frame, Legend, linePath, Marker, MonthHits, MonthTip, StackedBar, useChartBox, useMonthTip,
} from "./chartKit";
import { InfoTip } from "./InfoTip";

const C = { token: SERIES.token, opex: SERIES.otherOpex, capex: SERIES.capex, benefits: SERIES.benefits };

/** All-in AI spend by month (token, other OpEx, CapEx stacked) against approved benefits. The month in close
 *  and the forecast are estimates, hatched and dashed: the month in close counts its pending claims too, so its
 *  benefits don't dip while finance is still approving them. */
export function Evolution({ ev, copy }: { ev: AiRoiEvolutionV2; copy: AiRoiCopy }) {
  const D = useTerms(copy);
  const def = D.evolution;
  const pts = ev.points;
  const periods = pts.map((p) => p.period);
  const stack = pts.map((p) => [p.token_spend ?? 0, p.other_opex ?? 0, p.capex ?? 0]);
  const totals = stack.map((s) => s[0] + s[1] + s[2]);
  const last = pts.reduce((k, p, i) => (p.actual ? i : k), -1);
  const final = finalIndex(periods, ev.selection.close_period, last);
  const close = final < last ? last : -1;                                          // the month in close, if shown
  const benefits = pts.map((p, i) => (p.benefits ?? 0) + (i === close ? p.pending ?? 0 : 0));
  const end = pts.length - 1;
  const ups = stack.map((x) => x.reduce((a, v) => a + Math.max(v, 0), 0));
  const downs = stack.map((x) => x.reduce((a, v) => a + Math.min(v, 0), 0));      // credits stack below zero
  const box = useChartBox(300);
  const tip = useMonthTip();
  const f = frame(pts.length, [...ups, ...downs, ...benefits], box.width, box.height, 18);
  const slot = pts.length > 1 ? f.x(1) - f.x(0) : 40;
  const bw = Math.min(28, slot * 0.6);
  const estimate = final < end;
  const state = (i: number) => (i === close ? "In close: approved and pending claims" : i > last ? "Forecast" : "Closed");
  const rows = (i: number) => {
    const p = pts[i];
    return [
      { label: "Token spend", value: fmtUsdExact(p.token_spend), color: C.token },
      { label: D.other_opex.title, value: fmtUsdExact(p.other_opex), color: C.opex },
      { label: "AI CapEx", value: fmtUsdExact(p.capex), color: C.capex },
      { label: "All-in AI spend", value: fmtUsdExact(totals[i]), strong: true },
      { label: i > last ? "Forecast benefits" : "Approved benefits", value: fmtUsdExact(p.benefits), color: C.benefits,
        dashed: i > final },
      ...(i === close ? [{ label: "Pending review", value: fmtUsdExact(p.pending), color: C.benefits, dashed: true }] : []),
      { label: "Benefits less all-in spend", value: fmtUsdExact(benefits[i] - totals[i]), strong: true },
    ];
  };
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0" data-testid="ai-roi-evolution">
      <h3 className="flex items-center text-base font-semibold text-fg">{def.title}<InfoTip def={def} /></h3>
      <p className="mt-1 text-xs text-fg-muted">
        {monthsLabel(periods)}{estimate ? `; ${close >= 0 ? "the month in close and " : ""}the forecast hatched and dashed`
          : ""}. All-in AI spend, so it agrees with net AI return. Click a month for its figures.
      </p>
      {pts.length > 1 ? (
        <>
          <div ref={(el) => { box.ref(el); tip.box.current = el; }} className="relative mt-3 w-full"
               style={{ height: box.height }}>
          <svg width={f.W} height={f.H} viewBox={`0 0 ${f.W} ${f.H}`} className="block font-sans" role="img"
               aria-label="Monthly all-in AI spend and approved benefits">
            <defs>
              <pattern id="ai-roi-evo-hatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <line x1="0" y1="0" x2="0" y2="5" stroke={SERIES.surface} strokeWidth="2" opacity="0.6" />
              </pattern>
            </defs>
            <Axes f={f} periods={periods} />
            {stack.map((parts, i) => {
              const est = i > final;
              return (
                <g key={periods[i]} data-forecast={i > last || undefined} data-close={i === close || undefined}
                   data-stack={periods[i]}>
                  <StackedBar f={f} i={i} parts={parts} colors={[C.token, C.opex, C.capex]} width={bw} faded={est} />
                  {est && totals[i] > 0 && (
                    <rect x={f.x(i) - bw / 2} y={f.y(totals[i])} width={bw} height={f.y(0) - f.y(totals[i])}
                          fill="url(#ai-roi-evo-hatch)" />
                  )}
                </g>
              );
            })}
            <g data-series="benefits">
              <path d={linePath(benefits, f, 0, Math.max(final, 0))} fill="none" stroke={C.benefits} strokeWidth={2.5} />
              {estimate && (
                <path data-forecast="true" d={linePath(benefits, f, Math.max(final, 0), end)} fill="none"
                      stroke={C.benefits} strokeWidth={2} strokeDasharray="5 4" />
              )}
            </g>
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
            { label: "Approved benefits", color: C.benefits },
            ...(estimate ? [{ label: close >= 0 ? "In close (with pending) and forecast" : "Forecast",
                              color: CHART_COLORS.axis, dashed: true }] : []),
          ]} />
        </>
      ) : <p className="mt-3 text-sm text-fg-muted">Not enough months for a trend.</p>}
    </section>
  );
}
