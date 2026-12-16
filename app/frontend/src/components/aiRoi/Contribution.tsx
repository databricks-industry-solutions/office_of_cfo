import { useState } from "react";
import type { AiRoiContributionBy, AiRoiContributionFigures, AiRoiContributionRow, AiRoiContributionV2 } from "../../api";
import { useTerms, type Definition } from "../../lib/aiRoiTerms";
import { TONE_TEXT, fmtRatio, fmtTarget, fmtUsdTable } from "../../lib/aiRoiFormat";
import type { AiRoiCopy } from "../../lib/industries";
import { Figure } from "./Figure";
import { InfoTip } from "./InfoTip";

type Bucket = keyof AiRoiCopy["bucketLabels"];
const isBucket = (k: string | undefined): k is Bucket =>
  k === "NO_PROJECT" || k === "UNALLOCATED" || k === "SHARED_PROJECT_COST";

export function contributionBy(query: string): AiRoiContributionBy {
  const by = new URLSearchParams(query).get("by");
  return by === "project" || by === "matrix" ? by : "entity";
}

function name(row: AiRoiContributionRow, copy: AiRoiCopy, side: "entity" | "project"): string {
  const key = side === "entity" ? row.business_unit_id : row.project_code;
  if (isBucket(key)) return copy.bucketLabels[key];
  return (side === "entity" ? row.business_unit_name : row.project_name) ?? key ?? "";
}

const money = (v: number | null) => fmtUsdTable(v);
const aiSpend = (r: AiRoiContributionFigures) => (r.ai_opex ?? 0) + (r.ai_capex ?? 0);

function Figures({ r, detail, bucket = false }: { r: AiRoiContributionFigures; detail: boolean; bucket?: boolean }) {
  const cell = "px-3 py-2 text-right num";
  return (
    <>
      <td className={cell}>{money(aiSpend(r))}</td>
      {detail && (
        <>
          <td className={`${cell} text-fg-muted`}>{money(r.token_spend)}</td>
          <td className={`${cell} text-fg-muted`}>{money((r.ai_opex ?? 0) - (r.token_spend ?? 0))}</td>
          <td className={`${cell} text-fg-muted`}>{money(r.ai_capex)}</td>
          <td className={`${cell} text-fg-muted`}>{money(r.net_token_return)}</td>
        </>
      )}
      <td className={cell}>{money(r.benefits)}</td>
      <td className={cell}>{bucket && r.net_ai_return.value == null ? "—"
        : <Figure v={r.net_ai_return} fmt={(v) => fmtUsdTable(v.value)} />}</td>
      <td className={`${cell} ${bucket ? "" : TONE_TEXT[r.rotu.tone]}`}>
        {bucket ? "—" : <Figure v={r.rotu} />}
      </td>
      <td className={`${cell} text-fg-muted`}>{bucket || !r.rotu_target ? "—" : fmtTarget(r.rotu_target)}</td>
    </>
  );
}

function Th({ children, def, left = false }: { children: string; def?: Definition; left?: boolean }) {
  return (
    <th className={`px-3 py-2 font-normal ${left ? "text-left" : "text-right"}`}>
      <span className={`inline-flex items-center ${left ? "" : "justify-end"}`}>{children}{def && <InfoTip def={def} />}</span>
    </th>
  );
}

/** Where the return comes from: by entity, by project (desk) or both; buckets last, totals reconcile. */
export function Contribution({ c, copy, onBy }: {
  c: AiRoiContributionV2; copy: AiRoiCopy; onBy: (by: AiRoiContributionBy) => void;
}) {
  const D = useTerms(copy);
  const [detail, setDetail] = useState(false);
  const sides: ("entity" | "project")[] = c.by === "matrix" ? ["entity", "project"] : [c.by];
  const label = { entity: "Entity", project: copy.groupingLabel };
  const rows = [...c.rows.filter((r) => !r.bucket), ...c.rows.filter((r) => r.bucket)];
  const toggles: [AiRoiContributionBy, string][] = [
    ["entity", "By entity"], ["project", `By ${copy.groupingLabel.toLowerCase()}`], ["matrix", "Both"],
  ];
  const lead = sides.length + 1 + (detail ? 4 : 0);    // columns before benefits
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0" data-testid="ai-roi-contribution">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center text-base font-semibold text-fg">Contribution<InfoTip def={D.contribution} /></h3>
        <div className="flex items-center gap-3">
          <button type="button" className="text-xs text-fg-muted underline-offset-2 hover:underline"
                  aria-expanded={detail} onClick={() => setDetail((d) => !d)} data-testid="ai-roi-contribution-detail">
            {detail ? "Hide cost detail" : "Show cost detail"}
          </button>
          <div className="inline-flex rounded-lg ring-1 ring-line p-0.5 text-xs" role="tablist">
            {toggles.map(([by, text]) => (
              <button key={by} type="button" role="tab" aria-selected={c.by === by} onClick={() => onBy(by)}
                      className={`rounded-md px-2.5 py-1 ${c.by === by ? "bg-ink-700 text-fg" : "text-fg-muted"}`}>
                {text}
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-[11px] uppercase tracking-wide text-fg-subtle">
            <tr className="border-b border-line">
              {sides.map((s) => <Th key={s} left>{label[s]}</Th>)}
              <Th def={D.ai_spend}>AI spend</Th>
              {detail && (
                <>
                  <Th def={D.token_spend}>Token spend</Th>
                  <Th def={D.other_opex}>Other OpEx</Th>
                  <Th def={D.ai_capex}>AI CapEx</Th>
                  <Th def={D.net_token_return}>Net token return</Th>
                </>
              )}
              <Th def={D.realised_benefits}>Benefits</Th>
              <Th def={D.net_ai_return}>Net AI return</Th>
              <Th def={D.rotu}>Return on token spend</Th>
              <Th def={D.rotu_target}>Target</Th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={`${r.business_unit_id}|${r.project_code}`} data-bucket={r.bucket || undefined}
                  className={`border-b border-line/60 ${r.bucket ? "text-fg-muted" : ""}`}>
                {sides.map((s) => <td key={s} className="px-3 py-2">{name(r, copy, s)}</td>)}
                <Figures r={r} detail={detail} bucket={r.bucket} />
              </tr>
            ))}
          </tbody>
          <tfoot>
            {c.total.net_ai_return_not_covered != null && Math.abs(c.total.net_ai_return_not_covered) >= 0.5 && (
              <tr className="text-xs text-fg-subtle" data-testid="ai-roi-not-covered">
                <td className="px-3 py-2" colSpan={lead + 1}>
                  <span className="inline-flex items-center">
                    Rows with net AI return n/a, so the rows add up to the total<InfoTip def={D.not_covered} />
                  </span>
                </td>
                <td className="px-3 py-2 text-right num">{money(c.total.net_ai_return_not_covered)}</td>
                <td colSpan={2} />
              </tr>
            )}
            <tr className="font-medium text-fg border-t border-line" data-testid="ai-roi-contribution-total">
              <td className="px-3 py-2" colSpan={sides.length}>Total</td>
              <Figures r={c.total} detail={detail} />
            </tr>
          </tfoot>
        </table>
      </div>
      <p className="mt-2 flex items-center text-[11px] text-fg-subtle">
        Buckets ({copy.bucketLabels.NO_PROJECT.toLowerCase()}, corporate) are shown last and not ranked.
        <InfoTip def={D.buckets} />
      </p>
    </section>
  );
}
