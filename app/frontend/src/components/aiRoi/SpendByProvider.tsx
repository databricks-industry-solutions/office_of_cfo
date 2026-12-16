import type { AiRoiProviderRow, AiRoiSpendV2 } from "../../api";
import { useTerms } from "../../lib/aiRoiTerms";
import { fmtShare, fmtUsd } from "../../lib/aiRoiFormat";
import { ChevronRight } from "lucide-react";
import { CHANNEL_LABEL, TIER_LABEL, fmtRate, toDateNote } from "../../lib/aiRoiMix";
import { SERIES } from "../../lib/aiRoiPalette";
import type { AiRoiCopy } from "../../lib/industries";
import { InfoTip } from "./InfoTip";

/** Token spend in one colour: billed by Databricks solid, billed by the provider directly lighter. */
const CHANNEL_OPACITY = { databricks: 1, direct: 0.45 } as const;

function ChannelBar({ p, max }: { p: AiRoiProviderRow; max: number }) {
  const width = max > 0 ? ((p.spend ?? 0) / max) * 100 : 0;
  return (
    <div className="flex h-2.5 w-full overflow-hidden rounded-sm bg-black/[0.04]" aria-hidden="true">
      <div className="flex h-full" style={{ width: `${width}%` }}>
        {p.billed_via.map((c) => (
          <div key={c.channel} className="h-full" data-channel={c.channel}
               style={{ width: `${(c.share.value ?? 0) * 100}%`, background: SERIES.token,
                        opacity: CHANNEL_OPACITY[c.channel] }} />
        ))}
      </div>
    </div>
  );
}

/** Where the token spend goes by model maker, split by who bills it: the view to read against provider contracts. */
export function SpendByProvider({ s, copy }: { s: AiRoiSpendV2; copy: AiRoiCopy }) {
  const D = useTerms(copy);
  const rows = s.by_provider ?? [];
  const max = Math.max(0, ...rows.map((p) => p.spend ?? 0));
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0" data-testid="ai-roi-spend-by-provider">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="flex items-center text-base font-semibold text-fg">
          {D.spend_by_provider.title}<InfoTip def={D.spend_by_provider} />
        </h3>
        <div className="flex items-center gap-3 text-[11px] text-fg-subtle">
          {(["databricks", "direct"] as const).map((c) => (
            <span key={c} className="inline-flex items-center gap-1.5">
              <span className="inline-block h-2 w-3 rounded-sm"
                    style={{ background: SERIES.token, opacity: CHANNEL_OPACITY[c] }} />
              {CHANNEL_LABEL[c]}
            </span>
          ))}
          <InfoTip def={D.billed_via} />
        </div>
      </div>
      {toDateNote(s) && <p className="mt-1 text-xs text-fg-muted">{toDateNote(s)}</p>}
      {rows.length === 0 ? (
        <p className="mt-3 text-sm text-fg-muted">No token spend in this window.</p>
      ) : (
        <ul className="mt-3 divide-y divide-line/60">
          {rows.map((p) => (
            <li key={p.provider} className="py-2" data-provider={p.provider}>
              <details className="group">
                <summary className="grid cursor-pointer list-none grid-cols-[minmax(7rem,1fr)_minmax(0,2fr)_auto] items-center gap-3 text-sm">
                  <span className="flex min-w-0 items-center gap-1 text-fg">
                    <ChevronRight className="h-3.5 w-3.5 shrink-0 text-fg-subtle transition-transform group-open:rotate-90"
                                  aria-hidden="true" />
                    <span className="truncate">{p.provider_name}</span>
                  </span>
                  <ChannelBar p={p} max={max} />
                  <span className="num text-right text-fg whitespace-nowrap">
                    {fmtUsd(p.spend)} <span className="text-fg-subtle">· {fmtShare(p.share)}</span>
                  </span>
                </summary>
                <div className="mt-2 space-y-1 pl-3 text-xs text-fg-muted">
                  <div className="flex flex-wrap gap-x-4">
                    {p.billed_via.map((c) => (
                      <span key={c.channel}>{CHANNEL_LABEL[c.channel]} {fmtUsd(c.spend)} ({fmtShare(c.share)})</span>
                    ))}
                    <span>Pay-per-token {fmtRate(p.usd_per_mtok)}</span>
                  </div>
                  <table className="w-full">
                    <tbody>
                      {p.models.map((m) => (
                        <tr key={m.model} data-model={m.model}>
                          <td className="py-0.5 pr-3 text-fg" title={m.model}>{m.model_name ?? m.model}</td>
                          <td className="py-0.5 pr-3">{TIER_LABEL[m.tier]}</td>
                          <td className="py-0.5 pr-3 num text-right">{fmtRate(m.usd_per_mtok)}</td>
                          <td className="py-0.5 num text-right">{fmtUsd(m.spend)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
