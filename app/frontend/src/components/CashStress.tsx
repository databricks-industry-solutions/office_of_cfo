import { useEffect, useState } from "react";
import { api, fmtCompact, fmtSignedCompact, StressShock, TreasuryStress } from "../api";
import { Card, ErrorNote, Skeleton } from "./ui";
import { CHART_COLORS } from "../lib/chartPalette";
import { cn } from "../lib/cn";
import { breakingPointText, buildShocks, dayMonthYear, defaultStressDraft, StressDraft } from "../lib/thirteenWeek";

// 13-Week Cash stress: named shocks on the weekly forecast, each with its breaking
// point, plus the simulated chance of dipping below minimum cash. Read-only.

const INPUT = "rounded-md ring-1 ring-line bg-ink-800 text-fg text-xs px-2 py-1 num tabular-nums";
const pct = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${Math.round(v * 100)}%`);

// ── Base vs stressed cash ────────────────────────────────────────────────────
function StressChart({ r }: { r: TreasuryStress }) {
  const opening = r.base.closing_cash[0] - r.base.net_flow[0];
  const base = [opening, ...r.base.closing_cash];
  const hit = [opening, ...r.stressed.closing_cash];
  const min = r.min_cash ?? 0;
  const n = base.length;
  const W = 900, H = 220, padT = 12, padB = 26, padL = 56, padR = 16;
  const all = [...base, ...hit, min];
  const rawStep = (Math.max(...all) - Math.min(0, ...all)) / 4 || 1;
  const mag = 10 ** Math.floor(Math.log10(rawStep));
  const step = ([1, 2, 2.5, 5, 10].find((m) => m * mag >= rawStep) ?? 10) * mag;
  const lo = Math.floor(Math.min(0, ...all) / step) * step;
  const hi = Math.ceil(Math.max(...all) / step) * step;
  const X = (i: number) => padL + ((W - padL - padR) * i) / (n - 1);
  const Y = (v: number) => padT + (H - padT - padB) * (1 - (v - lo) / (hi - lo || 1));
  const line = (vs: number[]) => vs.map((v, i) => `${i ? "L" : "M"}${X(i).toFixed(1)},${Y(v).toFixed(1)}`).join("");
  const ticks = Array.from({ length: Math.round((hi - lo) / step) + 1 }, (_, k) => lo + k * step);
  const shocked = r.shocks.length > 0;
  return (
    <div>
      <div className="flex flex-wrap items-center gap-4 text-[11px] text-fg-muted mb-2" aria-hidden="true">
        <span className="flex items-center gap-1.5">
          <svg width="18" height="6"><line x1="0" y1="3" x2="18" y2="3" stroke={CHART_COLORS.slate} strokeWidth="2" /></svg>
          Base case
        </span>
        {shocked && (
          <span className="flex items-center gap-1.5">
            <svg width="18" height="6"><line x1="0" y1="3" x2="18" y2="3" stroke={CHART_COLORS.bad} strokeWidth="2" /></svg>
            Under stress
          </span>
        )}
        <span className="flex items-center gap-1.5">
          <svg width="18" height="6"><line x1="0" y1="3" x2="18" y2="3" stroke={CHART_COLORS.warn} strokeWidth="1.5" strokeDasharray="2 2" /></svg>
          Minimum cash
        </span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img"
           aria-label={`Weekly closing cash, base ${fmtCompact(r.base.lowest_cash)} low${shocked ? ` vs ${fmtCompact(r.stressed.lowest_cash)} under stress` : ""}, against a minimum of ${fmtCompact(min)}`}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={padL} y1={Y(t)} x2={W - padR} y2={Y(t)} stroke={CHART_COLORS.grid} strokeWidth="1" />
            <text x={padL - 6} y={Y(t) + 3} fontSize="10" fill={CHART_COLORS.axis} textAnchor="end">{fmtCompact(t)}</text>
          </g>
        ))}
        <rect x={padL} y={Y(min)} width={W - padL - padR} height={Math.max(0, Y(lo) - Y(min))}
              fill={CHART_COLORS.bad} opacity="0.05" />
        <line x1={padL} y1={Y(min)} x2={W - padR} y2={Y(min)} stroke={CHART_COLORS.warn} strokeWidth="1.5" strokeDasharray="2 2" />
        <path d={line(base)} fill="none" stroke={CHART_COLORS.slate} strokeWidth="2" strokeLinejoin="round" />
        {shocked && <path d={line(hit)} fill="none" stroke={CHART_COLORS.bad} strokeWidth="2" strokeLinejoin="round" />}
        {base.map((_, i) => (
          <text key={i} x={X(i)} y={H - 8} fontSize="10" fill={i ? CHART_COLORS.ink : CHART_COLORS.axis}
                textAnchor="middle">{i ? `W${i}` : "Close"}</text>
        ))}
      </svg>
    </div>
  );
}

// ── Shock cards ──────────────────────────────────────────────────────────────
function ShockCard({ title, on, onToggle, note, children }: {
  title: string; on: boolean; onToggle: (on: boolean) => void; note?: string | null; children: React.ReactNode;
}) {
  return (
    <div className={cn("rounded-xl ring-1 px-3 py-2.5", on ? "ring-accent/40 bg-accent/[0.04]" : "ring-line")}>
      <label className="flex items-center gap-2 text-xs font-semibold text-fg cursor-pointer">
        <input type="checkbox" checked={on} onChange={(e) => onToggle(e.target.checked)} />
        {title}
      </label>
      <div className={cn("mt-2 flex flex-wrap items-center gap-x-3 gap-y-2 text-[11px] text-fg-muted", !on && "opacity-60")}>
        {children}
      </div>
      {on && note && <p className="mt-2 text-[11px] font-medium text-fg">{note}</p>}
    </div>
  );
}

function Num({ id, label, value, onChange, step = 1, min = 0, max, width = "w-16" }: {
  id: string; label: string; value: number; onChange: (v: number) => void;
  step?: number; min?: number; max?: number; width?: string;
}) {
  return (
    <span className="flex items-center gap-1.5">
      <label htmlFor={id}>{label}</label>
      <input id={id} type="number" step={step} min={min} max={max} value={value}
             onChange={(e) => onChange(Number(e.target.value))} className={cn(INPUT, width)} />
    </span>
  );
}

// ── Panel ────────────────────────────────────────────────────────────────────
export default function CashStress({ minCash, refreshKey }: { minCash: number; refreshKey: number }) {
  const [draft, setDraft] = useState<StressDraft | null>(null);
  const [applied, setApplied] = useState<StressShock[]>([]);
  const [r, setR] = useState<TreasuryStress | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { setDraft(null); setApplied([]); }, [refreshKey]);

  // Re-run when the applied shocks or the page's minimum cash change (debounced:
  // the minimum is typed).
  useEffect(() => {
    let live = true;
    setBusy(true);
    const t = setTimeout(() => {
      api.treasuryStress(applied, minCash || undefined)
        .then((res) => {
          if (!live) return;
          setR(res); setError(null);
          setDraft((d) => d ?? defaultStressDraft(res.options.customers[0]?.counterparty ?? "",
            res.options.regions.some((x) => x.region === "APAC") ? "APAC" : res.options.regions[0]?.region ?? ""));
        })
        .catch((e) => { if (live) setError(String(e.message ?? e)); })
        .finally(() => { if (live) setBusy(false); });
    }, 400);
    return () => { live = false; clearTimeout(t); };
  }, [applied, minCash, refreshKey]);

  const set = <K extends keyof StressDraft>(k: K, patch: Partial<StressDraft[K]>) =>
    setDraft((d) => (d ? { ...d, [k]: { ...d[k], ...patch } } : d));

  // Breaking points come back in shock order; map them to the cards that sent them.
  const bpFor = (kind: StressShock["kind"]) => {
    const i = r?.shocks.findIndex((s) => s.kind === kind) ?? -1;
    const bp = i >= 0 ? r?.breaking_points[i] : undefined;
    return bp ? breakingPointText(bp, fmtCompact) : null;
  };
  const pending = draft ? JSON.stringify(buildShocks(draft)) !== JSON.stringify(applied) : false;

  const s = r?.stressed;
  const b = r?.base;
  const shocked = !!r && r.shocks.length > 0;
  const prob = r?.probability;
  const week = (k: number | null | undefined) =>
    k === null || k === undefined || !r ? "None in 13 weeks" : `W${k + 1} · ${dayMonthYear(r.weeks[k].display_start)}`;
  const tiles = r && s && b ? [
    { k: "Lowest cash", v: fmtCompact(s.lowest_cash), bad: s.first_breach_week !== null,
      note: shocked ? `${fmtSignedCompact(s.lowest_cash - b.lowest_cash)} vs base · ${week(s.lowest_week)}` : week(b.lowest_week) },
    { k: "First week below minimum", v: s.first_breach_week === null ? "None" : `W${s.first_breach_week + 1}`,
      bad: s.first_breach_week !== null,
      note: s.headroom !== null && s.headroom >= 0 ? `${fmtCompact(s.headroom)} headroom at the low` : week(s.first_breach_week) },
    { k: "Funding needed", v: fmtCompact(s.funding_needed ?? 0), bad: (s.funding_needed ?? 0) > 0,
      note: (s.funding_needed ?? 0) > 0 ? "to stay at minimum cash" : "none: stays above minimum" },
    { k: "Chance of dipping below minimum", v: pct(prob?.stressed?.probability ?? prob?.base.probability),
      bad: (prob?.stressed?.probability ?? prob?.base.probability ?? 0) > 0.05,
      note: shocked && prob ? `${pct(prob.base.probability)} without the shocks` : `${prob?.base.simulations ?? 0} simulated payment paths` },
  ] : [];

  return (
    <Card title="Cash stress"
          subtitle="What if something goes wrong? Shocks on the 13 weeks, how far each can go, and the chance of a breach"
          action={draft && (
            <button type="button" onClick={() => setApplied(buildShocks(draft))} disabled={!pending || busy}
                    className={cn("rounded-md px-3 py-1.5 text-xs font-semibold",
                                  pending ? "bg-accent text-white hover:opacity-90" : "ring-1 ring-line text-fg-subtle")}>
              {busy ? "Running…" : pending ? "Run stress" : "Up to date"}
            </button>
          )}>
      <div className="px-5 py-4 space-y-5">
        {error && <ErrorNote message={error} />}
        {!r || !draft ? (
          <div className="space-y-2">
            <Skeleton className="h-14 w-full" />
            <Skeleton className="h-40 w-full" />
            <p className="text-xs text-fg-subtle pt-1">Running the base case and payment simulations…</p>
          </div>
        ) : (
          <>
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
              <ShockCard title="A big customer pays late or not at all" on={draft.customer.on}
                         onToggle={(on) => set("customer", { on })} note={applied.some((x) => x.kind === "customer_delay") ? bpFor("customer_delay") : null}>
                <select aria-label="Customer" value={draft.customer.counterparty}
                        onChange={(e) => set("customer", { counterparty: e.target.value })} className={INPUT}>
                  {r.options.customers.map((c) => (
                    <option key={c.counterparty} value={c.counterparty}>{c.counterparty} · {fmtCompact(c.open_amount)} open</option>
                  ))}
                </select>
                <select aria-label="Customer shock" value={draft.customer.mode}
                        onChange={(e) => set("customer", { mode: e.target.value as "late" | "default" })} className={INPUT}>
                  <option value="late">pays late</option>
                  <option value="default">doesn't pay</option>
                </select>
                {draft.customer.mode === "late" && (
                  <Num id="stress-cust-days" label="by (days)" value={draft.customer.days} max={180}
                       onChange={(v) => set("customer", { days: v })} />
                )}
              </ShockCard>

              <ShockCard title="Collections slow down across the board" on={draft.slowdown.on}
                         onToggle={(on) => set("slowdown", { on })} note={applied.some((x) => x.kind === "collections_slowdown") ? bpFor("collections_slowdown") : null}>
                <Num id="stress-slow-days" label="every customer pays later by (days)" value={draft.slowdown.days} max={180}
                     onChange={(v) => set("slowdown", { days: v })} />
              </ShockCard>

              <ShockCard title="Disruption in one region" on={draft.region.on}
                         onToggle={(on) => set("region", { on })} note={applied.some((x) => x.kind === "regional_disruption") ? bpFor("regional_disruption") : null}>
                <select aria-label="Region" value={draft.region.region}
                        onChange={(e) => set("region", { region: e.target.value })} className={INPUT}>
                  {r.options.regions.map((x) => (
                    <option key={x.region} value={x.region}>{x.region} · {pct(x.sales_share)} of sales</option>
                  ))}
                </select>
                <Num id="stress-reg-sup" label="suppliers want paying earlier by (days)" value={draft.region.supplierDaysEarlier} max={120}
                     onChange={(v) => set("region", { supplierDaysEarlier: v })} />
                <Num id="stress-reg-cut" label="sales cut (%)" value={draft.region.salesCutPct} max={100}
                     onChange={(v) => set("region", { salesCutPct: v })} />
                <Num id="stress-reg-week" label="from week" value={draft.region.fromWeek} min={1} max={13} width="w-14"
                     onChange={(v) => set("region", { fromWeek: v })} />
              </ShockCard>

              <ShockCard title="A one-off payment" on={draft.oneOff.on}
                         onToggle={(on) => set("oneOff", { on })} note={applied.some((x) => x.kind === "one_off") ? bpFor("one_off") : null}>
                <Num id="stress-one-amt" label="amount ($M)" value={draft.oneOff.amountM} step={0.1} width="w-20"
                     onChange={(v) => set("oneOff", { amountM: v })} />
                <Num id="stress-one-week" label="in week" value={draft.oneOff.week} min={1} max={13} width="w-14"
                     onChange={(v) => set("oneOff", { week: v })} />
                <span className="text-fg-subtle">e.g. a tax settlement or capex pulled forward</span>
              </ShockCard>
            </div>

            <section className={cn("rounded-2xl tile ring-1 ring-line overflow-hidden", busy && "opacity-60")} aria-busy={busy}>
              <div className="grid grid-cols-2 sm:grid-cols-4 divide-x divide-line">
                {tiles.map((c) => (
                  <div key={c.k} className="px-3 py-2.5 min-w-0">
                    <div className="text-[10px] text-fg-muted leading-tight truncate">{c.k}</div>
                    <div className={cn("text-base font-semibold tabular-nums leading-tight mt-0.5", c.bad ? "text-signal-bad" : "text-fg")}>{c.v}</div>
                    <div className="text-[10px] font-medium text-fg-subtle">{c.note}</div>
                  </div>
                ))}
              </div>
            </section>

            <div className={cn(busy && "opacity-60")}><StressChart r={r} /></div>

            {shocked && r.changes.length > 0 && (
              <div className="overflow-x-auto">
                <div className="text-[11px] uppercase tracking-wide text-fg-subtle font-semibold mb-2">What the shocks change</div>
                <table className="w-full text-xs border-collapse">
                  <thead>
                    <tr className="text-fg-subtle border-b border-line">
                      <th className="py-2 pr-3 text-left font-medium">Line</th>
                      {r.weeks.map((w) => <th key={w.index} className="py-2 px-2 text-right font-medium">W{w.index + 1}</th>)}
                      <th className="py-2 pl-3 text-right font-semibold">13 wk</th>
                    </tr>
                  </thead>
                  <tbody>
                    {r.changes.map((c) => (
                      <tr key={c.id} className="border-b border-line/60">
                        <td className="py-1.5 pr-3 text-fg-muted whitespace-nowrap">{c.label}</td>
                        {c.cash_effect.map((v, k) => (
                          <td key={k} className={cn("py-1.5 px-2 text-right num tabular-nums",
                                                    v < -0.5 ? "text-signal-bad" : v > 0.5 ? "text-signal-good" : "text-fg-subtle")}>
                            {Math.abs(v) >= 0.5 ? fmtSignedCompact(v) : "–"}
                          </td>
                        ))}
                        <td className="py-1.5 pl-3 text-right num tabular-nums font-semibold">{fmtSignedCompact(c.total)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="text-[11px] text-fg-subtle mt-1">Cash effect vs the base case (− = less cash that week). Timing shifts net to zero over 13 weeks when the money still lands inside them.</p>
              </div>
            )}

            <p className="text-[11px] text-fg-subtle">
              Shocks re-run the same direct-method forecast. Breaking point = the smallest version of that shock, on its own,
              that takes cash below minimum inside 13 weeks. The chance of a breach comes
              from {prob?.base.simulations ?? 0} simulations that draw each open invoice's payment date from that
              counterparty's own habit; counterparties are drawn independently, so use the shocks for events that hit many
              at once. A customer that doesn't pay drops its open invoices only (new sales are forecast in total); a
              region's suppliers are those billing that region's entities.
            </p>
          </>
        )}
      </div>
    </Card>
  );
}
