import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { AiRoiFlag, AiRoiPortfolioProject, AiRoiQuadrant } from "../../api";
import { CHART_COLORS } from "../../lib/chartPalette";
import { SERIES, SIGNAL } from "../../lib/aiRoiPalette";
import { PHASE_LABEL, TONE_TEXT, fmtShare, fmtUsd, fmtUsdTable, type Tone } from "../../lib/aiRoiFormat";
import type { AiRoiCopy } from "../../lib/industries";
import { niceStep, useChartBox } from "./chartKit";

/** The caveats on a project's dot (``flags`` from the API; none from an older one). */
export const flagsOf = (p: AiRoiPortfolioProject): AiRoiFlag[] => p.flags ?? [];
const FLAG_TONE: Record<AiRoiFlag["severity"], Tone> = { info: "neutral", warn: "warn", bad: "bad" };

/** A project's caveats as short text: grey for context, amber or red where the record disagrees with the dot. */
export function FlagChips({ flags, className = "" }: { flags: AiRoiFlag[]; className?: string }) {
  if (!flags.length) return null;
  return (
    <ul className={`flex flex-wrap gap-x-2.5 gap-y-0.5 text-[11px] ${className}`} data-flags="">
      {flags.map((f) => (
        <li key={f.kind} data-flag={f.kind} data-severity={f.severity}
            className={f.severity === "info" ? "text-fg-subtle" : TONE_TEXT[FLAG_TONE[f.severity]]}>{f.label}</li>
      ))}
    </ul>
  );
}

export type Quadrant = AiRoiQuadrant;

/** The quadrants in the order to look at them, named for the decision they suggest (the CFO decides): a lot at
 *  stake under target first. The colour is the judgement the position makes (at or above target green; under it
 *  red on a larger forecast spend, amber on a smaller one). */
export const QUADRANTS: { id: Quadrant; title: string; hint: string; top: boolean; right: boolean; color: string }[] = [
  { id: "review", title: "Review", hint: "Under target, spend above the median", top: false, right: true, color: SIGNAL.bad },
  { id: "watch", title: "Rethink or wind down", hint: "Under target, spend below the median", top: false, right: false,
    color: SIGNAL.warn },
  { id: "grow", title: "Keep going", hint: "On target or above, spend below the median", top: true, right: false,
    color: SIGNAL.good },
  { id: "scale", title: "Support", hint: "On target or above, spend above the median", top: true, right: true,
    color: SIGNAL.good },
];
const Q = Object.fromEntries(QUADRANTS.map((q) => [q.id, q])) as Record<Quadrant, (typeof QUADRANTS)[number]>;

const HALO = { paintOrder: "stroke", stroke: SERIES.surface, strokeWidth: 3, strokeLinejoin: "round" } as const;
const Y_CAP = 4;                 // 400% of target: anything above sits on the top edge

type Point = { p: AiRoiPortfolioProject; a: number; spend: number; q: Quadrant };

const HEIGHT = 576;                  // 20% taller than the first version, for room to read 100 projects
export const MAX_LABELS = 10;     // names on the chart; every other project is a dot with its pop-up
export const LIST_ROWS = 5;       // projects per quadrant in "Where to look" before "Show all"

/** The projects named on the chart, in the order they get a place: every one to review first, then the largest
 *  forecast spend, up to MAX_LABELS. */
export function labelled(pts: { p: AiRoiPortfolioProject; spend: number; q: Quadrant }[]): string[] {
  const bySpend = [...pts].sort((a, b) => b.spend - a.spend);
  return [...bySpend.filter((d) => d.q === "review"), ...bySpend.filter((d) => d.q !== "review")]
    .slice(0, MAX_LABELS).map((d) => d.p.project_code);
}

/** Smaller dots as the chart fills up. */
export function dotRadius(n: number): number {
  return n > 60 ? 3.5 : n > 30 ? 4.5 : 6.5;
}

/** The live projects looking ahead: their forecast return against target (up) and forecast AI spend against a fair
 *  share (right), beside a list of them in the order to look at them. Pointing at a project in either highlights
 *  it in both; pointing at its dot shows ``tip`` in place of the list, so the chart stays in view, and a click keeps
 *  it there until closed. */
export function PortfolioQuadrants({ projects, split, copy, tip, horizon }: {
  projects: AiRoiPortfolioProject[];
  /** the forecast AI spend between left and right (the server's median of the placed projects) */
  split: number | null;
  copy: AiRoiCopy; tip?: (p: AiRoiPortfolioProject) => ReactNode;
  /** "Next 11 months", for the spend axis */
  horizon?: string;
}) {
  const [hover, setHover] = useState<string | null>(null);      // pointed at, on the chart or in the list
  const [peek, setPeek] = useState<string | null>(null);        // pointed at on the chart: its figures on the right
  const [pinned, setPinned] = useState<string | null>(null);    // clicked: its figures stay until closed
  // placed on a card of two or more: the server sends a quadrant; the spend is the forecast's, as placed
  const pts: Point[] = projects.filter((p) => p.position.quadrant != null)
    .map((p) => ({ p, a: p.position.attainment!, spend: (p.forward ?? p).ai_spend ?? 0, q: p.position.quadrant! }));
  if (split == null || pts.length < 2) return null;
  const med = split;                                                      // the typical project's forecast spend
  const where = (k: AiRoiPortfolioProject["position"]["placement"]) => projects.filter((p) => p.position.placement === k);
  const targets = pts.some(({ p }) => (p.forward?.rotu_target ?? p.rotu_target)?.value != null);
  const shown = tip ? pts.find((d) => d.p.project_code === (peek ?? pinned)) : undefined;
  const point = (code: string | null) => { setHover(code); setPeek(code); };
  const pin = (code: string) => setPinned((was) => (was === code ? null : code));
  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]" data-testid="ai-roi-portfolio-quadrants">
      <QuadrantChart pts={pts} med={med} targets={targets} hover={hover ?? pinned} onPoint={point} onPin={pin}
                     copy={copy} horizon={horizon} />
      {shown && tip ? (
        <ProjectPanel pinned={pinned === shown.p.project_code} onClose={() => setPinned(null)}>{tip(shown.p)}</ProjectPanel>
      ) : (
        <WhereToLook pts={pts} hover={hover} onHover={setHover} onPick={tip ? pin : undefined} targets={targets}
                     noun={copy.groupingLabel.toLowerCase()} building={where("build")} early={where("too_early")}
                     unplaced={where("no_forecast")} />
      )}
    </div>
  );
}

/** One project's figures where the list was: while its dot is pointed at, or kept there by a click. */
function ProjectPanel({ pinned, onClose, children }: { pinned: boolean; onClose: () => void; children: ReactNode }) {
  return (
    <div className="space-y-2 xl:max-h-[576px] xl:overflow-y-auto" data-testid="ai-roi-project-tip" data-pinned={pinned || undefined}>
      <div className="flex items-baseline justify-between gap-2">
        <h4 className="text-[11px] uppercase tracking-wide text-fg-subtle">{pinned ? "Kept here" : "Pointed at"}</h4>
        {pinned ? (
          <button type="button" onClick={onClose} data-testid="ai-roi-project-tip-close"
                  className="text-xs text-fg-muted underline-offset-2 hover:text-fg hover:underline">Back to where to look</button>
        ) : <span className="text-[11px] text-fg-subtle">Click the dot to keep these figures here</span>}
      </div>
      <div className="rounded-lg bg-black/[0.03] p-3 ring-1 ring-line">{children}</div>
    </div>
  );
}

function QuadrantChart({ pts, med, targets, hover, onPoint, onPin, copy, horizon }: {
  pts: Point[]; med: number; targets: boolean; hover: string | null; onPoint: (code: string | null) => void;
  onPin: (code: string) => void; copy: AiRoiCopy; horizon?: string;
}) {
  const box = useChartBox(HEIGHT, 900);
  // the labels' widths as drawn (an estimate until the first render measures them), for placing them
  const svg = useRef<SVGSVGElement | null>(null);
  const [widths, setWidths] = useState<Record<string, number>>({});
  useLayoutEffect(() => {
    const next: Record<string, number> = {};
    svg.current?.querySelectorAll<SVGTextElement>("text[data-label]").forEach((el) => {
      next[el.dataset.label as string] = Math.ceil(el.getComputedTextLength());
    });
    if (Object.entries(next).some(([k, v]) => widths[k] !== v)) setWidths(next);
  });
  const W = box.width, H = box.height, padL = 96, padR = 12, padT = 8, padB = 50;
  // linear scales from 0 with round ticks; the target and the fair share sit where their values fall
  const hi = Math.max(...pts.map((d) => d.spend), med);
  const xStep = niceStep(hi * 1.05);
  const xMax = Math.ceil((hi * 1.05) / xStep) * xStep;
  const yRaw = Math.min(Y_CAP, Math.max(1.5, Math.max(...pts.map((d) => d.a)) * 1.1));
  const yStep = niceStep(yRaw);
  const yMax = Math.ceil(yRaw / yStep) * yStep;
  const x = (v: number) => padL + (Math.max(v, 0) / xMax) * (W - padL - padR);
  const y = (a: number) => padT + (1 - Math.min(Math.max(a, 0), yMax) / yMax) * (H - padT - padB);
  const midX = x(med), midY = y(1);
  const medianLabel = `Median ${copy.groupingLabel.toLowerCase()} ${fmtUsd(med)}`;
  const xTicks: number[] = [], yTicks: number[] = [];
  for (let v = 0; v <= xMax + xStep / 2; v += xStep) xTicks.push(v);
  for (let v = 0; v <= yMax + yStep / 2; v += yStep) yTicks.push(Math.round(v * 1000) / 1000);
  // each label tries eight places round its dot, and takes the one with the fewest clashes with other labels,
  // other dots, the corner names and the plot's edges
  type Box = { x0: number; x1: number; y0: number; y1: number };
  const hit = (a: Box, b: Box) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
  const r = dotRadius(pts.length), clear = r + 1.5;
  const dots: Box[] = pts.map((d) => ({ x0: x(d.spend) - clear, x1: x(d.spend) + clear, y0: y(d.a) - clear,
                                        y1: y(d.a) + clear }));
  const named = labelled(pts);
  const corners: Box[] = QUADRANTS.map((q) => {
    const w = q.title.length * 7.2 + 20;
    const x0 = q.right ? W - padR - w : padL;
    const y0 = q.top ? padT : midY;
    return { x0, x1: x0 + w, y0, y1: y0 + 24 };
  });
  const lines: Box[] = [{ x0: midX - 1, x1: midX + 1, y0: padT, y1: H - padB }, { x0: padL, x1: W - padR, y0: midY - 1, y1: midY + 1 }];
  const taken: Box[] = [];
  const index = new Map(pts.map((d, i) => [d.p.project_code, i]));
  const placed = new Map<string, { anchor: "start" | "end" | "middle"; x: number; y: number }>();
  for (const code of named) {                       // in priority order: the ones to review get the best places
    const i = index.get(code) as number;
    const d = pts[i];
    const cx = x(d.spend), cy = y(d.a), w = (widths[d.p.project_code] ?? d.p.project_name.length * 6) + 4;
    const tries: { anchor: "start" | "end" | "middle"; x: number; y: number }[] = [
      { anchor: "start", x: cx + 10, y: cy + 4 }, { anchor: "end", x: cx - 10, y: cy + 4 },
      { anchor: "middle", x: cx, y: cy - 12 }, { anchor: "middle", x: cx, y: cy + 20 },
      { anchor: "end", x: cx + 4, y: cy - 12 }, { anchor: "end", x: cx + 4, y: cy + 20 },
      { anchor: "start", x: cx - 4, y: cy - 12 }, { anchor: "start", x: cx - 4, y: cy + 20 },
      // a second ring, for dots that nearly coincide
      { anchor: "start", x: cx + 10, y: cy - 14 }, { anchor: "start", x: cx + 10, y: cy + 22 },
      { anchor: "end", x: cx - 10, y: cy - 14 }, { anchor: "end", x: cx - 10, y: cy + 22 },
      { anchor: "middle", x: cx, y: cy - 26 }, { anchor: "middle", x: cx, y: cy + 34 },
    ];
    // a label above or below its dot slides sideways to stay inside the plot; beside it, it can't
    const at = (c: (typeof tries)[number]): Box => {
      let x0 = c.anchor === "start" ? c.x : c.anchor === "end" ? c.x - w : c.x - w / 2;
      if (c.anchor === "middle") x0 = Math.min(Math.max(x0, padL + 4), W - padR - 4 - w);
      return { x0, x1: x0 + w, y0: c.y - 12, y1: c.y + 5 };
    };
    const cost = (c: (typeof tries)[number]) => {
      const b = at(c);
      // a label over another label is the worst: it can't be read at all
      return (b.x0 < padL + 2 || b.x1 > W - padR - 2 ? 3 : 0) + 4 * taken.filter((o) => hit(b, o)).length
        + 2 * dots.filter((o, k) => k !== i && hit(b, o)).length + corners.filter((o) => hit(b, o)).length
        + lines.filter((o) => hit(b, o)).length;
    };
    const best = tries.reduce((b, c) => (cost(c) < cost(b) ? c : b));
    // drawn from its box's left edge, so a slid label lands where it was placed
    const pick = best.anchor === "middle" ? { anchor: "start" as const, x: at(best).x0 + 2, y: best.y } : best;
    taken.push(at(pick));
    placed.set(code, pick);
  }
  const text = { fontFamily: "inherit", fontSize: 11, fill: CHART_COLORS.axis } as const;
  return (
    <div ref={box.ref} className="relative w-full" style={{ height: box.height }}>
    <svg width={W} height={H} ref={svg} viewBox={`0 0 ${W} ${H}`} className="block font-sans" role="img"
         aria-label={`${copy.groupingLabel}s by benefits against their return target and by AI spend`}>
      <rect x={padL} y={padT} width={W - padL - padR} height={H - padT - padB} rx={8} fill={SERIES.plan} opacity={0.05} />
      <rect x={midX} y={midY} width={W - padR - midX} height={H - padB - midY} fill={Q.review.color} opacity={0.07}
            data-quadrant-shade="review" />
      <line x1={padL} x2={W - padR} y1={midY} y2={midY} stroke={SERIES.plan} strokeWidth={1.5} strokeDasharray="5 4" />
      <line x1={midX} x2={midX} y1={padT} y2={H - padB} stroke={SERIES.plan} strokeWidth={1} strokeDasharray="2 4" />
      {QUADRANTS.map((q) => (
        // the names sit at the top of their quadrant: the lower ones just under the target line, clear of the
        // low returns at the bottom
        <text key={q.id} data-quadrant={q.id} x={q.right ? W - padR - 10 : padL + 10} y={q.top ? padT + 18 : midY + 18}
              textAnchor={q.right ? "end" : "start"} fontSize={11} fontFamily="inherit" letterSpacing="0.04em"
              fontWeight={q.id === "review" ? 600 : 500} fill={q.id === "review" ? q.color : CHART_COLORS.axis}
              style={HALO}>
          {q.title.toUpperCase()}
        </text>
      ))}
      {yTicks.map((v) => (
        <text key={v} x={padL - 8} y={y(v) + 4} textAnchor="end" {...text}
              {...(Math.abs(v - 1) < 1e-9 ? { fontWeight: 600, fill: SERIES.plan } : {})}>
          {Math.abs(v - 1) < 1e-9 ? (targets ? "100% target" : "Break-even") : fmtShare({ value: v })}
        </text>
      ))}
      {!yTicks.some((v) => Math.abs(v - 1) < 1e-9) && (
        <text x={padL - 8} y={midY + 4} textAnchor="end" {...text} fontWeight={600} fill={SERIES.plan}>
          {targets ? "100% target" : "Break-even"}
        </text>
      )}
      {xTicks.filter((v) => Math.abs(x(v) - midX) > medianLabel.length * 3.3 + 26).map((v) => (
        <text key={v} x={x(v)} y={H - padB + 16} {...text}
              textAnchor={v === 0 ? "start" : v >= xMax - 1e-9 ? "end" : "middle"}>{fmtUsd(v)}</text>
      ))}
      <text x={midX} y={H - padB + 16} textAnchor="middle" {...text} fontWeight={600} fill={SERIES.plan}>
        {medianLabel}
      </text>
      <text x={padL + (W - padL - padR) / 2} y={H - 6} textAnchor="middle" {...text} fill={SERIES.benefits}>
        Forecast AI spend{horizon ? `, ${horizon.toLowerCase()}` : ""} →
      </text>
      <text transform={`translate(14 ${padT + (H - padT - padB) / 2}) rotate(-90)`} textAnchor="middle" {...text}
            fill={SERIES.benefits}>
        Forecast return, % of target →
      </text>
      {pts.map((d) => {
        const ramp = d.p.phase === "ramp_up";
        const color = ramp ? SIGNAL.none : Q[d.q].color;                  // ramping up: no judgement yet
        const cx = x(d.spend), cy = y(d.a);
        const on = hover === d.p.project_code, dim = hover != null && !on;
        const label = placed.get(d.p.project_code);
        return (
          <g key={d.p.project_code} data-flags={flagsOf(d.p).map((f) => f.kind).join(" ") || undefined}
             data-phase={d.p.phase} data-in={d.q}
             opacity={dim ? 0.3 : 1} onMouseEnter={() => onPoint(d.p.project_code)} onMouseLeave={() => onPoint(null)}
             onFocus={() => onPoint(d.p.project_code)} onBlur={() => onPoint(null)} tabIndex={0}
             onClick={() => onPin(d.p.project_code)}
             onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPin(d.p.project_code); } }}
             className="cursor-pointer focus:outline-none"
             aria-label={`${d.p.project_name} (${PHASE_LABEL[d.p.phase]}): forecast ${fmtShare({ value: d.a })} of `
               + `target, ${fmtUsd(d.spend)} forecast AI spend`}>
            {/* a wider hit area than the dot, so pointing at it is easy */}
            <circle cx={cx} cy={cy} r={r + 7} fill="transparent" />
            <circle cx={cx} cy={cy} r={on ? r + 1.5 : r} fill={ramp ? SERIES.surface : color} stroke={color}
                    strokeWidth={ramp ? Math.min(2.5, r / 2.5) : 0}
                    pointerEvents="none" />
            {flagsOf(d.p).some((f) => f.kind === "modelled") && (
              // a dashed ring: its benefits are mostly modelled, not metered or attested
              <circle data-ring="modelled" cx={cx} cy={cy} r={r + 3.5} fill="none" stroke={color} strokeWidth={1}
                      strokeDasharray="2 2" pointerEvents="none" />
            )}
            {d.a > yMax && <path d={`M${cx - 4},${cy - 9} L${cx + 4},${cy - 9} L${cx},${cy - 14} Z`} fill={color} />}
            {label && (
              <text data-label={d.p.project_code} x={label.x} y={label.y} textAnchor={label.anchor}
                    fontSize={11} fontFamily="inherit"
                    fontWeight={on ? 600 : 400} fill={SERIES.benefits} style={HALO}>{d.p.project_name}</text>
            )}
          </g>
        );
      })}
    </svg>
    </div>
  );
}

/** The projects by quadrant, in the order to look at them: each quadrant's count and forecast spend, its largest
 *  LIST_ROWS projects, and the rest behind "Show all". */
function WhereToLook({ pts, hover, onHover, onPick, targets, noun, building, early, unplaced }: {
  pts: Point[]; hover: string | null; onHover: (code: string | null) => void;
  /** a click on a row keeps its figures in place of the list */
  onPick?: (code: string) => void; targets: boolean; noun: string;
  building: AiRoiPortfolioProject[]; early: AiRoiPortfolioProject[]; unplaced: AiRoiPortfolioProject[];
}) {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const toggle = (id: string) => setOpen((s) => {
    const next = new Set(s);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });
  const more = (id: string, n: number) => n > LIST_ROWS && (
    <button type="button" data-more={id} aria-expanded={open.has(id)} onClick={() => toggle(id)}
            className="mt-1 px-1.5 text-xs text-fg-muted underline-offset-2 hover:underline">
      {open.has(id) ? "Show fewer" : `Show all ${n}`}
    </button>
  );
  const plural = (n: number) => `${n} ${noun}${n === 1 ? "" : "s"}`;
  const ramping = pts.filter((d) => d.p.phase === "ramp_up");
  const row = (d: Point) => (
    <li key={d.p.project_code} data-look={d.p.project_code}
        onMouseEnter={() => onHover(d.p.project_code)} onMouseLeave={() => onHover(null)}
        className={`rounded px-1.5 py-0.5 text-sm ${hover === d.p.project_code ? "bg-black/[0.05]" : ""}`}>
      <div className="flex items-baseline justify-between gap-3">
        {onPick ? (
          <button type="button" className="truncate text-left text-fg underline-offset-2 hover:underline"
                  onClick={() => { onHover(null); onPick(d.p.project_code); }}>{d.p.project_name}</button>
        ) : <span className="truncate text-fg">{d.p.project_name}</span>}
        <span className="shrink-0 num text-xs text-fg-muted">
          {fmtShare({ value: d.a })} of {targets ? "target" : "break-even"} · {fmtUsdTable(d.spend)}
        </span>
      </div>
      <FlagChips flags={flagsOf(d.p)} />
    </li>
  );
  // a section of projects without a place in a quadrant: its reason, and the same flags
  const apart = (id: string, title: string, hint: string, list: AiRoiPortfolioProject[]) => list.length > 0 && (
    <section data-list={id} className="px-3">
      <div className="flex items-baseline justify-between gap-2">
        <span className="inline-flex items-center gap-2 text-sm font-medium text-fg">
          <span className="inline-block h-2.5 w-2.5 rounded-full ring-1 ring-inset ring-fg/30" aria-hidden="true" />
          {title}
        </span>
        <span className="num text-xs text-fg-muted" data-summary={id}>{plural(list.length)}</span>
      </div>
      <p className="pl-[18px] text-[11px] text-fg-subtle">{hint}</p>
      <ul className="mt-1.5 space-y-0.5">
        {(open.has(id) ? list : list.slice(0, LIST_ROWS)).map((p) => (
          <li key={p.project_code} data-look={p.project_code} className="px-1.5 py-0.5 text-sm">
            <div className="flex items-baseline justify-between gap-3">
              <span className="truncate text-fg">{p.project_name}</span>
              <span className="shrink-0 num text-xs text-fg-muted">{fmtUsdTable(p.ai_spend)}</span>
            </div>
            {id === "build" ? <p className="text-[11px] text-fg-subtle" data-reason="">{p.reason}</p>
              : <FlagChips flags={flagsOf(p)} />}
          </li>
        ))}
      </ul>
      {more(id, list.length)}
    </section>
  );
  return (
    <div className="space-y-3 xl:max-h-[576px] xl:overflow-y-auto" data-testid="ai-roi-where-to-look">
      <h4 className="text-[11px] uppercase tracking-wide text-fg-subtle">Where to look</h4>
      {QUADRANTS.map((q, k) => {
        const rows = pts.filter((d) => d.q === q.id && d.p.phase !== "ramp_up").sort((a, b) => b.spend - a.spend);
        const shown = open.has(q.id) ? rows : rows.slice(0, LIST_ROWS);
        const total = rows.reduce((s, d) => s + d.spend, 0);
        return (
          <section key={q.id} data-list={q.id}
                   className={k === 0 ? "rounded-lg bg-black/[0.03] p-3 ring-1 ring-line" : "px-3"}>
            <div className="flex items-baseline justify-between gap-2">
              <span className="inline-flex items-center gap-2 text-sm font-medium text-fg">
                <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: q.color }} aria-hidden="true" />
                {q.title}
              </span>
              <span className="num text-xs text-fg-muted" data-summary={q.id}>
                {rows.length ? `${plural(rows.length)} · ${fmtUsdTable(total)} forecast AI spend` : "None"}
              </span>
            </div>
            <p className="pl-[18px] text-[11px] text-fg-subtle">{q.hint}</p>
            {shown.length > 0 && (
              <ul className="mt-1.5 space-y-0.5">
                {shown.map(row)}
              </ul>
            )}
            {more(q.id, rows.length)}
          </section>
        );
      })}
      {ramping.length > 0 && (
        <section data-list="ramping" className="px-3">
          <div className="flex items-baseline justify-between gap-2">
            <span className="inline-flex items-center gap-2 text-sm font-medium text-fg">
              <span className="inline-block h-2.5 w-2.5 rounded-full ring-2 ring-inset" style={{ boxShadow: `inset 0 0 0 2px ${SIGNAL.none}` }}
                    aria-hidden="true" />
              Ramping up
            </span>
            <span className="num text-xs text-fg-muted" data-summary="ramping">{plural(ramping.length)}</span>
          </div>
          <p className="pl-[18px] text-[11px] text-fg-subtle">Hollow grey on the chart: the target is for a project at full benefits</p>
          <ul className="mt-1.5 space-y-0.5">
            {(open.has("ramping") ? ramping : ramping.slice(0, LIST_ROWS)).map(row)}
          </ul>
          {more("ramping", ramping.length)}
        </section>
      )}
      {apart("early", "Too early to judge", "Live, but without the history to forecast from", early)}
      {apart("unplaced", "No forecast yet", "Live, but its forecast return or spend is n/a", unplaced)}
      {apart("build", "In build", "No return expected yet", building)}
    </div>
  );
}
