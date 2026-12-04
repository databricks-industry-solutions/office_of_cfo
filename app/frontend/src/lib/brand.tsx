import {
  createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode,
} from "react";
import { api, BrandCandidate } from "../api";
import { useBranding, useCompany } from "./deployment";

// The company picked in the top-left brand picker. The picker exists only when the
// deployment has a BRANDFETCH_CLIENT_ID (useBranding); without one, the company is
// always the one named at install.
const BRAND_KEY = "cfo.brand";

export interface Brand {
  name: string;
  domain: string;
  icon: string;
  logo: string;
}

// Brandfetch icon URLs are hotlinked and expire after ~24h, so we persist only the
// customer name + domain and re-resolve the icon on load.
interface StoredBrand {
  name: string;
  domain: string;
}

function readStored(): StoredBrand | null {
  try {
    const raw = localStorage.getItem(BRAND_KEY);
    if (!raw) return null;
    const v = JSON.parse(raw) as Partial<StoredBrand>;
    if (v && typeof v.name === "string" && v.name) {
      return { name: v.name, domain: typeof v.domain === "string" ? v.domain : "" };
    }
  } catch {
    /* ignore */
  }
  return null;
}

interface BrandContextValue {
  brand: Brand | null;
  setBrand: (c: BrandCandidate) => void;
  clearBrand: () => void;
}

const BrandContext = createContext<BrandContextValue | null>(null);

export function BrandProvider({ children }: { children: ReactNode }) {
  const branding = useBranding();
  const [brand, setBrandState] = useState<Brand | null>(() => {
    const s = readStored();
    return s ? { name: s.name, domain: s.domain, icon: "", logo: "" } : null;
  });

  // Re-resolve the (expiring) icon/logo URLs for a persisted brand once branding is on.
  useEffect(() => {
    const s = readStored();
    if (!branding || !s || !s.name) return;
    let cancelled = false;
    api.brandSearch(s.name)
      .then((hits) => {
        if (cancelled || hits.length === 0) return;
        const hit = hits.find((h) => h.domain && h.domain === s.domain) ?? hits[0];
        setBrandState({ name: s.name, domain: s.domain || hit.domain, icon: hit.icon, logo: hit.logo });
      })
      .catch(() => { /* keep the initials fallback */ });
    return () => { cancelled = true; };
  }, [branding]);

  const setBrand = useCallback((c: BrandCandidate) => {
    try {
      localStorage.setItem(BRAND_KEY, JSON.stringify({ name: c.name, domain: c.domain }));
    } catch {
      /* ignore */
    }
    setBrandState({ name: c.name, domain: c.domain, icon: c.icon, logo: c.logo });
  }, []);

  const clearBrand = useCallback(() => {
    try {
      localStorage.removeItem(BRAND_KEY);
    } catch {
      /* ignore */
    }
    setBrandState(null);
  }, []);

  const value = useMemo<BrandContextValue>(
    () => ({ brand, setBrand, clearBrand }),
    [brand, setBrand, clearBrand]);

  return <BrandContext.Provider value={value}>{children}</BrandContext.Provider>;
}

export function useBrand(): BrandContextValue {
  const ctx = useContext(BrandContext);
  if (!ctx) throw new Error("useBrand must be used within a BrandProvider");
  return ctx;
}

/** The company the demo is about: the picked one when branding is on and something
 *  is picked, otherwise the company named at install ("" when neither). */
export function activeCompany(branding: boolean, brand: Brand | null, installed: string): string {
  return (branding && brand?.name) || installed;
}

/** The current company for the top bar and for benchmarking peers. */
export function useActiveCompany(): string {
  const { brand } = useBrand();
  return activeCompany(useBranding(), brand, useCompany());
}
