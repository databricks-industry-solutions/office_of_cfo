import { afterEach, describe, expect, it, vi } from "vitest";
import { AiRoiHttpError, aiRoiQuery, aiRoiV2, getDemoMonthOffset } from "../api";
import { DEFAULT_SELECTION } from "./aiRoiFormat";

function respond(body: unknown, init: ResponseInit = {}) {
  const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) => new Response(
    typeof body === "string" ? body : JSON.stringify(body),
    { status: 200, ...init, headers: { "X-Demo-Month-Offset": "3", ...(init.headers ?? {}) } }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

describe("AI ROI v2 fetchers", () => {
  it("send the selection and the period, leaving defaults out", () => {
    expect(aiRoiQuery(DEFAULT_SELECTION, "")).toBe("?window=ytd&compare=prior_year");
    expect(aiRoiQuery({ scope_type: "business_line", scope_id: "Foods & Nutrition", project: "P1",
      window: "qtd", compare: "budget" }, "2026-03", { by: "matrix" }))
      .toBe("?scope_type=business_line&scope_id=Foods+%26+Nutrition&project=P1&period=2026-03"
        + "&window=qtd&compare=budget&by=matrix");
    // a custom range sends its own months: the global period does not apply
    expect(aiRoiQuery({ ...DEFAULT_SELECTION, window: "custom", start: "2026-02", end: "2026-04" }, "2026-09"))
      .toBe("?start=2026-02&period=2026-04&window=custom&compare=prior_year");
  });

  it("keep the API's display months as they are (no demo-calendar shift)", async () => {
    const fetchMock = respond({ available: true, points: [{ period: "2026-06", actual: true }],
      selection: { period: "2026-06" } });
    const out = await aiRoiV2.evolution(DEFAULT_SELECTION, "2026-06");
    expect(out).toMatchObject({ points: [{ period: "2026-06" }], selection: { period: "2026-06" } });
    expect(String(fetchMock.mock.calls[0][0])).toBe("/api/ai-roi/evolution?period=2026-06&window=ytd&compare=prior_year");
    expect(getDemoMonthOffset()).toBe(3);
  });

  it("pass the empty state through, and raise with the status otherwise", async () => {
    respond({ available: false, reason: "not seeded", code: "not_seeded" });
    expect(await aiRoiV2.summary(DEFAULT_SELECTION, "")).toEqual(
      { available: false, reason: "not seeded", code: "not_seeded" });
    respond({ detail: "org unavailable" }, { status: 503 });
    const err = await aiRoiV2.summary(DEFAULT_SELECTION, "").catch((e) => e);
    expect(err).toBeInstanceOf(AiRoiHttpError);
    expect(err).toMatchObject({ status: 503, detail: "org unavailable" });
  });

  it("download CSV under the server's file name", async () => {
    respond("a,b\n1,2\n", { headers: { "Content-Disposition": 'attachment; filename="ai_roi_ledger_ytd_2026-06.csv"' } });
    const out = await aiRoiV2.exportCsv(DEFAULT_SELECTION, "2026-06", "ledger");
    expect(out.filename).toBe("ai_roi_ledger_ytd_2026-06.csv");
    expect(await out.blob.text()).toBe("a,b\n1,2\n");
  });
});
