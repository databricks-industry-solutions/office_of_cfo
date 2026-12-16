import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Persona, Session } from "../api";
import Entrance from "./Entrance";

const personas = [
  {
    id: "cfo",
    label: "CFO",
    title: "Chief Financial Officer",
    description: "Consolidated KPIs across every geography.",
    default_page: "executive",
    pages: ["executive"],
    scope_type: "consolidated",
    scope_locked: true,
    can_post: false,
  },
  {
    id: "controller",
    label: "Controller",
    title: "Regional Controller",
    description: "Close readiness and variance analysis.",
    default_page: "dashboard",
    pages: ["dashboard"],
    scope_type: "region",
    scope_locked: false,
    can_post: true,
  },
  {
    id: "accountant",
    label: "Accountant",
    title: "Accountant",
    description: "Transactional workbench.",
    default_page: "tasks",
    pages: ["tasks"],
    scope_type: "legal_entity",
    scope_locked: false,
    can_post: true,
  },
] satisfies Persona[];

describe("Entrance", () => {
  it("renders the login card, SSO, and a button for every persona", () => {
    const html = renderToStaticMarkup(
      <Entrance personas={personas} savedId="cfo" onEnter={() => {}} />,
    );

    expect(html).toContain('data-testid="entrance-wordmark"');
    expect(html).toContain("Office");
    expect(html).toContain("of the");
    expect(html).toContain("CFO");
    expect(html).not.toContain("h-2 w-2 rounded-full");
    expect(html).toContain("Welcome back");
    expect(html).toContain("Sign in to access your financial operating system.");
    expect(html).not.toContain("Secure access for authorized finance teams.");
    expect(html).toContain("Forgot password?");
    expect(html).toContain("Continue with Microsoft");
    expect(html).toContain("Sign in");
    expect(html).toContain("CFO");
    expect(html).toContain("Controller");
    expect(html).toContain("Accountant");
    expect(html).toContain('type="email"');
    expect(html).toContain('type="password"');
    expect(html).toContain('data-testid="entrance-signal-network"');
    expect(html).not.toContain("entrance-grid");
  });

  it("shows a loading state before personas arrive", () => {
    const html = renderToStaticMarkup(
      <Entrance personas={[]} savedId={null} onEnter={() => {}} />,
    );

    expect(html).toContain("Loading roles");
    expect(html).toContain('role="status"');
  });

  it("offers a retry when roles cannot be loaded", () => {
    const html = renderToStaticMarkup(
      <Entrance
        personas={[]}
        savedId={null}
        loadError="Roles are temporarily unavailable."
        onEnter={() => {}}
        onRetry={() => {}}
      />,
    );

    expect(html).toContain("Unable to load roles");
    expect(html).toContain("Try again");
    expect(html).not.toContain("Loading roles");
  });
});

const ssoSession = (roles: string[]): Session => ({
  mode: "sso",
  data_identity: "user",
  signed_in: true,
  email: "ana.lopez@example.com",
  name: "Ana Lopez",
  roles,
  role_source: roles.length ? "groups" : "none",
  role_groups: { cfo: ["ocfo-cfo"], controller: ["ocfo-controller"], accountant: ["ocfo-accountant"] },
});

describe("Entrance with SSO", () => {
  it("shows who is signed in and only their roles, no password form", () => {
    const html = renderToStaticMarkup(
      <Entrance personas={[personas[1]]} savedId={null} session={ssoSession(["controller"])} onEnter={() => {}} />,
    );

    expect(html).toContain("Welcome, Ana");
    expect(html).toContain("ana.lopez@example.com");
    expect(html).toContain('data-testid="entrance-signed-in"');
    expect(html).toContain("Your role");
    expect(html).toContain("Controller");
    expect(html).not.toContain(">Accountant<");
    expect(html).not.toContain('type="password"');
    expect(html).not.toContain("Continue with Microsoft");
  });

  it("tells a user without a role which groups grant one", () => {
    const html = renderToStaticMarkup(
      <Entrance personas={[]} savedId={null} session={ssoSession([])} onEnter={() => {}} />,
    );

    expect(html).toContain("No Office of the CFO role yet");
    expect(html).toContain("ocfo-controller");
    expect(html).not.toContain("Loading roles");
  });

  it("shows a neutral loading card while the sign-in is resolved", () => {
    const html = renderToStaticMarkup(
      <Entrance personas={[]} savedId={null} sessionLoading onEnter={() => {}} />,
    );

    expect(html).toContain("Signing in");
    expect(html).not.toContain('type="password"');
  });
});
