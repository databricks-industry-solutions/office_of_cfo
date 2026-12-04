/** AI ROI v2: formatting of the API's values, and the module selection in the URL hash. */
import {
  type AiRoiCompare, type AiRoiNa, type AiRoiOptions, type AiRoiScopeType, type AiRoiSelection,
  type AiRoiStatus, type AiRoiTone, type AiRoiValue, type AiRoiWindow,
} from "../api";
import { monthLabel, monthsBetween, shiftPeriod } from "./demoCalendar";
import { naReason } from "./aiRoiTerms";

const MINUS = "−";

// --- values ------------------------------------------------------------------------------------
/** An n/a reason's short label and sentence, from the registry (``explain.NA_REASONS``). */
export function naLabel(reason: AiRoiNa): string {
  return naReason(reason)?.label ?? "n/a";
}

export function naTitle(reason: AiRoiNa): string {
  return naReason(reason)?.title ?? "Not available for this selection.";
}

/** A ratio as a signed whole percentage: 2.09 -> "+209%", -0.124 -> "−12%". */
export function fmtRatio(v: AiRoiValue): string {
  if (v.value == null) return "n/a";
  const pct = Math.round(v.value * 100);
  if (pct === 0) return "0%";
  return `${pct > 0 ? "+" : MINUS}${Math.abs(pct)}%`;
}

/** A return target: as a ratio, but a target of zero (corporate's) reads as what it asks: "break-even". */
export function fmtTarget(v: AiRoiValue): string {
  return v.value != null && Math.round(v.value * 100) === 0 ? "break-even" : fmtRatio(v);
}

/** A share (coverage, PT share, % of revenue): unsigned, with decimals under 1%. */
export function fmtShare(v: AiRoiValue): string {
  if (v.value == null) return "n/a";
  const pct = v.value * 100;
  if (pct !== 0 && Math.abs(pct) < 0.005) return pct > 0 ? "<0.01%" : `${MINUS}<0.01%`;
  if (pct >= 99.5 && pct < 100) return "99.9%";                       // "100%" would claim full coverage
  const text = Math.abs(pct) < 1 && pct !== 0 ? pct.toFixed(2) : String(Math.round(pct));
  return `${text.replace("-", MINUS)}%`;
}

/** Compact money: "$1.2M", "$404K", "$9.5K", "$750"; "—" for none. Thousands always in $K, so a sentence and the
 *  tile or table beside it read the same figure the same way (the engine's ``explain.fmt_usd`` writes the same). */
export function fmtUsd(v: number | null | undefined): string {
  if (v == null) return "—";
  const a = Math.abs(v), s = v < 0 ? MINUS : "";
  if (a >= 999_500) return `${s}$${(a / 1_000_000).toFixed(1)}M`;    // rounds to $1000K: show $1.0M
  if (a >= 9_950) return `${s}$${Math.round(a / 1_000)}K`;           // rounds to $10.0K: show $10K
  if (a >= 999.5) return `${s}$${(a / 1_000).toFixed(1)}K`;          // rounds to $1,000: show $1.0K
  return `${s}$${Math.round(a)}`;
}

/** Money in a table column: one unit throughout ($K, or $M from a million), so figures line up. */
/** Whole dollars, for a single claim finance is reviewing (the checks quote the same figures). */
export function fmtUsdExact(v: number | null | undefined): string {
  if (v == null) return "—";
  return `${v < 0 ? MINUS : ""}$${Math.round(Math.abs(v)).toLocaleString("en-US")}`;
}

export function fmtUsdTable(v: number | null | undefined): string {
  if (v == null) return "—";
  const a = Math.abs(v);
  const sign = v < 0 ? MINUS : "";
  if (a >= 999_500) return `${sign}$${(a / 1e6).toFixed(2)}M`;
  if (a < 0.5) return "$0";
  if (a < 50) return `${sign}$${Math.round(a)}`;                    // "$0.0K" would read as nothing
  return `${sign}$${(a / 1e3).toFixed(a < 99_950 ? 1 : 0)}K`;
}

/** A change in money: "+$404K (+271%)"; no percentage when the base is zero or negative. */
export function fmtMoneyChange(cur: number | null | undefined, base: number | null | undefined): string {
  if (cur == null || base == null) return "n/a";
  const d = cur - base;
  if (Math.abs(d) < 0.5) return "no change";
  const head = `${d > 0 ? "+" : ""}${fmtUsd(d)}`;
  if (base <= 0) return head;
  const pct = Math.round((d / base) * 100);
  return `${head} (${pct > 0 ? "+" : pct < 0 ? MINUS : ""}${Math.abs(pct)}%)`;
}

/** A change in a ratio, in percentage points: 2.18 vs 2.22 -> "−4 pts". */
export function fmtPointsChange(cur: AiRoiValue, base: AiRoiValue): string {
  if (cur.value == null || base.value == null) return "n/a";
  const pts = Math.round((cur.value - base.value) * 100);
  return pts === 0 ? "0 pts" : `${pts > 0 ? "+" : MINUS}${Math.abs(pts)} pts`;
}

export const PHASE_LABEL: Record<"build" | "ramp_up" | "run", string> = {
  build: "Build", ramp_up: "Ramp-up", run: "Run",
};

export interface ValueDisplay {
  text: string;
  tone: "normal" | "na" | "low_base";
  label?: string;             // the short n/a reason, shown next to "n/a"
  title?: string;             // the tooltip
}

/** How to render a gated value: n/a always with its reason, low base greyed. */
export function ratioDisplay(v: AiRoiValue, fmt: (v: AiRoiValue) => string = fmtRatio): ValueDisplay {
  if (v.value == null) {
    const reason = v.na ?? "no_data";
    return { text: "n/a", tone: "na", label: naLabel(reason), title: naTitle(reason) };
  }
  if (v.low_base) {
    return { text: fmt(v), tone: "low_base",
      title: "Small base: this selection's token spend is under 1% of the programme's, so the ratio swings." };
  }
  return { text: fmt(v), tone: "normal" };
}

export const STATUS_LABEL: Record<AiRoiStatus, string> = {
  on_track: "On track", watch: "Watch", at_risk: "At risk", insufficient_data: "Insufficient data",
};

export const WINDOW_LABEL: Record<AiRoiWindow, string> = {
  mtd: "MTD", pm: "Last month", qtd: "QTD", ytd: "YTD", py: "Last year", t12m: "Trailing 12 months",
  fy: "Full year (forecast)", custom: "Custom range",
};

export const COMPARE_LABEL: Record<AiRoiCompare, string> = {
  prior: "Prior period", prior_year: "Prior year", budget: "Budget",
};

// --- months ------------------------------------------------------------------------------------
function ym(p: string): [number, number] {
  return [Number(p.slice(0, 4)), Number(p.slice(5, 7))];
}

function contiguous(months: string[]): boolean {
  return months.every((m, i) => {
    if (i === 0) return true;
    const [y0, m0] = ym(months[i - 1]);
    const [y1, m1] = ym(m);
    return y1 * 12 + m1 === y0 * 12 + m0 + 1;
  });
}

/** The months a window covers: "Jun 2026", "Q2 2026", "Jan–Apr 2026", "FY 2025", "Jul 2025 – Jun 2026". */
export function monthsLabel(months: string[]): string {
  if (!months.length) return "";
  const sorted = [...months].sort();
  const first = sorted[0];
  const last = sorted[sorted.length - 1];
  if (sorted.length === 1) return monthLabel(first);
  const [y0, m0] = ym(first);
  const [y1, m1] = ym(last);
  if (contiguous(sorted) && y0 === y1) {
    if (m0 === 1 && m1 === 12) return `FY ${y0}`;
    if (sorted.length === 3 && (m0 - 1) % 3 === 0) return `Q${(m0 - 1) / 3 + 1} ${y0}`;
    return `${monthLabel(first).slice(0, 3)}–${monthLabel(last)}`;
  }
  return `${monthLabel(first)} – ${monthLabel(last)}`;
}

/** "vs Q2 2026": names the actual months, since "prior" and "prior year" can coincide. */
export function compareLabel(compare: AiRoiCompare, months: string[]): string {
  if (compare === "budget") return "vs budget";
  const label = monthsLabel(months);
  return label ? `vs ${label}` : "";
}

/** A comparison reaching before the first month with data. */
export function missingNote(missing: { actual: string[]; compare: string[] }, firstPeriod: string | null):
  string | null {
  if (!missing.compare.length && !missing.actual.length) return null;
  return firstPeriod ? `No data before ${monthLabel(firstPeriod)}` : "No data for the comparison";
}

// --- selection ↔ hash ----------------------------------------------------------------------------
export const DEFAULT_SELECTION: AiRoiSelection = {
  scope_type: "consolidated", scope_id: "ALL", project: "all", window: "ytd", compare: "prior_year",
};

const SCOPE_TYPES: AiRoiScopeType[] = ["consolidated", "region", "legal_entity", "business_unit", "business_line"];
const WINDOWS: AiRoiWindow[] = ["mtd", "pm", "qtd", "ytd", "py", "t12m", "fy", "custom"];
const COMPARES: AiRoiCompare[] = ["prior", "prior_year", "budget"];
/** Windows whose "prior" is the year before: only "prior year" is offered for them. */
export const YEAR_WINDOWS: AiRoiWindow[] = ["ytd", "py", "t12m", "fy"];
const ID_RE = /^[\p{L}\p{N} _&.,'()/-]{1,128}$/u;
const MONTH_RE = /^\d{4}-(0[1-9]|1[0-2])$/;
const SELECTION_KEYS = ["scope_type", "scope_id", "project", "window", "compare", "from", "to"] as const;

function pick<T extends string>(value: string | null, allowed: T[], fallback: T): T {
  return value && (allowed as string[]).includes(value) ? (value as T) : fallback;
}

/** The selection held in the hash query; anything invalid falls back to its default. */
export function selectionFromQuery(query: string): AiRoiSelection {
  const q = new URLSearchParams(query);
  const d = DEFAULT_SELECTION;
  let scope_type = pick(q.get("scope_type"), SCOPE_TYPES, d.scope_type);
  let scope_id = (q.get("scope_id") ?? "").trim();
  if (scope_type === "consolidated" || !ID_RE.test(scope_id)) {
    scope_type = d.scope_type;
    scope_id = d.scope_id;
  }
  const project = (q.get("project") ?? "").trim();
  let window = pick(q.get("window"), WINDOWS, d.window);
  const [start, end] = [q.get("from") ?? "", q.get("to") ?? ""];
  const range = window === "custom" && MONTH_RE.test(start) && MONTH_RE.test(end) && start <= end;
  if (window === "custom" && !range) window = d.window;                  // a custom window needs its months
  let compare = pick(q.get("compare"), COMPARES, d.compare);
  if (compare === "prior" && YEAR_WINDOWS.includes(window)) compare = "prior_year";   // the same months
  return { scope_type, scope_id, project: ID_RE.test(project) ? project : d.project, window, compare,
           ...(range ? { start, end } : {}) };
}

/** The selection written into ``base`` (other keys kept), leaving defaults out. */
export function selectionToQuery(sel: AiRoiSelection, base = ""): string {
  const q = new URLSearchParams(base);
  for (const k of SELECTION_KEYS) q.delete(k);
  if (sel.scope_type !== "consolidated") {
    q.set("scope_type", sel.scope_type);
    q.set("scope_id", sel.scope_id);
  }
  if (sel.project !== DEFAULT_SELECTION.project) q.set("project", sel.project);
  if (sel.window !== DEFAULT_SELECTION.window) q.set("window", sel.window);
  if (sel.compare !== DEFAULT_SELECTION.compare) q.set("compare", sel.compare);
  if (sel.window === "custom" && sel.start && sel.end) {
    q.set("from", sel.start);
    q.set("to", sel.end);
  }
  return q.toString();
}

/** The selection with ids this industry doesn't have reset (a deep link from another industry). */
export function validSelection(sel: AiRoiSelection, options: AiRoiOptions): AiRoiSelection {
  const ids: Record<AiRoiScopeType, Set<string>> = {
    consolidated: new Set(["ALL"]),
    region: new Set(options.regions.map((r) => r.region)),
    legal_entity: new Set(options.regions.flatMap((r) => r.legal_entities.map((l) => l.legal_entity_id))),
    business_unit: new Set(options.regions.flatMap((r) => r.legal_entities.flatMap(
      (l) => l.business_units.map((b) => b.business_unit_id)))),
    business_line: new Set(options.business_lines),
  };
  const projects = new Set(["all", "none", ...options.projects.map((p) => p.project_code)]);
  const scopeOk = ids[sel.scope_type].has(sel.scope_id);
  return {
    ...sel,
    scope_type: scopeOk ? sel.scope_type : DEFAULT_SELECTION.scope_type,
    scope_id: scopeOk ? sel.scope_id : DEFAULT_SELECTION.scope_id,
    project: projects.has(sel.project) ? sel.project : DEFAULT_SELECTION.project,
    ...validRange(sel, options),
  };
}

/** The API's longest custom window. */
export const MAX_RANGE_MONTHS = 36;

/** A custom range kept within the months with data and the longest window (the API rejects anything else). */
function validRange(sel: AiRoiSelection, options: AiRoiOptions): Partial<AiRoiSelection> {
  if (sel.window !== "custom" || !sel.start || !sel.end) return {};
  const lo = options.first_period ?? sel.start;
  const hi = lastClosed(options);
  const clamp = (m: string) => (m > hi ? hi : m < lo ? lo : m);
  const end = clamp(sel.end);
  let start = clamp(sel.start);
  if (start <= end && monthsBetween(start, end) >= MAX_RANGE_MONTHS) start = shiftPeriod(end, 1 - MAX_RANGE_MONTHS);
  if (start > end) return { window: DEFAULT_SELECTION.window, compare: DEFAULT_SELECTION.compare, start: undefined,
                            end: undefined };
  return { start, end };
}

/** The last month a headline window can end in: the last closed month (the month in close is in the charts only). */
export function lastClosed(options: Pick<AiRoiOptions, "close_period" | "last_closed">): string {
  return options.last_closed ?? options.close_period;
}

/** The global period, kept within the module's months (the API rejects anything outside). */
export function effectivePeriod(globalPeriod: string, options: AiRoiOptions): string {
  const hi = lastClosed(options);
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(globalPeriod)) return hi;
  if (globalPeriod > hi) return hi;
  if (options.first_period && globalPeriod < options.first_period) return options.first_period;
  return globalPeriod;
}

// --- tones: the server judges (``ai_roi_engine/tones.py``); these are their colours ------------------------
export type Tone = AiRoiTone;
export const TONE_TEXT: Record<Tone, string> = {
  good: "text-signal-good", warn: "text-signal-warn", bad: "text-signal-bad", neutral: "",
};
export const TONE_BG: Record<Tone, string> = {
  good: "bg-signal-good", warn: "bg-signal-warn", bad: "bg-signal-bad", neutral: "bg-[#94A3B8]",   // SIGNAL.none
};
/** The hash query to land on an AI ROI tab with: the module selection travels between its tabs and comes back
 *  when the CFO returns from another module; the tab's own keys (e.g. ``by``) stay with their tab. */
export function aiRoiTabQuery(toIsAiRoi: boolean, fromQuery: string, fromIsAiRoi: boolean, lastAiRoiQuery: string,
  query: string | undefined): string {
  if (query !== undefined) return query;
  if (!toIsAiRoi) return "";
  const source = fromIsAiRoi ? fromQuery : lastAiRoiQuery;
  return selectionToQuery(selectionFromQuery(source));
}
