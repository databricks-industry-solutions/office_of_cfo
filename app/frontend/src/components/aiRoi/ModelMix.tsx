import type { AiRoiSpendV2, AiRoiValue } from "../../api";
import { useTerms } from "../../lib/aiRoiTerms";
import { fmtShare, fmtUsd } from "../../lib/aiRoiFormat";
import { TIER_LABEL, bandLabel, fmtRate, toDateNote } from "../../lib/aiRoiMix";
import { SERIES } from "../../lib/aiRoiPalette";
import type { AiRoiCopy } from "../../lib/industries";
import { InfoTip } from "./InfoTip";

const SHOWN_MODELS = 4;

function ShareBar({ v, testId }: { v: AiRoiValue; testId: string }) {
  const pct = Math.max(0, Math.min(1, v.value ?? 0)) * 100;
  return (
    <div className="grid grid-cols-[1fr_3.5rem] items-center gap-2 text-xs" data-testid={testId}>
      <div className="h-2 w-full rounded-sm bg-black/[0.04]" aria-hidden="true">
        <div className="h-2 rounded-sm" style={{ width: `${pct}%`, background: SERIES.token }} />
      </div>
      <span className="num text-right text-fg">{fmtShare(v)}</span>
    </div>
  );
}

/** The model mix: each tier's token spend and its share of the spend. */
export function ModelMix({ s, copy }: { s: AiRoiSpendV2; copy: AiRoiCopy }) {
  const D = useTerms(copy);
  const tiers = s.by_tier ?? [];
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0" data-testid="ai-roi-model-mix">
      <h3 className="flex items-center text-base font-semibold text-fg">
        {D.spend_by_tier.title}<InfoTip def={D.spend_by_tier} />
      </h3>
      {toDateNote(s) && <p className="mt-1 text-xs text-fg-muted" data-testid="ai-roi-mix-to-date">{toDateNote(s)}</p>}
      <ul className="mt-3 space-y-4">
        {tiers.map((t) => {
          const names = t.models.map((m) => m.model_name ?? m.model);
          return (
            <li key={t.tier} data-tier={t.tier}>
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="flex items-center text-sm font-medium text-fg">
                  {TIER_LABEL[t.tier]}
                  {t.tier !== "unknown" && <InfoTip def={D.model_tier} />}
                  <span className="ml-2 text-[11px] font-normal text-fg-subtle">{bandLabel(t.tier, s.mix_bands)}</span>
                </span>
                <span className="num text-sm text-fg">
                  {fmtUsd(t.spend)}
                  <span className="ml-2 text-xs text-fg-subtle">{fmtRate(t.usd_per_mtok)}</span>
                </span>
              </div>
              <div className="mt-1.5">
                <ShareBar v={t.share} testId={`ai-roi-mix-${t.tier}-spend`} />
              </div>
              <p className="mt-1 truncate text-[11px] text-fg-subtle" title={t.models.map((m) => m.model).join(", ")}>
                {names.length === 0 ? "No models in this tier"
                  : names.slice(0, SHOWN_MODELS).join(", ") + (names.length > SHOWN_MODELS ? ` +${names.length - SHOWN_MODELS}` : "")}
                {(t.pt_spend ?? 0) > 0 && ` · ${fmtUsd(t.pt_spend)} dedicated capacity`}
              </p>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
