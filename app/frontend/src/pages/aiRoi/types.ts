import type { AiRoiOptions, AiRoiSelection } from "../../api";
import type { PageId } from "../../nav";

export type AiRoiTabId = Extract<PageId, "ai-roi-overview" | "ai-roi-spend" | "ai-roi-benefits" | "ai-roi-claims">;

/** What every AI ROI tab gets from the module. */
export interface AiRoiTabProps {
  sel: AiRoiSelection;
  /** Display month the window ends in (the global period, kept within the module's months). */
  period: string;
  options: AiRoiOptions;
  /** The hash query (selection plus the tab's own keys) and a way to change it. */
  query: string;
  onQuery: (query: string) => void;
  /** The persona may sign off benefit claims (Controller or CFO; as the API's `may_sign_off`). */
  canApprove?: boolean;
  /** The persona's label, as the API records who did what (four eyes: not on a claim one entered). */
  actor?: string;
}
