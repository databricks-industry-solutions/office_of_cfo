import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { BrandLogo } from "../components/TopNav";
import { activeCompany, BrandProvider } from "./brand";
import { DeploymentContext, type Deployment } from "./deployment";
import { INDUSTRIES } from "./industries";

const picked = { name: "Picked Co", domain: "picked.example", icon: "", logo: "" };

function renderBrand(deployment: Partial<Deployment>): string {
  const value: Deployment = { company: "Acme", industries: INDUSTRIES, branding: false, ...deployment };
  return renderToStaticMarkup(
    <DeploymentContext.Provider value={value}>
      <BrandProvider>
        <BrandLogo />
      </BrandProvider>
    </DeploymentContext.Provider>,
  );
}

describe("activeCompany", () => {
  it("is the company named at install when branding is off, even with a stored pick", () => {
    expect(activeCompany(false, picked, "Acme")).toBe("Acme");
  });

  it("is the picked company when branding is on", () => {
    expect(activeCompany(true, picked, "Acme")).toBe("Picked Co");
  });

  it("falls back to the installed company until something is picked", () => {
    expect(activeCompany(true, null, "Acme")).toBe("Acme");
    expect(activeCompany(true, null, "")).toBe("");
  });
});

describe("BrandLogo", () => {
  it("has no picker when branding is off", () => {
    const html = renderBrand({ branding: false });
    expect(html).toContain("Acme");
    expect(html).not.toContain("Set customer logo");
  });

  it("is the picker, showing the installed company, when branding is on", () => {
    const html = renderBrand({ branding: true });
    expect(html).toContain('aria-label="Set customer logo"');
    expect(html).toContain("Acme");
  });
});
