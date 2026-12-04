import { useEffect, useRef, useState } from "react";
import { ChevronDown, Download } from "lucide-react";
import { aiRoiV2, type AiRoiExportDataset, type AiRoiExportV2, type AiRoiSelection } from "../../api";
import { useTerms } from "../../lib/aiRoiTerms";
import { buildExportWorkbook, exportFileStem } from "../../lib/aiRoiExport";
import type { AiRoiCopy } from "../../lib/industries";
import { Button, ErrorNote } from "../ui";

/** For a project selection: the journals are by entity, not project; say so before the download. */
export function exportProjectNote(sel: AiRoiSelection, copy: AiRoiCopy, project: string): string | null {
  if (sel.project === "all") return null;
  return `Journals are booked by entity × business line × account, not by ${copy.groupingLabel.toLowerCase()}: `
    + `they cover the whole entity selection, while the ledger covers ${project}.`;
}

function save(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Export menu (module header, every tab): the Excel workbook and one CSV per dataset, for the selection and window. */
export function ExportButton({ sel, period, copy, context }: {
  sel: AiRoiSelection; period: string; copy: AiRoiCopy; context: { industry: string; entity: string; project: string };
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  const run = async (what: string, job: () => Promise<void>) => {
    setBusy(what);
    setError("");
    try { await job(); } catch { setError("The export could not be built. Try again."); } finally { setBusy(null); }
  };
  const xlsx = () => run("xlsx", async () => {
    const data = await aiRoiV2.exportJson(sel, period);
    if (!data.available) throw new Error(data.reason);
    const XLSX = await import("xlsx");
    XLSX.writeFile(buildExportWorkbook(XLSX, data as AiRoiExportV2, context), `${exportFileStem(data)}.xlsx`);
  });
  const csv = (dataset: AiRoiExportDataset) => run(dataset, async () => {
    const out = await aiRoiV2.exportCsv(sel, period, dataset);
    save(out.blob, out.filename);
  });
  const def = useTerms(copy).export;
  const note = exportProjectNote(sel, copy, context.project);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const first = useRef<HTMLButtonElement>(null);
  const close = (refocus: boolean) => {
    setOpen(false);
    if (refocus) box.current?.querySelector<HTMLButtonElement>("button[aria-controls]")?.focus();
  };
  useEffect(() => {
    if (!open) return;
    first.current?.focus();                                       // keyboard users land in the panel
    const onDown = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") close(true); };
    const onFocus = (e: FocusEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    document.addEventListener("focusin", onFocus);               // tabbing out closes it
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("focusin", onFocus);
    };
  }, [open]);
  useEffect(() => { setError(""); }, [sel, period]);               // a stale error never outlives its selection
  const item = "block w-full rounded-md px-3 py-1.5 text-left text-sm text-fg hover:bg-black/[0.04] focus:outline-none "
    + "focus-visible:ring-2 focus-visible:ring-accent/40 disabled:opacity-50";
  const pick = (job: () => void) => () => { close(true); job(); };
  return (
    <div className="relative" data-testid="ai-roi-export" ref={box}>
      {/* a disclosure, not an ARIA menu: three plain buttons, reachable with Tab */}
      <Button size="sm" aria-expanded={open} aria-controls="ai-roi-export-panel"
              onClick={() => setOpen((o) => !o)} className="inline-flex items-center gap-1.5">
        <Download className="h-4 w-4" aria-hidden="true" />
        {busy ? "Exporting…" : "Export journals & ledger"}
        <ChevronDown className="h-3.5 w-3.5 opacity-70" aria-hidden="true" />
      </Button>
      {open && (
        <div id="ai-roi-export-panel" className="absolute right-0 z-50 mt-1 w-80 rounded-xl bg-ink-800 p-2 shadow-depth ring-1 ring-line">
          <p className="px-3 pb-1 pt-1 text-xs text-fg-muted">
            Proposed journals for review and the token spend ledger behind them, for this selection and window.
            {" "}{def.body}
          </p>
          {note && <p className="px-3 pb-1 text-xs text-fg-subtle" data-testid="ai-roi-export-project-note">{note}</p>}
          <button ref={first} type="button" className={item} disabled={busy !== null} onClick={pick(xlsx)}>
            Excel: journals, ledger and notes
          </button>
          <button type="button" className={item} disabled={busy !== null} onClick={pick(() => csv("journals"))}>
            Journals (CSV)
          </button>
          <button type="button" className={item} disabled={busy !== null} onClick={pick(() => csv("ledger"))}>
            Ledger (CSV)
          </button>
        </div>
      )}
      {error && (
        <div className="absolute right-0 z-50 mt-1 w-72" role="alert">
          <ErrorNote message={error} />
          <button type="button" className="mt-1 text-xs text-fg-muted underline" onClick={() => setError("")}>Dismiss</button>
        </div>
      )}
    </div>
  );
}
