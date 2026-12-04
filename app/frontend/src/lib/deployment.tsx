import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "../api";
import { INDUSTRIES, Industry } from "./industries";

// What the demo was installed with (scripts/setup.py --company / --industries),
// served from /api/deployment. Until the request returns (or when it fails) the
// company is empty, which falls back to the generic "Office of the CFO" name, every
// industry counts as installed, and branding is off. `branding` is on only when the
// deployment has a BRANDFETCH_CLIENT_ID: the top bar then offers a company picker.
export interface Deployment {
  company: string;
  industries: Industry[];
  branding: boolean;
}

const DEFAULTS: Deployment = { company: "", industries: INDUSTRIES, branding: false };
export const DeploymentContext = createContext<Deployment>(DEFAULTS);

export function DeploymentProvider({ children }: { children: ReactNode }) {
  const [deployment, setDeployment] = useState<Deployment>(DEFAULTS);

  useEffect(() => {
    let cancelled = false;
    api.deployment()
      .then((d) => {
        if (cancelled) return;
        const installed = INDUSTRIES.filter((i) => (d.industries ?? []).includes(i));
        setDeployment({
          company: (d.company ?? "").trim(),
          industries: installed.length > 0 ? installed : INDUSTRIES,
          branding: d.branding === true,
        });
      })
      .catch(() => { /* keep the defaults */ });
    return () => { cancelled = true; };
  }, []);

  return <DeploymentContext.Provider value={deployment}>{children}</DeploymentContext.Provider>;
}

/** Configured company name, or "" when none is set. */
export function useCompany(): string {
  return useContext(DeploymentContext).company;
}

/** Industries this deployment installed, in the canonical order. */
export function useInstalledIndustries(): Industry[] {
  return useContext(DeploymentContext).industries;
}

/** Whether the Brandfetch company picker is on (BRANDFETCH_CLIENT_ID is set). */
export function useBranding(): boolean {
  return useContext(DeploymentContext).branding;
}
