import { useEffect, useRef, useState } from "react";
import { ChevronDown, Download } from "lucide-react";
import type { AiRoiClaim, AiRoiClaimStatus } from "../../api";
import { monthLabel } from "../../lib/demoCalendar";
import type { AiRoiCopy } from "../../lib/industries";
import { Button, ErrorNote } from "../ui";
import { WORKFLOW_LABEL, checkLabel, typeLabel } from "./Claims";

export interface ClaimsTable { headers: string[]; rows: (string | number | null)[][] }

const STATUS_NAME: Record<AiRoiClaimStatus, string> = {
  open: "waiting-for-review", approved: "approved", declined: "declined", all: "all",
};

/** The claims as listed, one row each: what finance sees in the queue, plus the decision. Amounts in USD. */
export function claimsTable(claims: AiRoiClaim[], copy: AiRoiCopy): ClaimsTable {
  return {
    headers: ["Claim", "Month", "Counted in", copy.groupingLabel, `${copy.groupingLabel} code`, "Entity", "Type",
      "Evidence", "Amount (USD)", "Claimed (USD)", "GL account", "Checks", "Flagged", "Status", "Assignee",
      "Decided by", "Decided on", "Decision note"],
    rows: claims.map((c) => [
      c.id, monthLabel(c.period), c.counted_period ? monthLabel(c.counted_period) : "", c.project_name, c.project_code,
      c.business_unit_name, typeLabel(c, copy), c.evidence_level, c.proposed?.benefit_amount ?? c.amount,
      c.submitted_amount, c.affected_account, c.checks.length ? checkLabel(c.check) : "",
      c.flagged ? `Yes${c.flag_reason ? `: ${c.flag_reason}` : ""}` : "No",
      `${WORKFLOW_LABEL[c.workflow]}${c.proposed ? " · changed" : ""}`, c.assignee, c.decided_by,
      c.decided_at ? c.decided_at.slice(0, 10) : "", c.decision_note,
    ]),
  };
}

/** RFC 4180: a field with a comma, quote or line break is quoted, its quotes doubled. */
export function toCsv(t: ClaimsTable): string {
  const cell = (v: string | number | null) => {
    const s = v == null ? "" : String(v);
    return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [t.headers, ...t.rows].map((r) => r.map(cell).join(",")).join("\r\n") + "\r\n";
}

export function claimsFileStem(industry: string, status: AiRoiClaimStatus, today = new Date()): string {
  return `ai-roi-claims_${industry.toLowerCase().replace(/[^a-z0-9]+/g, "-")}_${STATUS_NAME[status] ?? status}_`
    + today.toISOString().slice(0, 10);
}

function save(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Export the claims as listed (the status filter applies): CSV, Excel or PDF, built in the browser. */
export function ClaimsExport({ claims, status, copy, industry }: {
  claims: AiRoiClaim[]; status: AiRoiClaimStatus; copy: AiRoiCopy; industry: string;
}) {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [open]);
  const stem = claimsFileStem(industry, status);
  const run = (job: () => Promise<void> | void) => async () => {
    setOpen(false);
    setError("");
    try { await job(); } catch { setError("The export could not be built. Try again."); }
  };
  const csv = () => save(new Blob([toCsv(claimsTable(claims, copy))], { type: "text/csv;charset=utf-8" }), `${stem}.csv`);
  const xlsx = async () => {
    const XLSX = await import("xlsx");
    const t = claimsTable(claims, copy);
    const book = XLSX.utils.book_new();
    const sheet = XLSX.utils.aoa_to_sheet([t.headers, ...t.rows]);
    sheet["!cols"] = t.headers.map((h) => ({ wch: Math.max(12, h.length + 2) }));
    XLSX.utils.book_append_sheet(book, sheet, "Claims");
    XLSX.writeFile(book, `${stem}.xlsx`);
  };
  const pdf = async () => {
    const { jsPDF } = await import("jspdf");
    const autoTable = (await import("jspdf-autotable")).default;
    const t = claimsTable(claims, copy);
    const doc = new jsPDF({ orientation: "landscape" });
    doc.setFontSize(14);
    doc.text(`${industry}: AI ROI claims (${STATUS_NAME[status]?.replace(/-/g, " ") ?? status})`, 14, 16);
    doc.setFontSize(9);
    doc.setTextColor(110);
    doc.text(`${claims.length} claim${claims.length === 1 ? "" : "s"} · exported ${new Date().toISOString().slice(0, 10)}`,
             14, 22);
    doc.setTextColor(0);
    const keep = ["Claim", "Month", copy.groupingLabel, "Entity", "Type", "Evidence", "Amount (USD)", "Checks", "Flagged",
      "Status", "Decided by"];                                       // what fits a landscape page; the files carry all
    const cols = keep.map((h) => t.headers.indexOf(h));
    autoTable(doc, {
      startY: 27,
      head: [keep],
      body: t.rows.map((r) => cols.map((i) => {
        const v = r[i];
        return typeof v === "number" ? v.toLocaleString("en-US", { maximumFractionDigits: 0 }) : v ?? "";
      })),
      styles: { fontSize: 7, overflow: "linebreak" },
      columnStyles: { [keep.indexOf("Amount (USD)")]: { halign: "right" } },
      headStyles: { fillColor: [40, 40, 40] },
    });
    doc.save(`${stem}.pdf`);
  };
  const item = "block w-full rounded-md px-3 py-1.5 text-left text-sm text-fg hover:bg-black/[0.04] focus:outline-none "
    + "focus-visible:ring-2 focus-visible:ring-accent/40";
  return (
    <div className="relative" data-testid="ai-roi-claims-export" ref={box}>
      <Button size="sm" variant="outline" aria-expanded={open} aria-controls="ai-roi-claims-export-panel"
              disabled={!claims.length} onClick={() => setOpen((o) => !o)} className="inline-flex items-center gap-1.5">
        <Download className="h-4 w-4" aria-hidden="true" /> Export
        <ChevronDown className="h-3.5 w-3.5 opacity-70" aria-hidden="true" />
      </Button>
      {open && (
        <div id="ai-roi-claims-export-panel"
             className="absolute right-0 z-50 mt-1 w-64 rounded-xl bg-ink-800 p-2 shadow-depth ring-1 ring-line">
          <p className="px-3 pb-1 pt-1 text-xs text-fg-muted">
            The {claims.length} claim{claims.length === 1 ? "" : "s"} listed, with their checks and decisions.
          </p>
          <button type="button" className={item} onClick={run(xlsx)}>Excel</button>
          <button type="button" className={item} onClick={run(csv)}>CSV</button>
          <button type="button" className={item} onClick={run(pdf)}>PDF</button>
        </div>
      )}
      {error && (
        <div className="absolute right-0 z-50 mt-1 w-72" role="alert">
          <ErrorNote message={error} />
        </div>
      )}
    </div>
  );
}
