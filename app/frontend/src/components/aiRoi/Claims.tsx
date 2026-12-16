import { useState, type ReactNode } from "react";
import { AlertTriangle, CheckCircle2, MinusCircle, XCircle } from "lucide-react";
import {
  AiRoiHttpError, aiRoiV2, type AiRoiCheckState, type AiRoiClaim, type AiRoiClaimAction, type AiRoiClaimActionBody,
  type AiRoiClaimDetail, type AiRoiClaimEntry, type AiRoiClaimForm, type AiRoiClaimHistoryItem, type AiRoiClaimStatus,
  type AiRoiClaimsQueue,
} from "../../api";
import { useTerms } from "../../lib/aiRoiTerms";
import { fmtUsd, fmtUsdExact, fmtUsdTable } from "../../lib/aiRoiFormat";
import { monthLabel } from "../../lib/demoCalendar";
import type { AiRoiCopy } from "../../lib/industries";
import { Button, ErrorNote } from "../ui";
import { InfoTip } from "./InfoTip";

export const WORKFLOW_LABEL: Record<AiRoiClaim["workflow"], string> = {
  pending: "Pending", in_review: "In review", approved: "Approved", declined: "Declined",
};
// a check is a judgement: the signal colours; the workflow is a state, so it stays ink except the decision
const CHECK: Record<AiRoiCheckState, { icon: typeof CheckCircle2; cls: string; label: string }> = {
  pass: { icon: CheckCircle2, cls: "text-signal-good", label: "Passed" },
  warn: { icon: AlertTriangle, cls: "text-signal-warn", label: "Worth a question" },
  fail: { icon: XCircle, cls: "text-signal-bad", label: "Failed" },
  na: { icon: MinusCircle, cls: "text-fg-subtle", label: "Not applicable" },
};
const WORKFLOW_CLS: Record<AiRoiClaim["workflow"], string> = {
  pending: "text-fg-muted ring-line", in_review: "text-fg ring-fg/30",
  approved: "text-signal-good ring-signal-good/40", declined: "text-signal-bad ring-signal-bad/40",
};
const FILTERS: [AiRoiClaimStatus, string][] = [
  ["open", "Waiting for review"], ["approved", "Approved"], ["declined", "Declined"], ["all", "All"],
];
const EVIDENCE = ["metered", "attested", "modelled"] as const;

export function typeLabel(c: AiRoiClaim, copy: AiRoiCopy): string {
  const key = c.benefit_subtype ? `${c.benefit_type}:${c.benefit_subtype}` : c.benefit_type;
  return copy.benefitTypeLabels[key] ?? copy.benefitTypeLabels[c.benefit_type] ?? key.replace(/[_:]/g, " ");
}

function when(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

export const checkLabel = (state: AiRoiCheckState) => CHECK[state].label;

export function CheckIcon({ state }: { state: AiRoiCheckState }) {
  const { icon: Icon, cls, label } = CHECK[state];
  return <Icon className={`h-4 w-4 shrink-0 ${cls}`} aria-label={label} data-check={state} />;
}

export function WorkflowChip({ c }: { c: AiRoiClaim }) {
  return (
    <span className={`inline-flex whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] ring-1 ${WORKFLOW_CLS[c.workflow]}`}
          data-workflow={c.workflow}>
      {WORKFLOW_LABEL[c.workflow]}{c.proposed ? " · changed" : ""}
    </span>
  );
}

/** The four totals; each one filters the list. */
export function ClaimsTotals({ q, status, onStatus }: {
  q: AiRoiClaimsQueue; status: AiRoiClaimStatus; onStatus: (s: AiRoiClaimStatus) => void;
}) {
  const tiles: [AiRoiClaimStatus, string, { count: number; amount: number }, string][] = [
    // the open total includes the flagged claims, which have their own tile; the headline's "Pending review" leaves
    // them out too, so the two agree
    ["open", "Waiting for review", { count: q.totals.open.count - q.totals.flagged.count,
                                     amount: q.totals.open.amount - q.totals.flagged.amount },
     "Not counted until approved; flagged apart"],
    ["open", "Flagged", q.totals.flagged, "Failed a check; in the queue"],
    ["approved", "Approved", q.totals.approved, "Counted, all months"],
    ["declined", "Declined", q.totals.declined, "Never counted"],
  ];
  return (
    <div className="grid grid-cols-2 gap-3 xl:grid-cols-4" data-testid="ai-roi-claims-totals">
      {tiles.map(([s, label, t, sub]) => (
        <button key={label} type="button" onClick={() => onStatus(s)} aria-pressed={status === s && label !== "Flagged"}
                className={`tile ring-1 p-4 text-left ${status === s && label !== "Flagged" ? "ring-fg/30" : "ring-line"}`}>
          <span className="block text-[11px] uppercase tracking-wide text-fg-subtle">{label}</span>
          <span className={`mt-1 block text-2xl font-semibold num ${label === "Flagged" && t.count ? "text-signal-warn" : "text-fg"}`}>
            {t.count}
          </span>
          <span className="mt-1 block text-xs text-fg-muted">{fmtUsd(t.amount)} · {sub}</span>
        </button>
      ))}
    </div>
  );
}

/** The queue: what needs finance first (failed checks, flagged, oldest, largest). */
export function ClaimsTable({ q, copy, selected, onSelect, status, onStatus, actions }: {
  q: AiRoiClaimsQueue; copy: AiRoiCopy; selected: string | null; onSelect: (id: string) => void;
  status: AiRoiClaimStatus; onStatus: (s: AiRoiClaimStatus) => void;
  /** beside the count (the export) */
  actions?: ReactNode;
}) {
  const cell = "px-3 py-2";
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0" data-testid="ai-roi-claims-table">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex rounded-lg ring-1 ring-line p-0.5 text-xs" role="tablist" aria-label="Claim status">
          {FILTERS.map(([s, label]) => (
            <button key={s} type="button" role="tab" aria-selected={status === s} onClick={() => onStatus(s)}
                    className={`rounded-md px-2.5 py-1 ${status === s ? "bg-ink-700 text-fg" : "text-fg-muted"}`}>
              {label}
            </button>
          ))}
        </div>
        <span className="inline-flex items-center gap-3">
          <span className="text-xs text-fg-muted">{q.claims.length} claim{q.claims.length === 1 ? "" : "s"}</span>
          {actions}
        </span>
      </div>
      {q.claims.length > 0 && (
        // a flag and a question look alike at a glance: the key tells them apart
        <p className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-fg-muted" data-testid="ai-roi-claims-key">
          <span className="inline-flex items-center gap-1.5"><CheckIcon state="fail" />
            Flagged: above the measured change in its GL account; not counted until resolved</span>
          <span className="inline-flex items-center gap-1.5"><CheckIcon state="warn" />
            Worth a question: a model estimate, or above the business case (not a flag)</span>
          <span className="inline-flex items-center gap-1.5"><CheckIcon state="pass" /> Checks passed</span>
        </p>
      )}
      {q.claims.length ? (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-[11px] uppercase tracking-wide text-fg-subtle">
              <tr className="border-b border-line">
                {["Month", copy.groupingLabel, "Entity", "Type · evidence", "Amount", "Checks", "Status"].map((h) => (
                  <th key={h} className={`${cell} font-normal ${h === "Amount" ? "text-right" : "text-left"}`}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {q.claims.map((c) => (
                <tr key={c.id} data-claim={c.id} onClick={() => onSelect(c.id)}
                    className={`cursor-pointer border-b border-line/60 hover:bg-black/[0.03] ${selected === c.id ? "bg-black/[0.04]" : ""}`}>
                  <td className={cell}>{monthLabel(c.period)}</td>
                  <td className={cell}>
                    <button type="button" className="text-left text-fg underline-offset-2 hover:underline"
                            onClick={(e) => { e.stopPropagation(); onSelect(c.id); }}>{c.project_name}</button>
                  </td>
                  <td className={cell}>{c.business_unit_name}</td>
                  <td className={cell}>{typeLabel(c, copy)} · {c.evidence_level}</td>
                  <td className={`${cell} text-right num`}>{fmtUsdExact(c.proposed?.benefit_amount ?? c.amount)}</td>
                  <td className={cell}><span className="inline-flex items-center gap-1.5">
                    {c.checks.length ? <CheckIcon state={c.check} /> : "—"}
                    {c.flagged && <span className="text-xs text-signal-warn">flagged</span>}
                  </span></td>
                  <td className={cell}><WorkflowChip c={c} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="mt-3 text-sm text-fg-muted">No claims here.</p>}
    </section>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-fg-muted">{label}</dt>
      <dd className="text-right text-fg">{children}</dd>
    </div>
  );
}

const HISTORY_VERB: Record<AiRoiClaimHistoryItem["action"], string> = {
  submit: "Entered", review: "Marked in review", change: "Changed", approve: "Approved", decline: "Declined",
};

type Mode = null | "change" | "decline" | "approve";

/** One claim: what it is, its checks, its history and (for the Controller) the sign-off actions. */
export function ClaimDetail({ d, copy, canApprove, actor, onDone }: {
  d: AiRoiClaimDetail; copy: AiRoiCopy; canApprove: boolean; actor?: string; onDone: (next: AiRoiClaimDetail) => void;
}) {
  const D = useTerms(copy);
  const c = d.claim;
  const open = c.workflow === "pending" || c.workflow === "in_review";
  const [mode, setMode] = useState<Mode>(null);
  const [note, setNote] = useState("");
  const [amount, setAmount] = useState(String(c.proposed?.benefit_amount ?? c.amount));
  const [evidence, setEvidence] = useState(c.proposed?.evidence_level ?? c.evidence_level);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const failed = c.check === "fail";
  const ownEntry = !!actor && c.submitted_by === actor;              // four eyes: someone else decides
  const run = async (action: AiRoiClaimAction, body: AiRoiClaimActionBody) => {
    setBusy(true);
    setError("");
    try {
      const next = await aiRoiV2.claimAction(c.id, action, body);
      setMode(null);
      setNote("");
      onDone(next);
    } catch (e) {
      setError(e instanceof AiRoiHttpError ? e.detail : "The action did not go through. Try again.");
    } finally {
      setBusy(false);
    }
  };
  const submit = () => {
    if (mode === "change") {
      const value = Number(amount);
      run("change", { note, ...(value !== c.amount ? { benefit_amount: value } : {}),
                      ...(evidence !== c.evidence_level ? { evidence_level: evidence } : {}) });
    } else if (mode === "decline") run("decline", { note });
    else if (mode === "approve") run("approve", note ? { note } : {});
  };
  const needsNote = mode === "change" || mode === "decline" || (mode === "approve" && failed);
  const changed = c.submitted_amount != null && Math.abs(c.submitted_amount - c.amount) >= 0.01;
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0 space-y-4" data-testid="ai-roi-claim-detail" data-claim={c.id}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-base font-semibold text-fg">{c.project_name}</h3>
          <p className="text-xs text-fg-muted">{c.business_unit_name} · {monthLabel(c.period)} · {typeLabel(c, copy)}</p>
        </div>
        <WorkflowChip c={c} />
      </div>
      <dl className="space-y-1 text-sm">
        <Fact label="Amount">
          <span className="num">{fmtUsdExact(c.proposed?.benefit_amount ?? c.amount)}</span>
          {c.proposed?.benefit_amount != null && <span className="ml-1 text-xs text-fg-muted">(claimed {fmtUsdExact(c.amount)})</span>}
          {changed && <span className="ml-1 text-xs text-fg-muted">(claimed {fmtUsdExact(c.submitted_amount)})</span>}
        </Fact>
        <Fact label="Evidence">
          {c.proposed?.evidence_level ?? c.evidence_level}
          {c.submitted_evidence_level && c.submitted_evidence_level !== c.evidence_level
            && <span className="ml-1 text-xs text-fg-muted">(claimed {c.submitted_evidence_level})</span>}
        </Fact>
        {c.owner && <Fact label="Owner">{c.owner}</Fact>}
        {c.submitted_by && <Fact label="Entered by">{c.submitted_by}</Fact>}
        {c.affected_account && (
          <Fact label="GL account (baseline)">
            {c.affected_account}{c.baseline_amount != null ? ` (${fmtUsdTable(c.baseline_amount)})` : ""}
          </Fact>
        )}
        {c.flag_reason && c.flagged && <Fact label="Flag"><span className="text-signal-warn">{c.flag_reason}</span></Fact>}
        {!open && c.decided_by && (
          <Fact label="Decision">{WORKFLOW_LABEL[c.workflow]} by {c.decided_by}{c.decided_at ? `, ${when(c.decided_at)}` : ""}</Fact>
        )}
        {c.workflow === "approved" && c.counted_period && c.counted_period !== c.period && (
          <Fact label="Counts in">
            {monthLabel(c.counted_period)}
            <span className="ml-1 text-xs text-fg-muted">decided after {monthLabel(c.period)} closed</span>
          </Fact>
        )}
        {!open && c.decision_note && <Fact label="Note">{c.decision_note}</Fact>}
      </dl>

      {open && (
        <div data-testid="ai-roi-claim-checks">
          <h4 className="flex items-center text-[11px] uppercase tracking-wide text-fg-subtle">
            Checks<InfoTip def={D.claim_checks} />
          </h4>
          <ul className="mt-2 space-y-1.5 text-sm">
            {c.checks.map((k) => (
              <li key={k.id} className="flex items-start gap-2" data-check-id={k.id}>
                <CheckIcon state={k.state} />
                <span><span className="text-fg">{k.label}:</span> <span className="text-fg-muted">{k.detail}</span></span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {d.history.length > 0 && (
        <div data-testid="ai-roi-claim-history">
          <h4 className="flex items-center text-[11px] uppercase tracking-wide text-fg-subtle">
            History<InfoTip def={D.claim_history} />
          </h4>
          <ol className="mt-2 space-y-1 text-xs text-fg-muted">
            {d.history.map((h, i) => (
              <li key={`${h.action}-${i}`}>
                <span className="text-fg">{HISTORY_VERB[h.action]}</span> by {h.actor}{h.at ? `, ${when(h.at)}` : ""}
                {h.action === "change" && h.benefit_amount != null ? ` to ${fmtUsdExact(h.benefit_amount)}` : ""}
                {h.action === "submit" && h.benefit_amount != null ? `: ${fmtUsdExact(h.benefit_amount)}` : ""}
                {(h.action === "change" || h.action === "submit") && h.evidence_level ? ` (${h.evidence_level})` : ""}
                {h.note ? `: “${h.note}”` : ""}
              </li>
            ))}
          </ol>
        </div>
      )}

      {open && canApprove && (
        <div className="space-y-3 border-t border-line pt-3" data-testid="ai-roi-claim-actions">
          {!d.workflow_available && (
            <p className="text-xs text-signal-warn">The sign-off trail is unavailable right now: actions are paused.</p>
          )}
          {mode === null ? (
            <div className="flex flex-wrap gap-2">
              <Button size="sm" disabled={busy || !d.workflow_available || ownEntry} onClick={() => setMode("approve")}
                      data-action="approve">Approve</Button>
              <Button size="sm" variant="neutral" disabled={busy || !d.workflow_available} onClick={() => setMode("change")}
                      data-action="change">Change…</Button>
              <Button size="sm" variant="neutral" disabled={busy || !d.workflow_available || ownEntry}
                      onClick={() => setMode("decline")} data-action="decline">Decline…</Button>
              {c.workflow === "pending" && (
                <Button size="sm" variant="outline" disabled={busy || !d.workflow_available}
                        onClick={() => run("review", {})} data-action="review">Mark in review</Button>
              )}
            </div>
          ) : (
            <form className="space-y-2 text-sm" onSubmit={(e) => { e.preventDefault(); submit(); }} data-mode={mode}>
              {mode === "change" && (
                <div className="grid grid-cols-2 gap-2">
                  <label className="space-y-1">
                    <span className="block text-xs text-fg-muted">Amount (USD)</span>
                    <input type="number" min="0.01" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)}
                           className="w-full rounded-lg bg-transparent px-2 py-1.5 ring-1 ring-line num" required />
                  </label>
                  <label className="space-y-1">
                    <span className="block text-xs text-fg-muted">Evidence</span>
                    <select value={evidence} onChange={(e) => setEvidence(e.target.value)}
                            className="w-full rounded-lg bg-transparent px-2 py-1.5 ring-1 ring-line">
                      {EVIDENCE.map((x) => <option key={x} value={x}>{x}</option>)}
                    </select>
                  </label>
                </div>
              )}
              {mode === "approve" && failed && (
                <p className="text-xs text-signal-bad">This claim fails a check: say why you approve it anyway, or change it first.</p>
              )}
              <label className="block space-y-1">
                <span className="block text-xs text-fg-muted">
                  {mode === "decline" ? "Reason (sent to the claim's owner)" : mode === "change" ? "Why the change" : "Note"}
                  {needsNote ? "" : " (optional)"}
                </span>
                <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={1000}
                          className="w-full rounded-lg bg-transparent px-2 py-1.5 ring-1 ring-line" required={needsNote} />
              </label>
              <div className="flex gap-2">
                <Button size="sm" type="submit" disabled={busy || (needsNote && !note.trim())} data-submit={mode}>
                  {mode === "change" ? "Save change" : mode === "decline" ? "Decline claim" : "Approve claim"}
                </Button>
                <Button size="sm" variant="outline" type="button" onClick={() => { setMode(null); setError(""); }}>Cancel</Button>
              </div>
            </form>
          )}
          {error && <ErrorNote message={error} />}
          {ownEntry && (
            <p className="text-xs text-fg-muted" data-testid="ai-roi-claim-own-entry">
              You entered this claim: someone else approves or declines it.
            </p>
          )}
          <p className="text-[11px] text-fg-subtle">Approving or declining is final; only approved claims count.</p>
        </div>
      )}
      {open && !canApprove && (
        <p className="text-xs text-fg-subtle" data-testid="ai-roi-claims-read-only">
          Read-only: the Controller or the CFO signs off claims.
        </p>
      )}
    </section>
  );
}

const NEEDS_ACCOUNT = new Set(["cost_reduction", "productivity:headcount_reduction"]);
const FIELD = "w-full rounded-lg bg-transparent px-2 py-1.5 ring-1 ring-line";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="block text-xs text-fg-muted">{label}</span>
      {children}
    </label>
  );
}

/** Enter a claim on a project owner's behalf: it joins the queue as pending, checked against the GL. */
export function ClaimEntryForm({ form, copy, onDone, onCancel }: {
  form: AiRoiClaimForm; copy: AiRoiCopy; onDone: (d: AiRoiClaimDetail) => void; onCancel: () => void;
}) {
  const [project, setProject] = useState(form.projects[0]?.project_code ?? "");
  const [unit, setUnit] = useState(form.business_units[0]?.business_unit_id ?? "");
  const launch = form.projects.find((p) => p.project_code === project)?.launch_period ?? "";
  const months = form.months.filter((m) => m >= launch);
  const [period, setPeriod] = useState(form.months[form.months.length - 1] ?? "");
  const [kind, setKind] = useState(form.kinds[0] ?? "");
  const [evidence, setEvidence] = useState("attested");
  const [amount, setAmount] = useState("");
  const accounts = form.accounts[kind] ?? [];
  const [account, setAccount] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const uplift = kind === "revenue_uplift";
  const rate = form.margin_rates[unit];
  const value = Number(amount);
  const month = months.includes(period) ? period : months[months.length - 1] ?? "";
  const acct = NEEDS_ACCOUNT.has(kind) ? (accounts.includes(account) ? account : accounts[0] ?? "") : undefined;
  const ready = !!project && !!unit && !!month && value > 0 && (!uplift || !!rate) && (!NEEDS_ACCOUNT.has(kind) || !!acct);
  const submit = async () => {
    setBusy(true);
    setError("");
    const body: AiRoiClaimEntry = {
      project_code: project, business_unit_id: unit, period: month, kind, evidence_level: evidence,
      ...(uplift ? { revenue_amount: value } : { amount: value }), ...(acct ? { affected_account: acct } : {}),
      ...(note.trim() ? { note: note.trim() } : {}),
    };
    try {
      onDone(await aiRoiV2.submitClaim(body));
    } catch (e) {
      setError(e instanceof AiRoiHttpError ? e.detail : "The claim could not be entered. Try again.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0 space-y-3" data-testid="ai-roi-claim-entry">
      <div>
        <h3 className="text-base font-semibold text-fg">Enter a claim</h3>
        <p className="text-xs text-fg-muted">On the {copy.groupingLabel.toLowerCase()} owner's behalf. It joins the queue as
          pending and is checked against the GL; someone else signs it off.</p>
      </div>
      <form className="space-y-2 text-sm" onSubmit={(e) => { e.preventDefault(); if (ready) submit(); }}>
        <Field label={copy.groupingLabel}>
          <select value={project} onChange={(e) => setProject(e.target.value)} className={FIELD} data-field="project">
            {form.projects.map((p) => <option key={p.project_code} value={p.project_code}>{p.project_name}</option>)}
          </select>
        </Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="Entity">
            <select value={unit} onChange={(e) => setUnit(e.target.value)} className={FIELD} data-field="unit">
              {form.business_units.map((u) => (
                <option key={u.business_unit_id} value={u.business_unit_id}>{u.business_unit_name}</option>
              ))}
            </select>
          </Field>
          <Field label="Month">
            <select value={month} onChange={(e) => setPeriod(e.target.value)} className={FIELD} data-field="period">
              {[...months].reverse().map((m) => <option key={m} value={m}>{monthLabel(m)}</option>)}
            </select>
          </Field>
        </div>
        <div className="grid grid-cols-2 gap-2">
          <Field label="Type">
            <select value={kind} onChange={(e) => setKind(e.target.value)} className={FIELD} data-field="kind">
              {form.kinds.map((k) => <option key={k} value={k}>{copy.benefitTypeLabels[k] ?? k}</option>)}
            </select>
          </Field>
          <Field label="Evidence">
            <select value={evidence} onChange={(e) => setEvidence(e.target.value)} className={FIELD} data-field="evidence">
              {form.evidence_levels.map((x) => <option key={x} value={x}>{x}</option>)}
            </select>
          </Field>
        </div>
        <div className="grid grid-cols-2 gap-2">
          <Field label={uplift ? "Uplift revenue (USD)" : "Benefit (USD)"}>
            <input type="number" min="0.01" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)}
                   className={`${FIELD} num`} data-field="amount" required />
          </Field>
          {NEEDS_ACCOUNT.has(kind) && (
            <Field label="GL account">
              <select value={acct} onChange={(e) => setAccount(e.target.value)} className={FIELD} data-field="account">
                {accounts.map((a) => <option key={a} value={a}>{a}</option>)}
              </select>
            </Field>
          )}
        </div>
        {uplift && (
          <p className="text-xs text-fg-muted" data-testid="ai-roi-uplift-margin">
            {rate ? <>Counted at the unit's {Math.round(rate * 100)}% margin
              {value > 0 ? <>: {fmtUsdExact(value * rate)}</> : null}</> : "No margin rate for this unit yet."}
          </p>
        )}
        <Field label="Note (optional)">
          <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={1000} className={FIELD}
                    data-field="note" />
        </Field>
        <div className="flex gap-2">
          <Button size="sm" type="submit" disabled={busy || !ready} data-submit="entry">Enter claim</Button>
          <Button size="sm" variant="outline" type="button" onClick={onCancel}>Cancel</Button>
        </div>
        {error && <ErrorNote message={error} />}
      </form>
    </section>
  );
}
