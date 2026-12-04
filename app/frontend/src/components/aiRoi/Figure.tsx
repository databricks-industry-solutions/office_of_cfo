import type { AiRoiValue } from "../../api";
import { cn } from "../../lib/cn";
import { fmtUsd, ratioDisplay } from "../../lib/aiRoiFormat";

export const moneyOf = (v: AiRoiValue) => fmtUsd(v.value);

/** A gated value: n/a always with its reason; a low-base ratio greyed, with the reason on hover. */
export function Figure({ v, fmt, className }: {
  v: AiRoiValue;
  fmt?: (v: AiRoiValue) => string;
  className?: string;
}) {
  const d = ratioDisplay(v, fmt);
  if (d.tone === "na") {
    return (
      <span className={cn("text-fg-muted", className)} title={d.title} data-na="true">
        n/a <span className="text-[11px] font-normal text-fg-subtle">({d.label})</span>
      </span>
    );
  }
  return (
    <span className={cn("num", d.tone === "low_base" && "text-fg-subtle underline decoration-dotted", className)}
          title={d.title} data-low-base={d.tone === "low_base" || undefined}>
      {d.text}
    </span>
  );
}
