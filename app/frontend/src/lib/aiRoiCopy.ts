/** AI ROI v2: the server's texts in the industry's words. The server fills the parameters; the overlay owns the
 *  copy, so the texts come with placeholders the browser fills here (``explain.fill_copy`` on the server). */
import type { AiRoiCopy } from "./industries";

/** ``{group}`` (the grouping, lower case), ``{Group}``, ``{groups}``, ``{customer_facing}``, ``{bucket.<key>}``
 *  and ``{benefit_type.<key>}`` (``|lower`` for lower case; the key itself where the industry has no label).
 *  Anything else in braces is left as it is. */
export function fillCopy(text: string, copy: AiRoiCopy): string {
  return text.replace(/\{([A-Za-z_]+)(?:\.([^{}|]+)(?:\|(lower))?)?\}/g, (all, kind: string, key?: string, mod?: string) => {
    if (key == null) {
      if (kind === "group") return copy.groupingLabel.toLowerCase();
      if (kind === "Group") return copy.groupingLabel;
      if (kind === "groups") return copy.groupingNoun;
      if (kind === "customer_facing") return copy.customerFacingLabel;
      return all;
    }
    if (kind !== "bucket" && kind !== "benefit_type") return all;
    const labels: Record<string, string> = kind === "bucket" ? copy.bucketLabels : copy.benefitTypeLabels;
    const out = labels[key] ?? key;
    return mod === "lower" ? out.toLowerCase() : out;
  });
}
