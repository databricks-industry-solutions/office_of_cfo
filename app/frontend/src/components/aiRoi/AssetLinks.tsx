import { ExternalLink } from "lucide-react";
import type { AiRoiOptions } from "../../api";

const LINK = "inline-flex items-center gap-1.5 rounded-lg border border-line bg-transparent px-3 py-1.5 text-xs "
  + "font-medium text-fg-muted transition hover:bg-black/[0.04] hover:text-fg";

/** The industry's Genie space and AI/BI dashboard on the same metric view; the API sends them once they are live. */
export function AssetLinks({ links }: { links: AiRoiOptions["links"] }) {
  if (!links) return null;
  const items = [
    ["genie", links.genie, "Ask Genie", "Ask questions about AI spend and benefits in Genie"],
    ["dashboard", links.dashboard, "Dashboard", "Open the AI ROI dashboard"],
  ] as const;
  return (
    <div className="flex items-center gap-2" data-testid="ai-roi-asset-links">
      {items.map(([key, href, label, title]) => href && (
        <a key={key} href={href} target="_blank" rel="noopener noreferrer" className={LINK} title={title}
           data-link={key}>
          {label}<ExternalLink className="h-3.5 w-3.5 opacity-70" aria-hidden="true" />
          <span className="sr-only"> (opens in a new tab)</span>
        </a>
      ))}
    </div>
  );
}
