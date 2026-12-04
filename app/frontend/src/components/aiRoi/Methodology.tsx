import { useState, type ReactNode } from "react";
import type { AiRoiMethodologyV2 } from "../../api";
import { fillCopy } from "../../lib/aiRoiCopy";
import { CalculationReference } from "./CalculationReference";
import { fmtRatio, fmtShare, fmtTarget } from "../../lib/aiRoiFormat";
import { PALETTE } from "../../lib/aiRoiPalette";
import { useDefinitions } from "../../lib/aiRoiTerms";
import { monthLabel } from "../../lib/demoCalendar";
import type { AiRoiCopy } from "../../lib/industries";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h4 className="text-sm font-medium text-fg">{title}</h4>
      <div className="mt-1 space-y-1 text-xs leading-relaxed text-fg-muted">{children}</div>
    </div>
  );
}

const pct = (x: number) => fmtShare({ value: x });

/** "How these numbers are built": the method in plain language, from the server's registry at the industry's
 *  parameters; this window's figures (the target mix, the token share) drawn in their slots. */
export function Methodology({ m, copy }: { m: AiRoiMethodologyV2; copy: AiRoiCopy }) {
  const method = useDefinitions()?.method;
  const [reference, setReference] = useState(false);
  if (!method) return null;
  const p = m.parameters;
  const share = m.data_quality.token_share_of_ai_spend?.value;
  const data: Record<string, string> = {
    "data.open_period": monthLabel(p.open_period), ...(share != null ? { "data.token_share": pct(share) } : {}),
  };
  const words = (text: string) => fillCopy(text, copy).replace(/\{(data\.\w+)\}/g, (all, k: string) => data[k] ?? all);
  const mix = p.targets?.mix ?? [];
  const slot = (id: string | undefined, lead: string | undefined) => {
    if (id === "palette") {
      return (
        <ul className="space-y-1" data-testid="ai-roi-palette">
          {PALETTE.map((c) => (
            <li key={c.key} className="flex items-center gap-2" data-colour={c.key}>
              <span className="inline-block h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: "swatch" in c ? c.swatch : c.hex }} aria-hidden="true" />
              {c.meaning}
            </li>
          ))}
        </ul>
      );
    }
    if (id === "target_mix" && mix.length > 0) {
      return (
        <>
          {lead && <p>{words(lead)}</p>}
          <ul className="space-y-1" data-testid="ai-roi-target-mix">
            {mix.map((x) => (
              <li key={x.kind} data-kind={x.kind} className="flex justify-between gap-3">
                <span>{words(method.mix_labels[x.kind] ?? x.kind)}</span>
                <span className="num text-fg-muted">
                  {fmtShare(x.share)} of token spend · target {x.target.value == null ? "n/a" : fmtTarget(x.target)}
                </span>
              </li>
            ))}
          </ul>
        </>
      );
    }
    return null;
  };
  return (
    <details className="tile ring-1 ring-line p-5 min-w-0 group" id="ai-roi-methodology" data-testid="ai-roi-methodology">
      <summary className="cursor-pointer select-none list-none">
        <span className="text-base font-semibold text-fg">{method.title}</span>
        <span className="ml-2 text-xs text-fg-muted group-open:hidden">{words(method.lead)}</span>
        <span className="ml-2 hidden text-xs text-fg-muted group-open:inline">{words(method.open)}</span>
      </summary>
      <div className="mt-4 grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3">
        {method.sections.filter((s) => !s.needs || data[`data.${s.needs}`] != null).map((s) => (
          <Section key={s.id} title={words(s.title)}>
            {s.paragraphs.map((text, i) => (
              <p key={i} data-testid={s.id === "rotu_scope" ? "ai-roi-rotu-scope" : undefined}>{words(text)}</p>
            ))}
            {slot(s.slot, s.slot_lead)}
          </Section>
        ))}
      </div>
      <p className="mt-4 text-xs text-fg-muted">
        <button type="button" data-testid="ai-roi-reference-open" onClick={() => setReference(true)}
                className="underline-offset-2 hover:underline">Calculation reference</button>
        : every figure's formula, its parameters as configured, its n/a rules and where it is computed.
      </p>
      {reference && <CalculationReference copy={copy} onClose={() => setReference(false)} />}
    </details>
  );
}
