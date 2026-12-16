import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { AiRoiMixSimulation, AiRoiSpendV2, AiRoiTierRow } from "../../api";
import { DEFAULT_SELECTION } from "../../lib/aiRoiFormat";
import { getOverlay } from "../../lib/industries";
import { MixResult, MixSimulatorView, mixPending } from "./MixSimulator";
import { ModelMix } from "./ModelMix";
import { SpendByProvider } from "./SpendByProvider";

const COPY = getOverlay("software").aiRoi;
const BASE = {
  available: true as const,
  selection: { ...DEFAULT_SELECTION, period: "2026-06", close_period: "2026-06", first_period: "2024-07" },
  months: { actual: ["2026-01", "2026-02"], forecast: [], compare: [] },
  missing_months: { actual: [], compare: [] }, units: { money: "USD" },
};
const FABLE = { model: "databricks-claude-fable-5-1", provider: "anthropic", provider_name: "Anthropic",
  tier: "premium" as const, spend: 30_000, usd_per_mtok: 17.24 };
const HAIKU = { model: "claude-haiku-5-5", provider: "anthropic", provider_name: "Anthropic",
  tier: "economy" as const, spend: 2_000, usd_per_mtok: 0.18 };
const OSS = { model: "databricks-gpt-oss-120b", provider: "openai", provider_name: "OpenAI",
  tier: "economy" as const, spend: 60_000, usd_per_mtok: 0.24 };

function tier(t: AiRoiTierRow["tier"], over: Partial<AiRoiTierRow> = {}): AiRoiTierRow {
  return { tier: t, spend: 0, share: { value: 0 }, tokens: 0, token_share: { value: 0 }, usd_per_mtok: null,
    pt_spend: 0, models: [], ...over };
}

function spend(over: Partial<AiRoiSpendV2> = {}): AiRoiSpendV2 {
  return {
    ...BASE,
    by_provider: [
      { provider: "openai", provider_name: "OpenAI", spend: 60_000, share: { value: 0.6522 }, tokens: 250_000_000_000,
        usd_per_mtok: 0.24, billed_via: [{ channel: "databricks", spend: 60_000, share: { value: 1 } }], models: [OSS] },
      { provider: "anthropic", provider_name: "Anthropic", spend: 32_000, share: { value: 0.3478 }, tokens: 1_000_000,
        usd_per_mtok: 9.5, billed_via: [{ channel: "databricks", spend: 30_000, share: { value: 0.9375 } },
          { channel: "direct", spend: 2_000, share: { value: 0.0625 } }], models: [FABLE, HAIKU] },
    ],
    by_tier: [
      tier("economy", { spend: 62_000, share: { value: 0.6739 }, token_share: { value: 0.99 }, usd_per_mtok: 0.24,
        pt_spend: 20_000, models: [OSS, HAIKU] }),
      tier("mid"),
      tier("premium", { spend: 30_000, share: { value: 0.3261 }, token_share: { value: 0.0069 }, usd_per_mtok: 17.24,
        models: [FABLE] }),
    ],
    mix_baseline: { economy: 0.99, mid: 0, premium: 0.01 },
    mix_bands: { economy_max: 2, premium_min: 10 },
    ...over,
  } as AiRoiSpendV2;
}

describe("spend by provider", () => {
  it("lists each maker with its spend, share, billing channels and models", () => {
    const html = renderToStaticMarkup(<SpendByProvider s={spend()} copy={COPY} />);
    expect(html.indexOf("OpenAI")).toBeLessThan(html.indexOf("Anthropic"));     // largest first, as the API sends
    expect(html).toContain("$32K");
    expect(html).toContain("Databricks $30K (94%)");
    expect(html).toContain("Direct $2.0K (6%)");
    expect(html).toContain("databricks-claude-fable-5-1");
    expect(html).toContain("Premium");
    expect(html).toContain('data-channel="direct"');
  });

  it("says when there is no token spend", () => {
    expect(renderToStaticMarkup(<SpendByProvider s={spend({ by_provider: [] })} copy={COPY} />))
      .toContain("No token spend in this window.");
  });
});

describe("the model mix", () => {
  it("shows each tier's share of the spend, with its band, and no tokens bar", () => {
    const html = renderToStaticMarkup(<ModelMix s={spend()} copy={COPY} />);
    expect(html).toContain("Economy");
    expect(html).toContain("up to $2.00/M");
    expect(html).toContain("$10.00/M and above");
    expect(html).not.toContain("0.69%");                                        // premium: tokens, not shown
    expect(html).not.toContain("ai-roi-mix-premium-tokens");
    expect(html).toContain("33%");                                              // premium: spend
    expect(html).toContain("$20K dedicated capacity");
    expect(html).toContain("No models in this tier");                           // mid-range is empty
    expect(html).not.toContain("Unknown model");
  });

  it("shows the unknown tier only when there is some", () => {
    const s = spend();
    const html = renderToStaticMarkup(<ModelMix s={{ ...s, by_tier: [...(s.by_tier ?? []), tier("unknown", { spend: 700 })] }}
                                                copy={COPY} />);
    expect(html).toContain("Unknown model");
  });
});

describe("the mix simulator", () => {
  const view = (priced: ("economy" | "mid" | "premium")[], mix = { economy: 0.99, mid: 0, premium: 0.01 }) =>
    renderToStaticMarkup(<MixSimulatorView mix={mix} baseline={{ economy: 0.99, mid: 0, premium: 0.01 }} priced={priced}
      rates={{ economy: 0.24, mid: null, premium: 17.24 }} copy={COPY} onChange={() => {}} onReset={() => {}} />);

  it("disables a tier with no price and says why, linked to the slider", () => {
    const html = view(["economy", "premium"]);
    expect(html).toMatch(/data-tier="mid" data-disabled="true"/);
    expect(html).toContain("No model in this tier has tokens");
    expect(html).toContain("at $17.24/M");
    expect(html).toMatch(/id="ai-roi-mix-slider-mid"[^>]*aria-describedby="ai-roi-mix-slider-mid-note"/);
  });

  it("moves in tenths of a percent, for a premium tier under 1% of the tokens", () => {
    const html = view(["economy", "premium"], { economy: 0.994, mid: 0, premium: 0.006 });
    expect(html).toContain("0.6%");
    expect(html).toMatch(/max="1000"/);
    expect(html).toMatch(/id="ai-roi-mix-slider-premium"[^>]*value="6"/);
  });

  it("can't move anything when only one tier has a price", () => {
    const html = view(["economy"], { economy: 1, mid: 0, premium: 0 });
    expect(html).toMatch(/data-tier="economy" data-disabled="true"/);
    expect(html).toContain("The only tier with a price");
  });

  it("dims the last result while a new mix is on its way", () => {
    const base = { economy: 0.99, mid: 0, premium: 0.01 };
    const moved = { economy: 1, mid: 0, premium: 0 };
    expect(mixPending(base, null, base, false)).toBe(false);          // today's mix, answered
    expect(mixPending(moved, null, base, false)).toBe(true);          // moved, not asked yet (debounce)
    expect(mixPending(moved, moved, base, true)).toBe(true);          // asked, the answer on its way
    expect(mixPending(moved, moved, base, false)).toBe(false);        // answered
    const html = renderToStaticMarkup(<MixSimulatorView mix={moved} baseline={base} priced={["economy", "premium"]}
      rates={{ economy: 0.24, premium: 17.24 }} copy={COPY} onChange={() => {}} onReset={() => {}} pending
      note="Actual months to date (Jan–Sep 2026): the forecast has no model, so it is left out."><p>result</p></MixSimulatorView>);
    expect(html).toMatch(/data-pending="true"/);
    expect(html).toContain("Actual months to date (Jan–Sep 2026)");
  });

  it("offers the largest single move, and a way to try it", () => {
    const move = { from: "premium" as const, to: "mid" as const, saving: 7_800, saving_share: { value: 0.048 },
                   mix: { economy: 0.99, mid: 0.01, premium: 0 } };
    const html = renderToStaticMarkup(<MixSimulatorView mix={{ economy: 0.99, mid: 0, premium: 0.01 }}
      baseline={{ economy: 0.99, mid: 0, premium: 0.01 }} priced={["economy", "mid", "premium"]}
      rates={{ economy: 0.24, mid: 3.86, premium: 17.24 }} copy={COPY} onChange={() => {}} onReset={() => {}}
      move={move} onTry={() => {}} />);
    expect(html).toContain("premium tokens on mid-range would");
    expect(html).toContain("save $7.8K (5% of token spend)");
    expect(html).toContain(">Try it</button>");
  });

  it("can reset only once the mix has moved", () => {
    expect(view(["economy", "premium"])).toMatch(/<button[^>]*disabled=""[^>]*>Reset to today/);
    expect(view(["economy", "premium"], { economy: 1, mid: 0, premium: 0 })).not.toMatch(/disabled=""[^>]*>Reset/);
  });

  it("states the result against today, with its assumptions", () => {
    const r: AiRoiMixSimulation = {
      ...BASE, simulated: true, held_spend: 20_000,
      token_spend: { baseline: 92_000, scenario: 62_600, delta: -29_400, delta_share: { value: -0.3196 } },
      benefits: 300_000, rotu: { baseline: { value: 2.2609 }, scenario: { value: 3.7923 } },
      net_token_return: { baseline: 208_000, scenario: 237_400 },
      net_ai_return: { baseline: { value: 150_000 }, scenario: { value: 179_400 } },
      assumptions: ["mix_assumption_prices", "mix_assumption_quality", "mix_assumption_pt", "mix_assumption_volume"],
    };
    const html = renderToStaticMarkup(<MixResult r={r} copy={COPY} />);
    expect(html).toContain("$63K");
    expect(html).toContain("$29K (32%) lower");
    expect(html).toContain("+379%");
    expect(html).toContain("Same benefits:");
    expect(html).toContain("Dedicated capacity:");
    expect(html).toContain("$20K of the window");
    expect(html).toContain("Net AI return");                                    // the headline's figure, not a third
    expect(html).toContain("$179K");
    expect(html).not.toContain("Net token return");
    const na = { value: null, na: "low_project_cost_coverage" as const };
    expect(renderToStaticMarkup(<MixResult r={{ ...r, net_ai_return: { baseline: na, scenario: na } }} copy={COPY} />))
      .not.toContain("$179K");
  });
});
