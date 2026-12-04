import { readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { PALETTE, SERIES, SERIES_THEMED, SIGNAL } from "./aiRoiPalette";

function hsl(hex: string): [number, number, number] {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2, d = max - min;
  if (!d) return [0, 0, l];
  const s = d / (1 - Math.abs(2 * l - 1));
  const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [(h * 60 + 360) % 360, s, l];
}

const hueGap = (a: number, b: number) => Math.min(Math.abs(a - b), 360 - Math.abs(a - b));
const SRC = join(dirname(fileURLToPath(import.meta.url)), "..");

describe("AI ROI colours", () => {
  it("never use a judgement colour for a data series", () => {
    const signals = [SIGNAL.good, SIGNAL.warn, SIGNAL.bad].map(hsl);
    const hexes = { ...Object.fromEntries(Object.entries(SERIES).filter(([, v]) => v.startsWith("#"))),
      ...Object.fromEntries(Object.entries(SERIES_THEMED.light).map(([k, v]) => [`light.${k}`, v])),
      ...Object.fromEntries(Object.entries(SERIES_THEMED.dark).map(([k, v]) => [`dark.${k}`, v])) };
    for (const [name, hex] of Object.entries(hexes)) {
      const [h, s] = hsl(hex);
      if (s < 0.2) continue;                                            // greys and near-black: not a hue
      for (const [sh] of signals) expect(hueGap(h, sh), name).toBeGreaterThan(60);
    }
    for (const v of Object.values(SIGNAL)) expect(Object.values(hexes)).not.toContain(v);
  });

  it("flip with the theme: index.css defines every themed series, light and dark", () => {
    const css = readFileSync(join(SRC, "index.css"), "utf8");
    const [light, dark] = [css.indexOf(":root"), css.indexOf(".dark {")];
    for (const [theme, at] of [["light", light], ["dark", dark]] as const) {
      const block = css.slice(at, css.indexOf("}", at));
      for (const [k, v] of Object.entries(SERIES_THEMED[theme])) {
        expect(block, `${theme} ${k}`).toContain(`--c-ai-roi-${k}: ${v};`);
      }
    }
    // the light benefits ink is readable on the light tile, the dark one on the dark tile
    const lum = (hex: string) => hsl(hex)[2];
    expect(lum(SERIES_THEMED.dark.benefits) - lum(SERIES_THEMED.dark.surface)).toBeGreaterThan(0.6);
    expect(lum(SERIES_THEMED.light.surface) - lum(SERIES_THEMED.light.benefits)).toBeGreaterThan(0.6);
  });

  it("keep the module's components on the palette (no direct judgement or series colours)", () => {
    const dirs = ["components/aiRoi", "pages/aiRoi"];
    const banned = [
      /CHART_COLORS\.(good|warn|bad|slate|seriesA|seriesB|seriesC|accent|series\d|other)\b/,   // through the palette
      /#[0-9A-Fa-f]{3,8}\b/,                                                                     // no colour literals
      /\b(text|bg|border|ring|fill|stroke|from|to|outline|decoration)-(red|green|amber|yellow|blue|sky|indigo|violet|purple|emerald|teal|cyan|orange|rose|pink|slate|gray|zinc|neutral|stone|lime|fuchsia)-\d/,
    ];
    for (const d of dirs) {
      for (const f of readdirSync(join(SRC, d)).filter((n) => n.endsWith(".tsx") && !n.includes(".test."))) {
        const src = readFileSync(join(SRC, d, f), "utf8");
        for (const b of banned) expect(src, `${d}/${f}: ${b}`).not.toMatch(b);
      }
    }
  });

  it("are seven, and every colour the module draws with is one of them or a shade of one", () => {
    expect(PALETTE).toHaveLength(7);
    const hues = PALETTE.map((c) => ({ key: c.key, hsl: hsl(c.hex) }));
    // a shade keeps its colour's hue and saturation and changes its lightness; a plain grey is a shade of ink
    const family = (hex: string) => {
      const [h, s] = hsl(hex);
      if (s < 0.08) return "ink";
      const d = (c: (typeof hues)[number]) => (hueGap(h, c.hsl[0]) / 15) ** 2 + ((s - c.hsl[1]) / 0.15) ** 2;
      const near = [...hues].sort((a, b) => d(a) - d(b))[0];
      return d(near) <= 1 ? near.key : `off-palette ${hex}`;
    };
    const used = [...Object.values(SERIES), ...Object.values(SIGNAL), ...Object.values(SERIES_THEMED.light),
      ...Object.values(SERIES_THEMED.dark)].filter((v) => v.startsWith("#"));
    for (const hex of used) expect(family(hex), hex).not.toMatch(/^off-palette/);
    expect(family(SERIES.token)).toBe("blue");
    expect(family(SERIES.otherOpex)).toBe("blue");                   // a lighter blue: the same colour
    expect(family(SERIES.capex)).toBe("violet");
  });
});
