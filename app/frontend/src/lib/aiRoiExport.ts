/** AI ROI v2 export: the workbook built in the browser from `export?format=json`. */
import type { AiRoiExportV2 } from "../api";
import { monthsLabel } from "./aiRoiFormat";

type Xlsx = typeof import("xlsx");
type Row = Record<string, string | number | boolean | null>;

const JOURNAL_COLUMNS = ["je_id", "je_line", "period", "entry_date", "journal_kind", "reverses_je_id", "account_code",
  "account_id", "business_unit_id", "business_line", "legal_entity_id", "region", "dr_cr", "amount", "vendor",
  "prior_period", "ledger_period", "source_system", "description"];
const LEDGER_COLUMNS = ["period", "usage_period", "business_unit_id", "business_line", "legal_entity_id", "region",
  "project_code", "bu_assigned", "project_assigned", "account_code", "source", "method", "model_service", "model",
  "provider", "tokens", "amount_usd"];

/** Known columns first, in a fixed order; anything new the API adds goes at the end. */
function ordered(rows: Row[], first: string[]): (string | number | boolean | null)[][] {
  const cols = [...first.filter((c) => rows.some((r) => c in r)),
    ...[...new Set(rows.flatMap((r) => Object.keys(r)))].filter((c) => !first.includes(c))];
  return [cols, ...rows.map((r) => cols.map((c) => r[c] ?? null))];
}

export function exportFileStem(data: AiRoiExportV2): string {
  const s = data.selection;
  const parts = ["ai_roi", s.scope_type === "consolidated" ? "all" : s.scope_id, s.project === "all" ? "" : s.project,
    s.window, s.period];
  return parts.filter(Boolean).join("_").replace(/[^A-Za-z0-9._-]+/g, "-");
}

/** Journals, Ledger and Notes sheets. */
export function buildExportWorkbook(XLSX: Xlsx, data: AiRoiExportV2, context: { industry: string; entity: string;
  project: string }) {
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(ordered(data.journals, JOURNAL_COLUMNS)), "Journals");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(ordered(data.ledger, LEDGER_COLUMNS)), "Ledger");
  const notes = [
    ["AI ROI export"],
    ["Industry", context.industry],
    ["Entity", context.entity],
    ["Project", context.project],
    ["Months", monthsLabel(data.months.actual)],
    ["Proposed journals", `${data.journals.length} lines (not posted)`],
    ["Ledger", `${data.ledger.length} rows`],
    ["Money", data.units.money ?? "USD"],
    [],
    ["Note", data.note],
  ];
  XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(notes), "Notes");
  return wb;
}
