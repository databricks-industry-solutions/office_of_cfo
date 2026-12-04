import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { fmtCompact } from "../api";
import { isChunkError } from "../components/aiRoi/ErrorBoundary";
import { applyWindow } from "../components/aiRoi/PeriodPicker";
import { StackedBar, frame } from "../components/aiRoi/chartKit";
import { rank } from "./aiRoiAttention";
import {
  DEFAULT_SELECTION, aiRoiTabQuery, fmtMoneyChange, fmtShare, fmtUsdTable, selectionFromQuery,
} from "./aiRoiFormat";

describe("the selection travels with the CFO", () => {
  const q = "scope_type=region&scope_id=EMEA&window=qtd&compare=prior&by=matrix";
  it("between AI ROI tabs, without the tab's own keys", () => {
    expect(aiRoiTabQuery(true, q, true, "", undefined)).toBe("scope_type=region&scope_id=EMEA&window=qtd&compare=prior");
  });
  it("back into the module from another one", () => {
    expect(aiRoiTabQuery(true, "view=calendar", false, q, undefined)).toContain("scope_id=EMEA");
  });
  it("but an explicit query wins, even an empty one (a reset to the defaults)", () => {
    expect(aiRoiTabQuery(true, q, true, q, "")).toBe("");
    expect(aiRoiTabQuery(false, q, true, q, undefined)).toBe("");
  });
  it("accepts non-ASCII ids (a business line like 'Énergie')", () => {
    expect(selectionFromQuery("scope_type=business_line&scope_id=%C3%89nergie")).toMatchObject({ scope_id: "Énergie" });
  });
});

describe("formats at their edges", () => {
  it("never show $1000K or a ghost zero", () => {
    expect(fmtCompact(999_999)).toBe("$1.0M");
    expect(fmtUsdTable(999_999)).toBe("$1.00M");
    expect(fmtUsdTable(99_990)).toBe("$100K");
    expect(fmtUsdTable(0.6)).toBe("$1");
    expect(fmtUsdTable(-12_000)).toBe("−$12.0K");
    expect(fmtMoneyChange(10, 10.3)).toBe("no change");
    expect(fmtShare({ value: 1e-6 })).toBe("<0.01%");
    expect(fmtShare({ value: 0.99999 })).toBe("99.9%");
    expect(fmtShare({ value: 1 })).toBe("100%");
  });
});

describe("module plumbing", () => {
  it("knows a failed chunk load from a render error", () => {
    expect(isChunkError(new TypeError("Failed to fetch dynamically imported module: /assets/Module-x.js"))).toBe(true);
    expect(isChunkError(new Error("Cannot read properties of undefined"))).toBe(false);
  });
  it("keeps the comparison for the other tabs when a tab with a fixed one changes the window", () => {
    const sel = { ...DEFAULT_SELECTION, window: "mtd" as const, compare: "prior" as const };
    expect(applyWindow(sel, "qtd").compare).toBe("prior");
    expect(applyWindow(sel, "pm").compare).toBe("prior");
    expect(applyWindow(sel, "py").compare).toBe("prior_year");     // the same months: "prior" isn't offered
  });
  it("ranks red before amber, then by money at stake", () => {
    const items = rank([
      { tone: "warn", amount: 900, text: "a", target: "x" }, { tone: "bad", amount: 10, text: "b", target: "x" },
      { tone: "bad", amount: 50, text: "c", target: "x" },
    ]);
    expect(items.map((i) => i.text)).toEqual(["c", "b", "a"]);
  });
  it("stacks credits below zero, never off the chart", () => {
    const f = frame(2, [200, -500], 900, 300);
    const html = renderToStaticMarkup(<svg><StackedBar f={f} i={0} parts={[-500, 200, 0]} colors={["a", "b", "c"]} width={10} /></svg>);
    const ys = [...html.matchAll(/y="([\d.]+)" width="10" height="([\d.]+)"/g)].map((m) => [Number(m[1]), Number(m[2])]);
    expect(ys).toHaveLength(2);
    for (const [y, h] of ys) expect(y + h).toBeLessThanOrEqual(f.H - f.padB + 0.01);
    expect(f.min).toBeLessThanOrEqual(-500);
  });
});

void DEFAULT_SELECTION;
