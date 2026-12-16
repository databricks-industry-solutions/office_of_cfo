/** AI ROI v2 "Needs attention": the few things a CFO should look at first, ranked by money at stake. The server
 *  decides what goes in (``ai_roi_engine/attention.py``); the browser fills in the industry's words, merges a tab's
 *  lists and ranks them. */
import type { AiRoiAttentionItem } from "../api";
import { fillCopy } from "./aiRoiCopy";
import type { AiRoiCopy } from "./industries";

export interface AttentionItem {
  tone: "bad" | "warn";
  text: string;
  amount: number;              // money at stake, for the ranking
  target: string;              // data-testid of the panel with the detail
  key?: string | null;         // the row in it (a project, bucket or benefit type)
  next?: string;               // what to do about it, in the industry's words
}

export const MAX_ITEMS = 4;

export function rank(items: AttentionItem[]): AttentionItem[] {
  return [...items].sort((a, b) => (a.tone === b.tone ? b.amount - a.amount : a.tone === "bad" ? -1 : 1));
}

/** A tab's attention: its payloads' lists (a missing payload adds nothing), in the industry's words, ranked. */
export function attentionOf(lists: (AiRoiAttentionItem[] | null | undefined)[], copy: AiRoiCopy): AttentionItem[] {
  return rank(lists.flatMap((l) => l ?? []).map((i) => ({
    tone: i.tone, amount: i.amount, target: i.target, text: fillCopy(i.text, copy), key: i.key,
    next: i.next ? fillCopy(i.next, copy) : undefined,
  })));
}
