/** AI ROI model mix: tier and channel labels, the price format, and the simulator's linked sliders. The tiers,
 *  their price lines and every figure come from the API (``ai_roi_engine/mix.py``); nothing is computed here but
 *  how the sliders move together. */
import type { AiRoiPricedTier, AiRoiTier } from "../api";
import { monthsLabel } from "./aiRoiFormat";

export const PRICED_TIERS: AiRoiPricedTier[] = ["economy", "mid", "premium"];

export const TIER_LABEL: Record<AiRoiTier, string> = {
  economy: "Economy", mid: "Mid-range", premium: "Premium", unknown: "Unknown model",
};

export const CHANNEL_LABEL: Record<"databricks" | "direct", string> = { databricks: "Databricks", direct: "Direct" };

/** USD per million tokens, to the cent as the tier lines are written: "$0.24/M", "$3.60/M", "$18.00/M"; "—" for
 *  none. */
export function fmtRate(v: number | null | undefined): string {
  if (v == null) return "—";
  return `$${v.toFixed(2)}/M`;
}

/** A tier's price band in words, from the deploy-time lines (USD per million tokens). */
export function bandLabel(tier: AiRoiTier, bands: { economy_max: number; premium_min: number } | undefined): string {
  if (!bands || tier === "unknown") return "";
  const lo = fmtRate(bands.economy_max), hi = fmtRate(bands.premium_min);
  return tier === "economy" ? `up to ${lo}` : tier === "premium" ? `${hi} and above` : `${lo} to ${hi}`;
}

/** In a window with forecast months the mix covers the actual months only (the forecast has no model): say so. */
export function toDateNote(s: { mix_to_date?: boolean; mix_months?: string[] }): string | null {
  if (!s.mix_to_date) return null;
  const months = monthsLabel(s.mix_months ?? []);
  return `Actual months to date${months ? ` (${months})` : ""}: the forecast has no model, so it is left out.`;
}

/** A token share with the precision a small tier needs: "0.6%", "94.1%". */
export function fmtMixShare(v: number): string {
  return `${(Math.round(v * 1000) / 10).toFixed(1)}%`;
}

export type Mix = Record<AiRoiPricedTier, number>;

/** Set one tier's share; the other enabled tiers take up the difference in proportion to their shares (equally
 *  when they have none), disabled tiers stay at 0, and the mix always adds up to 1 (to 4 decimals). */
export function rebalance(mix: Mix, tier: AiRoiPricedTier, value: number, enabled: AiRoiPricedTier[]): Mix {
  const others = enabled.filter((t) => t !== tier);
  if (!enabled.includes(tier) || others.length === 0) return mix;
  const v = Math.min(1, Math.max(0, value));
  const rest = 1 - v;
  const sum = others.reduce((a, t) => a + mix[t], 0);
  const next: Mix = { economy: 0, mid: 0, premium: 0 };
  next[tier] = round4(v);
  for (const t of others) next[t] = round4(sum > 0 ? (mix[t] / sum) * rest : rest / others.length);
  // rounding: the largest of the others takes the residual, so the shares add up exactly
  const residual = round4(1 - PRICED_TIERS.reduce((a, t) => a + next[t], 0));
  if (residual !== 0) {
    const big = others.reduce((a, t) => (next[t] > next[a] ? t : a), others[0]);
    next[big] = round4(Math.max(0, next[big] + residual));
  }
  return next;
}

export function sameMix(a: Mix, b: Mix): boolean {
  return PRICED_TIERS.every((t) => Math.abs(a[t] - b[t]) < 5e-5);
}

function round4(x: number): number {
  return Math.round(x * 1e4) / 1e4;
}
