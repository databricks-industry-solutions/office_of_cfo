/** AI ROI v2: the explanations (tips, n/a reasons, Methodology), from the server's registry at the industry's
 *  parameters. The module loads them once per industry with the options and provides them; components read the
 *  tips with ``useTerms(copy)``, in the industry's words. */
import { createContext, useContext, useMemo, type ReactNode } from "react";
import type { AiRoiDefinition, AiRoiDefinitionsV2, AiRoiNa, AiRoiTerm } from "../api";
import { fillCopy } from "./aiRoiCopy";
import type { AiRoiCopy } from "./industries";

export type Definition = AiRoiDefinition;
export type Term = AiRoiTerm;

const Ctx = createContext<AiRoiDefinitionsV2 | null>(null);
let latest: AiRoiDefinitionsV2 | null = null;       // for the plain n/a lookups, and the tests' default

/** The definitions the n/a lookups and an unprovided ``useTerms`` read (the vitest setup sets them). */
export function setDefinitions(d: AiRoiDefinitionsV2 | null): void {
  latest = d;
}

export function DefinitionsProvider({ value, children }: { value: AiRoiDefinitionsV2; children: ReactNode }) {
  latest = value;
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useDefinitions(): AiRoiDefinitionsV2 | null {
  return useContext(Ctx) ?? latest;
}

const EMPTY: Definition = { title: "", body: "" };

/** Every term's tip in the industry's words (empty ones until the definitions are loaded). */
export function termsFor(d: AiRoiDefinitionsV2 | null, copy: AiRoiCopy): Record<Term, Definition> {
  if (!d) return new Proxy({} as Record<Term, Definition>, { get: () => EMPTY });
  return Object.fromEntries(Object.entries(d.terms).map(([k, t]) => [k, {
    title: fillCopy(t.title, copy), body: fillCopy(t.body, copy),
    ...(t.formula ? { formula: fillCopy(t.formula, copy) } : {}),
  }])) as Record<Term, Definition>;
}

export function useTerms(copy: AiRoiCopy): Record<Term, Definition> {
  const d = useDefinitions();
  return useMemo(() => termsFor(d, copy), [d, copy]);
}

/** An n/a reason's short label and its sentence. */
export function naReason(reason: AiRoiNa): { label: string; title: string } | undefined {
  return latest?.na_reasons[reason];
}
