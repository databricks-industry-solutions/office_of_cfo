import { useCallback, useEffect, useId, useRef, useState, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import { Info } from "lucide-react";
import type { Definition } from "../../lib/aiRoiTerms";

/** An ⓘ next to a label: its definition on hover or keyboard focus. The text is always in the DOM for
 *  screen readers; the visible bubble is portalled, so scrolling tables never clip it. Nothing until the
 *  definitions are loaded. */
export function InfoTip({ def }: { def: Definition }) {
  const id = useId();
  const ref = useRef<HTMLButtonElement>(null);
  const [pos, setPos] = useState<CSSProperties | null>(null);
  const show = useCallback(() => {
    const r = ref.current?.getBoundingClientRect();
    if (!r) return;
    const left = Math.max(8, Math.min(r.left + r.width / 2 - 150, window.innerWidth - 308));
    const spaceBelow = window.innerHeight - r.bottom;
    const below = spaceBelow > 260 || spaceBelow > r.top;           // long definitions need room
    setPos(below ? { left, top: r.bottom + 6 } : { left, bottom: window.innerHeight - r.top + 6 });
  }, []);
  const hide = useCallback(() => setPos(null), []);
  useEffect(() => {                                                 // the bubble is fixed: never leave it behind
    if (!pos) return;
    window.addEventListener("scroll", hide, true);
    window.addEventListener("resize", hide);
    return () => { window.removeEventListener("scroll", hide, true); window.removeEventListener("resize", hide); };
  }, [pos, hide]);
  if (!def.body) return null;
  return (
    <span className="inline-flex align-middle normal-case tracking-normal" data-term={def.title}>
      <button ref={ref} type="button" aria-label={`About ${def.title}`} aria-describedby={id}
              onMouseEnter={show} onMouseLeave={hide} onFocus={show} onBlur={hide}
              onKeyDown={(e) => { if (e.key === "Escape") hide(); }}
              className="ml-1 rounded text-fg-subtle hover:text-fg focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/40">
        <Info className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
      <span id={id} className="sr-only">{def.body}{def.formula ? ` ${def.formula}` : ""}</span>
      {pos && createPortal(
        <span role="tooltip" style={{ position: "fixed", width: 300, ...pos }}
              className="z-[80] rounded-xl bg-ink-800 p-3 text-xs text-fg-muted shadow-depth ring-1 ring-line">
          <span className="block font-medium text-fg">{def.title}</span>
          <span className="mt-1 block leading-relaxed">{def.body}</span>
          {def.formula && <span className="mt-2 block font-mono text-[11px] text-fg">{def.formula}</span>}
        </span>,
        document.body,
      )}
    </span>
  );
}
