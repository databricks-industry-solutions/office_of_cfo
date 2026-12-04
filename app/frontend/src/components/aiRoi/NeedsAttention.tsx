import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, X } from "lucide-react";
import { MAX_ITEMS, type AttentionItem } from "../../lib/aiRoiAttention";
import { TONE_BG } from "../../lib/aiRoiFormat";
import { useTerms } from "../../lib/aiRoiTerms";
import type { AiRoiCopy } from "../../lib/industries";
import { InfoTip } from "./InfoTip";

const ROW = (key: string) => [`[data-key="${CSS.escape(key)}"]`, `[data-project="${CSS.escape(key)}"]`,
  `[data-look="${CSS.escape(key)}"]`].join(", ");

/** Take the reader to the panel a line is about: scroll to it, ring it for a moment and mark its row (the project,
 *  bucket or benefit type) while the next step shows. Returns the undo for the row's mark. */
function focusOn(it: AttentionItem): () => void {
  const el = document.querySelector<HTMLElement>(`[data-testid="${it.target}"]`);
  if (!el) return () => {};
  const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  el.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
  if (!el.hasAttribute("tabindex")) el.setAttribute("tabindex", "-1");
  el.focus({ preventScroll: true });                                // keyboard and screen-reader users land there too
  el.classList.remove("ai-roi-focus");
  void el.offsetWidth;                                              // restart the ring if it is still running
  el.classList.add("ai-roi-focus");
  const rows = it.key ? [...el.querySelectorAll<HTMLElement>(ROW(it.key))] : [];
  rows.forEach((r) => r.classList.add("ai-roi-focus-row"));
  return () => rows.forEach((r) => r.classList.remove("ai-roi-focus-row"));
}

/** The line's next step, at the foot of the screen while the reader looks at the panel. */
function NextStep({ it, onClose }: { it: AttentionItem; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div role="status" data-testid="ai-roi-attention-next"
         className="fixed bottom-6 left-1/2 z-40 w-[min(40rem,calc(100vw-2rem))] -translate-x-1/2 rounded-xl bg-ink-800 p-4
                    shadow-depth ring-1 ring-line">
      <div className="flex items-start gap-3">
        <span className={`mt-1.5 inline-block h-2 w-2 shrink-0 ${it.tone === "bad" ? "rotate-45 rounded-[1px]" : "rounded-full"} ${TONE_BG[it.tone]}`}
              aria-hidden="true" />
        <div className="min-w-0 flex-1 text-sm">
          <p className="text-fg">{it.text}</p>
          <p className="mt-1 text-fg-muted"><span className="font-medium text-fg">What to do: </span>{it.next}</p>
        </div>
        <button type="button" onClick={onClose} aria-label="Close" className="rounded p-0.5 text-fg-subtle hover:text-fg">
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}

/** The few things to look at first, worst and biggest first; green when there is nothing. The rest open in place.
 *  ``scope``: the window and its comparison ("Jan–Oct 2026 vs Jan–Oct 2025"), said first. */
export function NeedsAttention({ items, clear, copy, scope }: {
  items: AttentionItem[]; clear: string; copy: AiRoiCopy; scope?: string;
}) {
  const D = useTerms(copy);
  const [all, setAll] = useState(false);
  const [open, setOpen] = useState<AttentionItem | null>(null);     // the line whose next step shows
  const undo = useRef<() => void>(() => {});
  const close = useCallback(() => { undo.current(); undo.current = () => {}; setOpen(null); }, []);
  useEffect(() => () => undo.current(), []);                         // leaving the tab: no row stays marked
  const go = (it: AttentionItem) => {
    undo.current();
    undo.current = focusOn(it);
    setOpen(it.next ? it : null);
  };
  const shown = all ? items : items.slice(0, MAX_ITEMS);
  const more = items.length - Math.min(items.length, MAX_ITEMS);
  if (!items.length) {
    return (
      <div className="tile ring-1 ring-line flex items-center gap-2 px-5 py-3 text-sm text-signal-good" data-testid="ai-roi-attention">
        <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
        <span>
          {scope && <><span className="font-semibold" data-testid="ai-roi-attention-window">{scope}</span> · </>}
          {clear}
        </span>
      </div>
    );
  }
  return (
    <section className="tile ring-1 ring-line px-5 py-3" data-testid="ai-roi-attention" aria-label="Needs attention">
      <h3 className="flex items-center gap-2 text-[11px] uppercase tracking-wide text-fg-subtle">
        <AlertTriangle className="h-3.5 w-3.5 text-signal-warn" aria-hidden="true" /> Needs attention
        <InfoTip def={D.needs_attention} />
        {scope && <span className="text-xs normal-case tracking-normal font-semibold text-fg"
                        data-testid="ai-roi-attention-window">· {scope}</span>}
      </h3>
      <ul className="mt-2 grid grid-cols-1 gap-x-6 gap-y-1.5 lg:grid-cols-2">
        {shown.map((it, i) => (
          <li key={`${i}-${it.text}`} className="flex items-start gap-2 text-sm" data-tone={it.tone}>
            {/* shape as well as colour: a triangle for at risk, a dot for watch */}
            <span className={`mt-1.5 inline-block h-2 w-2 shrink-0 ${it.tone === "bad" ? "rotate-45 rounded-[1px]" : "rounded-full"} ${TONE_BG[it.tone]}`}
                  aria-hidden="true" />
            <span className="sr-only">{it.tone === "bad" ? "At risk: " : "Watch: "}</span>
            <button type="button" className="text-left text-fg hover:underline underline-offset-2" onClick={() => go(it)}>
              {it.text}
            </button>
          </li>
        ))}
      </ul>
      {more > 0 && (
        <button type="button" className="mt-1 text-xs text-fg-subtle hover:text-fg hover:underline underline-offset-2"
                aria-expanded={all} onClick={() => setAll(!all)} data-testid="ai-roi-attention-more">
          {all ? "Show fewer" : `Show ${more} more`}
        </button>
      )}
      {open && <NextStep it={open} onClose={close} />}
    </section>
  );
}
