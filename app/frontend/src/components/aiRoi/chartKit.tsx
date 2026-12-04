/** Small SVG helpers shared by the AI ROI charts: scales, month ticks, paths split at the close, the month pop-up. */
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { CHART_COLORS } from "../../lib/chartPalette";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function shortMonth(period: string): string {
  const [y, m] = period.split("-");
  return `${MONTHS[Number(m) - 1] ?? m} ’${y.slice(-2)}`;
}

export interface Frame {
  W: number; H: number; padL: number; padR: number; padT: number; padB: number;
  x: (i: number) => number;
  y: (v: number) => number;
  min: number; max: number;
}

/** A round tick step (1, 2, 2.5 or 5 × 10^k) splitting ``range`` into about ``n`` parts. */
export function niceStep(range: number, n = 4): number {
  const raw = Math.max(range, 1) / n;
  const mag = 10 ** Math.floor(Math.log10(raw));
  return ([1, 2, 2.5, 5, 10].find((m) => m * mag >= raw) ?? 10) * mag;
}

/** A chart drawn 1:1 in its card: the measured width and a fixed height, so a viewBox unit is a CSS pixel
 *  and axis text keeps the app's size however wide the card is (as main's useChartSize charts).
 *
 *  ``ref`` is a callback: the charts drop their plot when a selection has too little data, and the plot that
 *  comes back is a new element, which must be measured again (an observer set up once would keep the old
 *  width, and the chart would overflow its card). */
export function useChartBox(height: number, fallbackWidth = 900) {
  const [el, setEl] = useState<HTMLDivElement | null>(null);
  const [width, setWidth] = useState(fallbackWidth);
  useEffect(() => {
    if (!el) return;
    const measure = (w: number) => { if (w >= 1) setWidth(Math.round(w)); };
    measure(el.getBoundingClientRect().width);
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((entries) => measure(entries[0]?.contentRect.width ?? 0));
    ro.observe(el);
    return () => ro.disconnect();
  }, [el]);
  return { ref: setEl, width, height };
}

/** ``inset`` keeps the first and last bars of a bar chart clear of the axis labels and the edge. */
export function frame(n: number, values: number[], W = 900, H = 300, inset = 0): Frame {
  const padL = 64 + inset, padR = 24 + inset, padT = 14, padB = 30;
  const step = niceStep(Math.max(...values, 1) - Math.min(...values, 0));
  const max = Math.ceil(Math.max(...values, 1) / step) * step;
  const min = Math.floor(Math.min(...values, 0) / step) * step;
  const x = (i: number) => padL + (n <= 1 ? 0.5 : i / (n - 1)) * (W - padL - padR);
  const y = (v: number) => padT + (1 - (v - min) / (max - min || 1)) * (H - padT - padB);
  return { W, H, padL, padR, padT, padB, x, y, min, max };
}

export function linePath(values: number[], f: Frame, from = 0, to = values.length - 1): string {
  const pts: string[] = [];
  for (let i = from; i <= to; i++) pts.push(`${pts.length ? "L" : "M"}${f.x(i).toFixed(1)},${f.y(values[i]).toFixed(1)}`);
  return pts.join(" ");
}

/** Area between ``lower`` and ``upper`` over [from, to]. */
export function bandPath(lower: number[], upper: number[], f: Frame, from: number, to: number): string {
  if (to < from) return "";
  const top: string[] = [];
  const bottom: string[] = [];
  for (let i = from; i <= to; i++) top.push(`${f.x(i).toFixed(1)},${f.y(upper[i]).toFixed(1)}`);
  for (let i = to; i >= from; i--) bottom.push(`${f.x(i).toFixed(1)},${f.y(lower[i]).toFixed(1)}`);
  return `M${top.join(" L")} L${bottom.join(" L")} Z`;
}

const compactUsd = (v: number) => new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", notation: "compact", maximumFractionDigits: 1,
}).format(v);

/** Y grid with money ticks and month ticks along x (every ``step``-th month). */
export function Axes({ f, periods }: { f: Frame; periods: string[] }) {
  const step = niceStep(f.max - f.min);
  const ticks: number[] = [];
  for (let v = f.min; v <= f.max + step / 2; v += step) ticks.push(v);
  // as many month labels as fit (about one per 72px of plot, at most 12), so a narrow card doesn't crowd them
  const fit = Math.max(2, Math.min(12, Math.floor((f.W - 64 - 24) / 72)));
  const every = Math.max(1, Math.ceil(periods.length / fit));
  const text = { fontFamily: "inherit", fontSize: 11, fill: CHART_COLORS.axis } as const;
  return (
    <g>
      {ticks.map((v) => (
        <g key={v}>
          <line x1={64} x2={f.W - 24} y1={f.y(v)} y2={f.y(v)} stroke={CHART_COLORS.grid} />
          <text x={56} y={f.y(v) + 4} textAnchor="end" {...text}>{compactUsd(v)}</text>
        </g>
      ))}
      {/* the last month always shows; a regular tick closer to it than a full step would collide with it */}
      {periods.map((p, i) => ((i % every === 0 && periods.length - 1 - i >= every) || i === periods.length - 1) && (
        <text key={p} x={f.x(i)} y={f.H - 8} {...text}
              textAnchor={i === 0 ? "start" : i === periods.length - 1 ? "end" : "middle"}>{shortMonth(p)}</text>
      ))}
    </g>
  );
}

/** A vertical marker (the close, or the breakeven month). */
export function Marker({ f, i, label, color = CHART_COLORS.ink, dashed = true, row = 0 }: {
  f: Frame; i: number; label: string; color?: string; dashed?: boolean;
  /** 1: put the label a line lower, for a second marker close to the first */
  row?: number;
}) {
  return (
    <g>
      <line x1={f.x(i)} x2={f.x(i)} y1={f.padT} y2={f.H - f.padB} stroke={color}
            strokeDasharray={dashed ? "3 3" : undefined} />
      {/* the label sits right of the line, or left of it at the right edge (the month in close is often last) */}
      <text x={f.x(i) + (f.x(i) + 8 + label.length * 6.5 > f.W ? -4 : 4)} y={f.padT + 10 + row * 13} fontSize={11}
            fontFamily="inherit" fill={color} textAnchor={f.x(i) + 8 + label.length * 6.5 > f.W ? "end" : "start"}>
        {label}
      </text>
    </g>
  );
}

export function Legend({ items }: {
  items: { label: string; color: string; dashed?: boolean; area?: boolean; dot?: boolean; triangle?: boolean }[];
}) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-fg-muted">
      {items.map((it) => (
        <span key={it.label} className="inline-flex items-center gap-1.5">
          <svg width="18" height="10" aria-hidden="true">
            {it.triangle ? <path d="M9,0.5 L13.5,9 L4.5,9 Z" fill={it.color} />
              : it.dot ? <circle cx="9" cy="5" r="3" fill={it.color} /> : it.area
              ? <rect width="18" height="10" fill={it.color} opacity={0.5} />
              : <line x1="0" x2="18" y1="5" y2="5" stroke={it.color} strokeWidth={2}
                      strokeDasharray={it.dashed ? "4 3" : undefined} />}
          </svg>
          {it.label}
        </span>
      ))}
    </div>
  );
}

/** One month's stacked bar: positive parts up from zero, negative parts (credits) down from it. */
export function StackedBar({ f, i, parts, colors, width, faded = false }: {
  f: Frame; i: number; parts: number[]; colors: string[]; width: number; faded?: boolean;
}) {
  let up = 0, down = 0;
  return (
    <>
      {parts.map((v, k) => {
        if (!v) return null;
        const from = v > 0 ? up : down;
        const to = from + v;
        if (v > 0) up = to; else down = to;
        const y = f.y(Math.max(from, to));
        return <rect key={k} x={f.x(i) - width / 2} y={y} width={width} height={Math.abs(f.y(from) - f.y(to))}
                     fill={colors[k]} opacity={faded ? 0.45 : 0.85} />;
      })}
    </>
  );
}

/** A judgement marker with a shape as well as a colour: a triangle for "bad", a dot for "warn". */
export function SignalMark({ x, y, tone, color }: { x: number; y: number; tone: "bad" | "warn"; color: string }) {
  return tone === "bad"
    ? <path d={`M${x},${y - 5} L${x + 5},${y + 4} L${x - 5},${y + 4} Z`} fill={color} data-tone={tone} />
    : <circle cx={x} cy={y} r={3.5} fill={color} data-tone={tone} />;
}

/** The last final month: the one before the month in close (its claims are still being approved, its accruals
 *  provisional), else the last actual one. Later months are estimates, drawn dashed or hatched. */
export function finalIndex(periods: string[], closePeriod: string | undefined, lastActual: number): number {
  const close = closePeriod ? periods.indexOf(closePeriod) : -1;
  return close >= 0 && close <= lastActual ? close - 1 : lastActual;
}

/** One row of a month's pop-up: a swatch, a label and the exact figure. */
export interface TipRow {
  label: string;
  value: string;
  color?: string;
  dashed?: boolean;
  strong?: boolean;
  tone?: string;            // a text class for a judged figure (TONE_TEXT)
}

/** Which month's pop-up is open: hovered or focused, or pinned by a click (Escape or a second click closes it). */
export function useMonthTip() {
  const [hover, setHover] = useState<number | null>(null);
  const [pinned, setPinned] = useState<number | null>(null);
  const box = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (pinned == null) return;
    const onKey = (e: globalThis.KeyboardEvent) => { if (e.key === "Escape") setPinned(null); };
    const onDown = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setPinned(null); };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => { document.removeEventListener("keydown", onKey); document.removeEventListener("mousedown", onDown); };
  }, [pinned]);
  const active = pinned ?? hover;
  const bind = (i: number) => ({
    onMouseEnter: () => setHover(i),
    onMouseLeave: () => setHover((h) => (h === i ? null : h)),
    onFocus: () => setHover(i),
    onBlur: () => setHover((h) => (h === i ? null : h)),
    onClick: () => setPinned((p) => (p === i ? null : i)),
    onKeyDown: (e: KeyboardEvent) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setPinned((p) => (p === i ? null : i)); }
    },
  });
  return { active, pinned, bind, box, close: () => { setPinned(null); setHover(null); } };
}

/** A transparent hit area over each month's column (hover, focus or click opens its pop-up), and a light band
 *  behind the active one. */
export function MonthHits({ f, periods, tip, label }: {
  f: Frame; periods: string[]; tip: ReturnType<typeof useMonthTip>; label: (i: number) => string;
}) {
  const slot = periods.length > 1 ? f.x(1) - f.x(0) : f.W - f.padL - f.padR;
  return (
    <g data-testid="ai-roi-month-hits">
      {tip.active != null && (
        <rect x={f.x(tip.active) - slot / 2} y={f.padT} width={slot} height={f.H - f.padT - f.padB}
              fill={CHART_COLORS.axis} opacity={0.08} pointerEvents="none" />
      )}
      {periods.map((p, i) => (
        <rect key={p} x={f.x(i) - slot / 2} y={f.padT} width={slot} height={f.H - f.padT - f.padB} fill="transparent"
              tabIndex={0} role="button" aria-label={label(i)} aria-pressed={tip.pinned === i} data-month={p}
              className="cursor-pointer focus:outline-none" {...tip.bind(i)} />
      ))}
    </g>
  );
}

/** The month's pop-up: exact figures and their split, beside the column (on its left past the middle). */
export function MonthTip({ f, i, title, note, rows, pinned, onClose }: {
  f: Frame; i: number; title: string; note?: ReactNode; rows: TipRow[]; pinned: boolean; onClose: () => void;
}) {
  const right = f.x(i) > f.W * 0.55;
  return (
    <div role="status" data-testid="ai-roi-month-tip" data-month-tip={i}
         className="pointer-events-auto absolute z-20 w-60 rounded-xl bg-ink-800 p-3 text-xs shadow-depth ring-1 ring-line"
         style={{ top: f.padT, ...(right ? { right: f.W - f.x(i) + 14 } : { left: f.x(i) + 14 }) }}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="font-medium text-fg">{title}</span>
        {pinned && <button type="button" onClick={onClose} aria-label="Close" className="text-fg-subtle hover:text-fg">×</button>}
      </div>
      {note && <p className="mt-0.5 text-[11px] text-fg-subtle">{note}</p>}
      <dl className="mt-2 space-y-1">
        {rows.map((r) => (
          <div key={r.label} className={`flex items-center justify-between gap-3 ${r.strong ? "border-t border-line pt-1 text-fg" : "text-fg-muted"}`}>
            <dt className="inline-flex items-center gap-1.5">
              {r.color && (
                <svg width="10" height="10" aria-hidden="true">
                  {r.dashed ? <line x1="0" x2="10" y1="5" y2="5" stroke={r.color} strokeWidth={2} strokeDasharray="3 2" />
                    : <rect width="10" height="10" rx="2" fill={r.color} />}
                </svg>
              )}
              {r.label}
            </dt>
            <dd className={`num ${r.tone ?? ""}`}>{r.value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
