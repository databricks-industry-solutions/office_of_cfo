/** AI ROI colours: seven, each with one meaning, for text, widgets and charts alike (shades of one colour are
 *  the same colour: the light blue of other OpEx is token spend's blue, the greys of evidence are the ink's).
 *
 *  - ink: text, benefits (and their evidence, in lighter greys)    - slate: budget, plan, targets, no judgement
 *  - blue: token spend (lighter: other project OpEx)               - violet: AI CapEx, the investment
 *  - green, amber, red: a judgement only (on plan / watch / at risk), never a data series
 *
 *  Two families never share a colour, so a colour always means one thing: SIGNAL is the judgement, SERIES says
 *  what a figure is. The ink-like series flip with the theme: they are CSS variables (index.css, light and dark
 *  values below). The test keeps every component on this palette.
 */
import { CHART_COLORS } from "./chartPalette";

export const SIGNAL = {
  good: CHART_COLORS.good,     // #4A7A5C  on track, on or above plan, good news
  warn: CHART_COLORS.warn,     // #A6843A  watch, somewhat over plan
  bad: CHART_COLORS.bad,       // #9A5A52  at risk, well over plan, bad news
  none: CHART_COLORS.slate,    // #94A3B8  no judgement (neutral, insufficient data)
} as const;

/** The theme-dependent series, as defined in index.css (`--c-ai-roi-*`); a test keeps the two in step. */
export const SERIES_THEMED = {
  light: { benefits: "#1F2937", attested: "#5B6676", modelled: "#C3C9D2", plan: "#64748B", surface: "#FFFFFF" },
  dark: { benefits: "#E5E7EB", attested: "#A3ACB9", modelled: "#4B5563", plan: "#8B95A5", surface: "#191C22" },
} as const;

/** The seven, in the order the methodology lists them; ``hex`` is the light theme's, ``swatch`` follows the theme. */
export const PALETTE = [
  { key: "ink", hex: "#1F2937", swatch: "var(--c-ai-roi-benefits)",
    meaning: "Text and benefits; lighter greys: attested and modelled evidence" },
  { key: "slate", hex: "#64748B", swatch: "var(--c-ai-roi-plan)",
    meaning: "Budget, plan and targets (dashed); grey: no judgement" },
  { key: "blue", hex: "#3179C9", meaning: "Token spend; lighter: other project OpEx" },
  { key: "violet", hex: "#6E5BC7", meaning: "AI CapEx, the investment" },
  { key: "green", hex: CHART_COLORS.good, meaning: "On track, on or above plan or target" },
  { key: "amber", hex: CHART_COLORS.warn, meaning: "Watch, somewhat off plan" },
  { key: "red", hex: CHART_COLORS.bad, meaning: "At risk, well off plan" },
] as const;

export const SERIES = {
  token: "#3179C9",                          // token spend
  otherOpex: "#9DBDE8",                      // other project OpEx (the same family, lighter)
  capex: "#6E5BC7",                          // AI CapEx: the investment
  benefits: "var(--c-ai-roi-benefits)",      // realised benefits (metered evidence: the same ink)
  attested: "var(--c-ai-roi-attested)",      // benefits signed off by the owner
  modelled: "var(--c-ai-roi-modelled)",      // benefits that are model estimates (always drawn hatched)
  plan: "var(--c-ai-roi-plan)",              // budget and plan (dashed)
  surface: "var(--c-ai-roi-surface)",        // the tile behind a chart (hollow markers, hatching)
} as const;
