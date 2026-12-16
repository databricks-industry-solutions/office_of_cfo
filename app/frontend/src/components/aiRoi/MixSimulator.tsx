import { useEffect, useMemo, useState, type ReactNode } from "react";
import { aiRoiV2, type AiRoiMixSimulation, type AiRoiPricedTier, type AiRoiSelection, type AiRoiSpendV2, type AiRoiValue } from "../../api";
import { useTerms } from "../../lib/aiRoiTerms";
import { TONE_TEXT, fmtRatio, fmtShare, fmtUsd, naLabel } from "../../lib/aiRoiFormat";
import { PRICED_TIERS, TIER_LABEL, fmtMixShare, fmtRate, rebalance, sameMix, toDateNote, type Mix } from "../../lib/aiRoiMix";
import type { AiRoiCopy } from "../../lib/industries";
import { Button, TextSkeleton } from "../ui";
import { AiRoiState, useAiRoiData } from "./data";
import { InfoTip } from "./InfoTip";

const DEBOUNCE_MS = 300;

/** Net AI return, or its n/a reason (it is n/a where too little of the token spend has its project cost). */
function netText(v: AiRoiValue | undefined): string {
  if (!v) return "—";
  return v.value == null ? (v.na ? naLabel(v.na) : "n/a") : fmtUsd(v.value);
}

/** The simulator's result: token spend and the return on it, today and at the chosen mix. */
export function MixResult({ r, copy }: { r: AiRoiMixSimulation; copy: AiRoiCopy }) {
  const D = useTerms(copy);
  const t = r.token_spend;
  const d = t?.delta ?? 0;
  const change = Math.abs(d) < 0.5 ? "no change"
    : `${fmtUsd(Math.abs(d))} (${fmtShare({ value: Math.abs(t?.delta_share.value ?? 0) })}) ${d < 0 ? "lower" : "higher"}`;
  return (
    <div className="space-y-3" data-testid="ai-roi-mix-result">
      <dl className="grid grid-cols-1 gap-3 sm:grid-cols-3 text-sm">
        <div>
          <dt className="text-[11px] uppercase tracking-wide text-fg-subtle">Token spend</dt>
          <dd className="num text-fg"><span className="text-xl font-semibold">{fmtUsd(t?.scenario)}</span>
            <span className="ml-2 text-xs text-fg-muted">vs {fmtUsd(t?.baseline)} today: </span>
            <span className={`text-xs ${TONE_TEXT[t?.tone ?? "neutral"]}`} data-tone={t?.tone}
                  data-testid="ai-roi-mix-delta">{change}</span></dd>
        </div>
        <div>
          <dt className="flex items-center text-[11px] uppercase tracking-wide text-fg-subtle">
            Return on token spend<InfoTip def={D.rotu} />
          </dt>
          <dd className="num text-fg" data-testid="ai-roi-mix-rotu">
            <span className={`text-xl font-semibold ${TONE_TEXT[r.rotu?.tone ?? "neutral"]}`}
                  data-tone={r.rotu?.tone}>{r.rotu ? fmtRatio(r.rotu.scenario) : "—"}</span>
            <span className="ml-2 text-xs text-fg-muted">today {r.rotu ? fmtRatio(r.rotu.baseline) : "—"}</span>
          </dd>
        </div>
        <div>
          <dt className="flex items-center text-[11px] uppercase tracking-wide text-fg-subtle">
            Net AI return<InfoTip def={D.net_ai_return} />
          </dt>
          <dd className="num text-fg" data-testid="ai-roi-mix-net">
            <span className="text-xl font-semibold">{netText(r.net_ai_return?.scenario)}</span>
            <span className="ml-2 text-xs text-fg-muted">today {netText(r.net_ai_return?.baseline)}</span></dd>
        </div>
      </dl>
      <div className="rounded-md bg-black/[0.03] px-3 py-2 text-xs text-fg-muted" data-testid="ai-roi-mix-assumptions">
        <p className="font-medium text-fg">Assumptions</p>
        <ul className="mt-1 list-disc space-y-0.5 pl-4">
          {(r.assumptions ?? []).filter((a) => D[a].title).map((a) => (
            <li key={a}><span className="text-fg">{D[a].title}:</span> {D[a].body}</li>
          ))}
          <li><span className="text-fg">Held:</span> {fmtUsd(r.held_spend)} of the window's token spend is dedicated
            capacity or carries no tokens, and stays as it is.</li>
        </ul>
      </div>
    </div>
  );
}

export interface MixSimulatorViewProps {
  mix: Mix;
  baseline: Mix;
  /** the tiers with a price: only these can take tokens */
  priced: AiRoiPricedTier[];
  rates: Partial<Record<AiRoiPricedTier, number | null>>;
  copy: AiRoiCopy;
  onChange: (tier: AiRoiPricedTier, value: number) => void;
  onReset: () => void;
  /** a mix not yet answered for: the result below is still the last one */
  pending?: boolean;
  /** the "actual months to date" note, in a window with forecast months */
  note?: string | null;
  /** the one-step move that saves most, offered as a starting point */
  move?: AiRoiSpendV2["mix_move"];
  onTry?: (mix: Mix) => void;
  children?: ReactNode;
}

/** Slider positions in tenths of a percent: a premium tier is often under 1% of the tokens. */
const STEPS = 1000;

/** The sliders and the result; stateless, so the tab owns the mix and the request. */
export function MixSimulatorView({ mix, baseline, priced, rates, copy, onChange, onReset, pending = false, note,
  move, onTry, children }: MixSimulatorViewProps) {
  const D = useTerms(copy);
  const alone = priced.length < 2;                                 // one priced tier: nothing to move to
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0" data-testid="ai-roi-mix-simulator">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center text-base font-semibold text-fg">
          {D.mix_simulation.title}<InfoTip def={D.mix_simulation} />
        </h3>
        <Button variant="outline" size="sm" onClick={onReset} disabled={sameMix(mix, baseline)}>Reset to today</Button>
      </div>
      <p className="mt-1 text-xs text-fg-muted">
        Share of the window's pay-per-token tokens on each tier. Moving one tier, the others make up the difference.
      </p>
      {note && <p className="mt-1 text-xs text-fg-muted" data-testid="ai-roi-mix-to-date">{note}</p>}
      {move && (
        <p className="mt-2 text-sm text-fg" data-testid="ai-roi-mix-move">
          Largest single move: {TIER_LABEL[move.from].toLowerCase()} tokens on {TIER_LABEL[move.to].toLowerCase()} would
          save {fmtUsd(move.saving)} ({fmtShare(move.saving_share)} of token spend) at today's prices, if the work is as
          good there.{" "}
          {onTry && !sameMix(mix, move.mix) && (
            <button type="button" className="text-fg underline underline-offset-2 hover:text-fg-muted"
                    onClick={() => onTry(move.mix)}>Try it</button>
          )}
        </p>
      )}
      <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-3">
        {PRICED_TIERS.map((t) => {
          const off = alone || !priced.includes(t);
          const id = `ai-roi-mix-slider-${t}`;
          const why = !priced.includes(t) ? "No model in this tier has tokens: nothing to price it at"
            : alone ? "The only tier with a price: there is no other tier to move tokens to" : null;
          return (
            <div key={t} data-tier={t} data-disabled={off || undefined}>
              <label htmlFor={id} className="flex items-baseline justify-between text-sm">
                <span className="font-medium text-fg">{TIER_LABEL[t]}</span>
                <span className="num text-fg">{fmtMixShare(mix[t])}
                  <span className="ml-1 text-xs text-fg-subtle">today {fmtMixShare(baseline[t])}</span></span>
              </label>
              <input id={id} type="range" min={0} max={STEPS} step={1} value={Math.round(mix[t] * STEPS)}
                     disabled={off} onChange={(e) => onChange(t, Number(e.target.value) / STEPS)}
                     className="mt-1 w-full accent-current text-fg disabled:opacity-40"
                     aria-valuetext={`${fmtMixShare(mix[t])} of tokens`} aria-describedby={`${id}-note`} />
              <p id={`${id}-note`} className="text-[11px] text-fg-subtle">{why ?? `at ${fmtRate(rates[t])}`}</p>
            </div>
          );
        })}
      </div>
      <div className={`mt-4 transition-opacity ${pending ? "opacity-60" : ""}`} aria-busy={pending || undefined}
           data-pending={pending || undefined}>{children}</div>
    </section>
  );
}

/** The result on screen is not the sliders' yet: they moved and the request hasn't settled (``query`` is the mix
 *  last asked for, null for today's), or the answer is on its way. */
export function mixPending(mix: Mix, query: Mix | null, baseline: Mix, refreshing: boolean): boolean {
  return !sameMix(mix, query ?? baseline) || refreshing;
}

/** The mix simulator for the tab's selection: starts at today's mix; requests settle after a short pause. */
export function MixSimulator({ s, sel, period, copy }: { s: AiRoiSpendV2; sel: AiRoiSelection; period: string;
  copy: AiRoiCopy }) {
  const baseline = useMemo<Mix>(() => s.mix_baseline ?? { economy: 0, mid: 0, premium: 0 }, [s.mix_baseline]);
  const [mix, setMix] = useState<Mix>(baseline);
  const [query, setQuery] = useState<Mix | null>(null);
  useEffect(() => {
    const t = setTimeout(() => setQuery(sameMix(mix, baseline) ? null : mix), DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [mix, baseline]);
  const sim = useAiRoiData(() => aiRoiV2.mixSimulation(sel, period, query ?? undefined),
    [JSON.stringify(sel), period, JSON.stringify(query)]);
  const tiers = sim.status === "ready" ? sim.data.tiers : undefined;
  const rates: Partial<Record<AiRoiPricedTier, number | null>> = Object.fromEntries(
    PRICED_TIERS.map((t) => [t, tiers?.find((x) => x.tier === t)?.usd_per_mtok
      ?? s.by_tier?.find((x) => x.tier === t)?.usd_per_mtok ?? null]));
  const priced = PRICED_TIERS.filter((t) => rates[t] != null);
  if (!s.mix_baseline || (sim.status === "ready" && !sim.data.simulated)) return null;
  const pending = mixPending(mix, query, baseline, sim.status === "ready" && !!sim.refreshing);
  return (
    <MixSimulatorView mix={mix} baseline={baseline} priced={priced} rates={rates} copy={copy} pending={pending}
                      note={toDateNote(s)} move={s.mix_move} onTry={setMix}
                      onChange={(t, v) => setMix((m) => rebalance(m, t, v, priced))} onReset={() => setMix(baseline)}>
      <AiRoiState load={sim} skeleton={<TextSkeleton lines={3} />}>
        {(r) => <MixResult r={r} copy={copy} />}
      </AiRoiState>
    </MixSimulatorView>
  );
}
