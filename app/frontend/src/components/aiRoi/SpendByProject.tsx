import type { AiRoiSpendV2 } from "../../api";
import { useTerms } from "../../lib/aiRoiTerms";
import { SIGNAL } from "../../lib/aiRoiPalette";
import { TONE_BG, TONE_TEXT, fmtUsdTable } from "../../lib/aiRoiFormat";
import type { AiRoiCopy } from "../../lib/industries";
import { InfoTip } from "./InfoTip";

/** Where the variance comes from: all-in spend vs plan per project, biggest overspend first, bucket last. */
export function SpendByProject({ s, copy }: { s: AiRoiSpendV2; copy: AiRoiCopy }) {
  const def = useTerms(copy).spend_by_project;
  const rows = [...s.by_project.filter((r) => !r.bucket), ...s.by_project.filter((r) => r.bucket)];
  const maxAbs = Math.max(1, ...rows.map((r) => Math.abs(r.variance ?? 0)));
  const cell = "px-3 py-2 text-right num";
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0" data-testid="ai-roi-spend-by-project">
      <h3 className="flex items-center text-base font-semibold text-fg">{def.title}<InfoTip def={def} /></h3>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-[11px] uppercase tracking-wide text-fg-subtle">
            <tr className="border-b border-line">
              <th className="px-3 py-2 text-left font-normal">{copy.groupingLabel}</th>
              <th className={`${cell} font-normal`}>AI spend</th>
              <th className={`${cell} font-normal`}>Plan</th>
              <th className={`${cell} font-normal`}>Variance</th>
              <th className="px-3 py-2 font-normal w-40" aria-label="Variance bar" />
              <th className={`${cell} font-normal`}>of which tokens</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const tone = r.tone;
              const v = r.variance ?? 0;
              const w = (Math.abs(v) / maxAbs) * 50;
              const pct = r.plan ? Math.round((v / r.plan) * 100) : null;
              return (
                <tr key={r.project_code} className={`border-b border-line/60 ${r.bucket ? "text-fg-muted" : ""}`}
                    data-project={r.project_code} data-tone={tone}>
                  <td className="px-3 py-2">{r.bucket ? copy.bucketLabels[r.project_code as keyof AiRoiCopy["bucketLabels"]]
                    ?? r.project_name : r.project_name}</td>
                  <td className={cell}>{fmtUsdTable(r.total)}</td>
                  <td className={cell}>{fmtUsdTable(r.plan)}</td>
                  <td className={`${cell} whitespace-nowrap ${TONE_TEXT[tone]}`}>
                    {v > 0 ? "+" : ""}{fmtUsdTable(v)}{pct != null ? ` (${pct > 0 ? "+" : pct < 0 ? "−" : ""}${Math.abs(pct)}%)` : ""}
                  </td>
                  <td className="px-3 py-2" aria-hidden="true">
                    <div className="relative h-2 w-full">
                      <div className="absolute left-1/2 top-0 h-2 w-px bg-line" />
                      {/* over plan: coloured by how far; under plan: neutral grey (not "good": it can be a delay) */}
                      <div className={`absolute top-0 h-2 rounded-sm ${v > 0 ? TONE_BG[tone] : ""}`}
                           style={v > 0 ? { left: "50%", width: `${w}%` }
                             : { right: "50%", width: `${w}%`, background: SIGNAL.none }} />
                    </div>
                  </td>
                  <td className={`${cell} text-fg-muted`}>
                    {(r.token_spend ?? 0) - (r.token_budget ?? 0) > 0 ? "+" : ""}{fmtUsdTable((r.token_spend ?? 0) - (r.token_budget ?? 0))}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
