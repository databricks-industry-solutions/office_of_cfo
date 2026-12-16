import type { AiRoiBreakevenV2 } from "../../api";
import { CHART_COLORS } from "../../lib/chartPalette";
import { SERIES } from "../../lib/aiRoiPalette";
import { fmtShare, fmtUsdExact, monthsLabel, naLabel, naTitle } from "../../lib/aiRoiFormat";
import { useTerms } from "../../lib/aiRoiTerms";
import { monthLabel } from "../../lib/demoCalendar";
import type { AiRoiCopy } from "../../lib/industries";
import {
  Axes, bandPath, finalIndex, frame, Legend, linePath, Marker, MonthHits, MonthTip, useChartBox, useMonthTip,
} from "./chartKit";
import { InfoTip } from "./InfoTip";

const C = { benefits: SERIES.benefits, capex: SERIES.capex, opex: SERIES.token };

function payback(be: AiRoiBreakevenV2): string {
  return be.payback_months ? ` · payback ${be.payback_months} months` : "";
}

export function breakevenHeadline(be: AiRoiBreakevenV2): { text: string; title?: string } {
  switch (be.state) {
    case "actual": return { text: `Breakeven reached in ${monthLabel(be.month ?? "")}${payback(be)}` };
    case "forecast": return { text: `Breakeven forecast for ${monthLabel(be.month ?? "")}${payback(be)}` };
    case "not_within_forecast": {
      const last = be.series[be.series.length - 1]?.period;
      return { text: `Not reached within the forecast${last ? ` (to ${monthLabel(last)})` : ""}` };
    }
    case "na": return { text: `Breakeven n/a: ${naLabel(be.na ?? "no_data").toLowerCase()}`,
      title: naTitle(be.na ?? "no_data") };
    default: return { text: "No AI spend or benefits recorded yet" };
  }
}

/** Cumulative benefits against stacked cumulative CapEx and OpEx, lifetime to date plus forecast. */
export function BreakevenGraph({ be, copy }: { be: AiRoiBreakevenV2; copy: AiRoiCopy }) {
  const D = useTerms(copy);
  const head = breakevenHeadline(be);
  const s = be.series;
  const periods = s.map((p) => p.period);
  const capex = s.map((p) => p.cum_capex);
  const cost = s.map((p) => p.cum_capex + p.cum_opex);
  const benefits = s.map((p) => p.cum_benefits);
  const zero = s.map(() => 0);
  const lastActual = s.reduce((k, p, i) => (p.actual ? i : k), -1);
  const last = finalIndex(periods, be.selection.close_period, lastActual);      // solid to the last closed month
  const close = last < lastActual ? lastActual : -1;
  const box = useChartBox(300);
  const tip = useMonthTip();
  const rows = (i: number) => [
    { label: "Cumulative benefits", value: fmtUsdExact(benefits[i]), color: C.benefits, dashed: i > last },
    { label: "Cumulative CapEx", value: fmtUsdExact(capex[i]), color: C.capex },
    { label: "Cumulative OpEx (incl. tokens)", value: fmtUsdExact(s[i].cum_opex), color: C.opex },
    { label: "Benefits less cost", value: fmtUsdExact(benefits[i] - cost[i]), strong: true },
    { label: "This month: benefits", value: fmtUsdExact(s[i].benefits) },
    { label: "This month: cost", value: fmtUsdExact(s[i].capex + s[i].opex) },
  ];
  const f = frame(s.length, [...cost, ...benefits], box.width, box.height);
  const crossing = be.month ? periods.indexOf(be.month) : -1;
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0" data-testid="ai-roi-breakeven">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="flex items-center text-base font-semibold text-fg">Breakeven<InfoTip def={D.breakeven} /></h3>
        <p className="flex items-center text-sm text-fg" title={head.title} data-state={be.state}>
          {head.text}{be.payback_months ? <InfoTip def={D.payback} /> : null}
        </p>
      </div>

      <p className="mt-1 text-xs text-fg-muted">
        Lifetime to date{lastActual >= 0 ? ` (${monthsLabel(periods.filter((_, i) => i <= lastActual))})` : ""},
        {close >= 0 ? " the month in close and" : ""} the forecast dashed. Click a month for its figures.
        {be.project_cost_coverage != null && <> Project cost recorded for {fmtShare({ value: be.project_cost_coverage })} of
          AI spend.</>}
      </p>
      {s.length === 1 && <p className="mt-3 text-sm text-fg-muted">One month of data so far: no path to draw yet.</p>}
      {s.length > 1 && (
        <>
          <div ref={(el) => { box.ref(el); tip.box.current = el; }} className="relative mt-3 w-full"
               style={{ height: box.height }}>
          <svg width={f.W} height={f.H} viewBox={`0 0 ${f.W} ${f.H}`} className="block font-sans" role="img"
               aria-label="Cumulative benefits against cumulative AI CapEx and OpEx">
            <defs>
              <pattern id="ai-roi-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <line x1="0" y1="0" x2="0" y2="6" stroke={CHART_COLORS.axis} strokeWidth="2" opacity="0.35" />
              </pattern>
            </defs>
            <Axes f={f} periods={periods} />
            <path d={bandPath(zero, capex, f, 0, last)} fill={C.capex} opacity={0.35} />
            <path d={bandPath(capex, cost, f, 0, last)} fill={C.opex} opacity={0.3} />
            <g data-forecast="true">
              <path d={bandPath(zero, capex, f, Math.max(last, 0), s.length - 1)} fill={C.capex} opacity={0.15} />
              <path d={bandPath(capex, cost, f, Math.max(last, 0), s.length - 1)} fill={C.opex} opacity={0.12} />
              <path d={bandPath(zero, cost, f, Math.max(last, 0), s.length - 1)} fill="url(#ai-roi-hatch)" />
              <path d={linePath(benefits, f, Math.max(last, 0), s.length - 1)} fill="none" stroke={C.benefits}
                    strokeWidth={2} strokeDasharray="5 4" />
            </g>
            <path d={linePath(benefits, f, 0, last)} fill="none" stroke={C.benefits} strokeWidth={2.5} />
            {close >= 0 && <Marker f={f} i={close} label="In close" />}
            {crossing >= 0 && <Marker f={f} i={crossing} label="Breakeven" color={C.benefits} dashed={false}
                                      row={close >= 0 && Math.abs(crossing - close) <= 2 ? 1 : 0} />}
            <MonthHits f={f} periods={periods} tip={tip} label={(i) => `${monthLabel(periods[i])}: show the figures`} />
          </svg>
          {tip.active != null && (
            <MonthTip f={f} i={tip.active} title={monthLabel(periods[tip.active])}
                      note={tip.active === close ? "In close: approved claims so far" : tip.active > lastActual ? "Forecast"
                        : "Closed"}
                      rows={rows(tip.active)} pinned={tip.pinned != null} onClose={tip.close} />
          )}
          </div>
          <Legend items={[
            { label: "Cumulative benefits", color: C.benefits },
            { label: "Cumulative CapEx", color: C.capex, area: true },
            { label: "Cumulative OpEx (incl. tokens)", color: C.opex, area: true },
            { label: close >= 0 ? "In close and forecast" : "Forecast", color: CHART_COLORS.axis, dashed: true },
          ]} />
        </>
      )}
    </section>
  );
}
