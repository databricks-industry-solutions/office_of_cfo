import { useEffect, useState } from "react";
import { aiRoiV2, type AiRoiReferenceItem, type AiRoiReferenceV2 } from "../../api";
import { fillCopy } from "../../lib/aiRoiCopy";
import { fmtShare } from "../../lib/aiRoiFormat";
import type { AiRoiCopy } from "../../lib/industries";
import { ErrorNote, Loading } from "../ui";

function save(text: string, filename: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** A parameter's value as configured: money, a share, or a count with its unit. */
export function paramValue(x: AiRoiReferenceItem["params"][number]): string {
  if (x.unit === "USD") return `$${x.value.toLocaleString("en-US", { maximumFractionDigits: 2 })}`;
  if (x.unit === "share") return fmtShare({ value: x.value });
  return `${x.value} ${x.unit}`;
}

const WHERE: [keyof AiRoiReferenceItem["computed_in"], string][] = [
  ["python", "Python"], ["metric_view", "Metric view"], ["sql", "SQL"],
];

export function ReferenceItem({ it, copy }: { it: AiRoiReferenceItem; copy: AiRoiCopy }) {
  const w = (t: string) => fillCopy(t, copy);
  return (
    <li className="border-b border-line/60 py-3" data-reference={it.term ?? it.title}>
      <h5 className="text-sm font-medium text-fg">{w(it.title)}</h5>
      <p className="mt-1 text-xs leading-relaxed text-fg-muted">{w(it.body)}</p>
      {it.formula && <p className="mt-1.5 font-mono text-[11px] text-fg">{w(it.formula)}</p>}
      {it.params.length > 0 && (
        <dl className="mt-2 space-y-0.5 text-[11px]">
          {it.params.map((x) => (
            <div key={x.key} className="flex gap-2" data-param={x.key}>
              <dt className="font-mono text-fg">{x.key}</dt>
              <dd className="text-fg-muted"><span className="num text-fg">{paramValue(x)}</span> · {x.meaning}</dd>
            </div>
          ))}
        </dl>
      )}
      {it.na.length > 0 && (
        <p className="mt-2 text-[11px] text-fg-subtle">n/a: {it.na.map((x) => x.label.toLowerCase()).join(", ")}</p>
      )}
      {WHERE.some(([k]) => it.computed_in[k]) && (
        <p className="mt-1 text-[11px] text-fg-subtle">
          {WHERE.filter(([k]) => it.computed_in[k]).map(([k, label]) => (
            <span key={k} className="mr-3">{label} <code className="text-fg-muted">{it.computed_in[k]}</code></span>
          ))}
        </p>
      )}
    </li>
  );
}

/** The calculation reference: every figure with its formula, parameters (as configured for this industry), n/a
 *  rules and where it is computed, from the server's registry; downloadable as Markdown. */
export function CalculationReference({ copy, onClose }: { copy: AiRoiCopy; onClose: () => void }) {
  const [ref, setRef] = useState<AiRoiReferenceV2 | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    aiRoiV2.reference().then((r) => {
      if (!live) return;
      if (r.available) setRef(r); else setError(r.reason);
    }).catch(() => live && setError("The calculation reference could not be loaded. Try again."));
    return () => { live = false; };
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="Calculation reference"
         data-testid="ai-roi-reference">
      <div className="absolute inset-0 bg-black/30" onClick={onClose} />
      <aside className="relative flex h-full w-full max-w-2xl flex-col bg-ink-800 shadow-xl">
        <div className="flex items-start justify-between gap-3 border-b px-5 py-4">
          <div>
            <h3 className="text-base font-semibold text-fg">Calculation reference</h3>
            <p className="mt-0.5 text-xs text-fg-muted">
              How each figure is built, with the parameters as configured
              {ref?.params_applied_at ? ` (applied ${ref.params_applied_at.slice(0, 10)})` : ""}.
            </p>
          </div>
          <div className="flex items-center gap-2">
            {ref && (
              <button type="button" data-testid="ai-roi-reference-download"
                      className="rounded-md px-2.5 py-1 text-xs ring-1 ring-line hover:bg-black/[0.04]"
                      onClick={() => save(fillCopy(ref.markdown, copy), "ai_roi_calculations.md")}>
                Download (.md)
              </button>
            )}
            <button type="button" onClick={onClose} aria-label="Close" className="p-1 leading-none text-fg-muted hover:text-fg">✕</button>
          </div>
        </div>
        <div className="flex-1 overflow-y-auto px-5 py-2">
          {error ? <ErrorNote message={error} /> : !ref ? <Loading /> : ref.sections.map((s) => (
            <section key={s.title} className="py-2" data-section={s.title}>
              <h4 className="text-[11px] uppercase tracking-wide text-fg-subtle">{s.title}</h4>
              <ul>{s.items.map((it) => <ReferenceItem key={it.term ?? it.title} it={it} copy={copy} />)}</ul>
            </section>
          ))}
        </div>
      </aside>
    </div>
  );
}
