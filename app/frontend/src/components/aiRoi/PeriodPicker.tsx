import { CalendarDays, ChevronDown, ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { AiRoiCompare, AiRoiOptions, AiRoiSelection, AiRoiWindow } from "../../api";
import { MAX_RANGE_MONTHS, YEAR_WINDOWS, lastClosed, monthsLabel } from "../../lib/aiRoiFormat";
import { monthsBetween, shiftPeriod } from "../../lib/demoCalendar";
import { Select, type SelectOption } from "../ui";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** The quick picks, in finance's words; each is relative to the month the global picker is on. */
export const QUICK_PICKS: { window: Exclude<AiRoiWindow, "custom">; label: string }[] = [
  { window: "mtd", label: "This month" },
  { window: "pm", label: "Last month" },
  { window: "qtd", label: "Quarter to date" },
  { window: "ytd", label: "Year to date" },
  { window: "py", label: "Last year" },
  { window: "t12m", label: "Last 12 months" },
  { window: "fy", label: "Full year with forecast" },
];

function span(from: string, to: string): string[] {
  const out: string[] = [];
  for (let m = from; m <= to; m = shiftPeriod(m, 1)) out.push(m);
  return out;
}

/** The window's months as the API counts them (``selection.display_months``), for the label and the calendar. */
export function windowMonths(sel: AiRoiSelection, period: string): string[] {
  const y = period.slice(0, 4);
  switch (sel.window) {
    case "mtd": return [period];
    case "pm": return [shiftPeriod(period, -1)];
    case "qtd": {
      const m = Number(period.slice(5, 7));
      return span(`${y}-${String(m - ((m - 1) % 3)).padStart(2, "0")}`, period);
    }
    case "ytd": return span(`${y}-01`, period);
    case "py": return span(`${Number(y) - 1}-01`, `${Number(y) - 1}-12`);
    case "t12m": return span(shiftPeriod(period, -11), period);
    case "fy": return span(`${y}-01`, `${y}-12`);
    case "custom": return sel.start && sel.end ? span(sel.start, sel.end) : [period];
  }
}

/** "Year to date · Jan–Sep 2026", "Feb–Apr 2026" (a custom range is its months). */
export function windowLabel(sel: AiRoiSelection, period: string): string {
  const months = monthsLabel(windowMonths(sel, period));
  const pick = QUICK_PICKS.find((q) => q.window === sel.window);
  return pick ? `${pick.label} · ${months}` : months;
}

/** The comparisons a window offers: "prior" only where it differs from a year earlier. */
export function compareOptions(sel: AiRoiSelection, period: string): SelectOption[] {
  const n = windowMonths(sel, period).length;
  const prior: Partial<Record<AiRoiWindow, string>> = {
    mtd: "vs last month", pm: "vs the month before", qtd: "vs last quarter",
    custom: n === 1 ? "vs the month before" : `vs the ${n} months before`,
  };
  const year: Record<AiRoiWindow, string> = {
    mtd: "vs same month last year", pm: "vs same month last year", qtd: "vs same quarter last year",
    ytd: "vs last year", py: "vs the year before", t12m: "vs the 12 before", fy: "vs last year",
    custom: "vs a year earlier",
  };
  return [
    ...(YEAR_WINDOWS.includes(sel.window) ? [] : [{ value: "prior", label: prior[sel.window] ?? "vs prior" }]),
    { value: "prior_year", label: year[sel.window] },
    { value: "budget", label: "vs budget" },
  ];
}

/** The selection with a quick pick or a custom range, keeping a comparison the new window offers. */
export function applyWindow(sel: AiRoiSelection, window: AiRoiWindow, range?: { start: string; end: string }):
  AiRoiSelection {
  const compare: AiRoiCompare = sel.compare === "prior" && YEAR_WINDOWS.includes(window) ? "prior_year" : sel.compare;
  const { start: _s, end: _e, ...rest } = sel;
  return window === "custom" && range ? { ...rest, window, compare, ...range } : { ...rest, window, compare };
}

/** The window control: a button with the window's months, opening the quick picks and a month calendar. */
export function PeriodPicker({ sel, period, options, onChange }: {
  sel: AiRoiSelection; period: string; options: AiRoiOptions; onChange: (sel: AiRoiSelection) => void;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const selected = windowMonths(sel, period);
  const last = selected[selected.length - 1] ?? period;
  const hi = lastClosed(options);
  const first = options.first_period ?? `${hi.slice(0, 4)}-01`;
  const [year, setYear] = useState(Number(last.slice(0, 4)));
  const [anchor, setAnchor] = useState<string | null>(null);         // a range's first month, once clicked
  const [hover, setHover] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    setYear(Number(last.slice(0, 4)));
    setAnchor(null);
    const onDown = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [open]);   // eslint-disable-line react-hooks/exhaustive-deps -- reset only when it opens

  const choose = (next: AiRoiSelection) => { setOpen(false); onChange(next); };
  const click = (m: string) => {
    if (!anchor) { setAnchor(m); return; }
    const [start, end] = anchor <= m ? [anchor, m] : [m, anchor];
    choose(applyWindow(sel, "custom", { start, end }));
  };
  const tooLong = (m: string) => anchor != null && Math.abs(monthsBetween(anchor, m)) >= MAX_RANGE_MONTHS;
  const preview = anchor ? (hover && !tooLong(hover) ? span(...([anchor, hover].sort() as [string, string])) : [anchor])
    : selected;
  const minYear = Number(first.slice(0, 4)), maxYear = Number(hi.slice(0, 4));
  const item = "w-full rounded-md px-3 py-1.5 text-left text-sm focus:outline-none focus-visible:ring-2 "
    + "focus-visible:ring-fg/30";
  return (
    <div className="relative" ref={box} data-testid="ai-roi-period-picker">
      <button type="button" aria-expanded={open} aria-controls="ai-roi-period-panel" aria-label="Window"
              onClick={() => setOpen((o) => !o)} data-window={sel.window}
              className="inline-flex items-center gap-2 rounded-lg bg-ink-800 px-2.5 py-1.5 text-xs text-fg ring-1 ring-line
                         transition hover:ring-line-strong focus:outline-none focus-visible:ring-2 focus-visible:ring-fg/30">
        <CalendarDays className="h-3.5 w-3.5 text-fg-subtle" aria-hidden="true" />
        <span className="normal-case tracking-normal">{windowLabel(sel, period)}</span>
        <ChevronDown className={`h-3.5 w-3.5 text-fg-subtle transition-transform ${open ? "rotate-180" : ""}`}
                     aria-hidden="true" />
      </button>
      {open && (
        <div id="ai-roi-period-panel" role="dialog" aria-label="Choose the window"
             className="absolute left-0 z-50 mt-1 flex w-[30rem] gap-3 rounded-xl bg-ink-800 p-3 normal-case tracking-normal
                        shadow-depth ring-1 ring-line">
          <ul className="w-44 shrink-0 space-y-0.5 border-r border-line pr-3" aria-label="Quick picks">
            {QUICK_PICKS.map((q) => (
              <li key={q.window}>
                <button type="button" data-pick={q.window} onClick={() => choose(applyWindow(sel, q.window))}
                        className={`${item} ${sel.window === q.window ? "bg-ink-700 text-fg" : "text-fg-muted hover:bg-black/[0.04]"}`}>
                  {q.label}
                </button>
              </li>
            ))}
          </ul>
          <div className="min-w-0 flex-1" data-testid="ai-roi-calendar">
            <div className="flex items-center justify-between pb-2 text-sm text-fg">
              <button type="button" aria-label="Previous year" disabled={year <= minYear} onClick={() => setYear(year - 1)}
                      className="rounded p-1 text-fg-muted hover:bg-black/[0.04] disabled:opacity-30">
                <ChevronLeft className="h-4 w-4" aria-hidden="true" />
              </button>
              <span className="num font-medium">{year}</span>
              <button type="button" aria-label="Next year" disabled={year >= maxYear} onClick={() => setYear(year + 1)}
                      className="rounded p-1 text-fg-muted hover:bg-black/[0.04] disabled:opacity-30">
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
            <div className="grid grid-cols-3 gap-1" role="grid" onMouseLeave={() => setHover(null)}>
              {MONTHS.map((name, i) => {
                const m = `${year}-${String(i + 1).padStart(2, "0")}`;
                const off = m < first || m > hi || tooLong(m);
                const on = preview.includes(m);
                return (
                  <button key={m} type="button" disabled={off} data-month={m} data-in={on || undefined}
                          aria-pressed={on} onClick={() => click(m)} onMouseEnter={() => setHover(m)}
                          className={`rounded-md py-1.5 text-sm num transition disabled:cursor-not-allowed disabled:opacity-30 ${
                            on ? "bg-fg text-ink-800" : "text-fg hover:bg-black/[0.04]"}`}>
                    {name}
                  </button>
                );
              })}
            </div>
            <p className="pt-2 text-[11px] text-fg-subtle">
              {anchor ? `From ${monthsLabel([anchor])}: pick the last month (up to ${MAX_RANGE_MONTHS} months).`
                : "Pick the first and the last month of a range. Months after the close have no actuals."}
            </p>
          </div>
        </div>
      )}
    </div>
  );
}

/** The comparison, apart from the window (the Spend and Benefits tabs compare with plan whatever is chosen). */
export function CompareSelect({ sel, period, onChange }: {
  sel: AiRoiSelection; period: string; onChange: (sel: AiRoiSelection) => void;
}) {
  return (
    <Select aria-label="Comparison" size="sm" value={sel.compare} options={compareOptions(sel, period)}
            onChange={(v) => onChange({ ...sel, compare: v as AiRoiCompare })} />
  );
}
