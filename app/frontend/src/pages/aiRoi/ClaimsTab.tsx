import { useEffect, useState } from "react";
import { aiRoiV2, type AiRoiClaimStatus } from "../../api";
import { ClaimDetail, ClaimEntryForm, ClaimsTable, ClaimsTotals } from "../../components/aiRoi/Claims";
import { ClaimsExport } from "../../components/aiRoi/ClaimsExport";
import { AiRoiState, useAiRoiData } from "../../components/aiRoi/data";
import { InfoTip } from "../../components/aiRoi/InfoTip";
import { Button, KpiSkeletonGrid } from "../../components/ui";
import { useTerms } from "../../lib/aiRoiTerms";
import { monthLabel } from "../../lib/demoCalendar";
import { useOverlay } from "../../lib/industry";
import type { AiRoiTabProps } from "./types";

function EntryPanel({ onDone, onCancel }: { onDone: (id: string) => void; onCancel: () => void }) {
  const copy = useOverlay().aiRoi;
  const form = useAiRoiData(() => aiRoiV2.claimForm(), []);
  return (
    <AiRoiState load={form}>
      {(f) => <ClaimEntryForm form={f} copy={copy} onDone={(d) => onDone(d.claim.id)} onCancel={onCancel} />}
    </AiRoiState>
  );
}

function SelectedClaim({ id, version, canApprove, actor, onDone }: {
  id: string; version: number; canApprove: boolean; actor?: string; onDone: () => void;
}) {
  const copy = useOverlay().aiRoi;
  const detail = useAiRoiData(() => aiRoiV2.claim(id), [id, version]);
  return (
    <AiRoiState load={detail}>
      {(d) => <ClaimDetail key={`${d.claim.id}-${d.history.length}`} d={d} copy={copy} canApprove={canApprove}
                           actor={actor} onDone={onDone} />}
    </AiRoiState>
  );
}

/** Finance sign-off: the claims queue and one claim at a time. The Controller and the CFO act; others read. */
export default function ClaimsTab({ canApprove = false, actor, query = "" }: AiRoiTabProps) {
  const { aiRoi: copy, label } = useOverlay();
  const D = useTerms(copy);
  const [status, setStatus] = useState<AiRoiClaimStatus>("open");
  // a link from another tab names the claim to open (#/ai-roi-claims?claim=<id>)
  const linked = new URLSearchParams(query).get("claim");
  const [selected, setSelected] = useState<string | null>(linked);
  useEffect(() => { if (linked) { setSelected(linked); setEntering(false); } }, [linked]);
  const [entering, setEntering] = useState(false);
  const [version, setVersion] = useState(0);
  const queue = useAiRoiData(() => aiRoiV2.claims(status), [status, version]);
  return (
    <div className="space-y-4" data-testid="ai-roi-tab-claims">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center text-lg font-semibold text-fg">{D.claims.title}<InfoTip def={D.claims} /></h2>
          <p className="mt-1 text-xs text-fg-muted">
            Only approved claims count towards the return.{" "}
            {canApprove ? "Open a claim to see its checks, then approve, change or decline it."
              : "Read-only: the Controller or the CFO signs off claims."}
          </p>
        </div>
        {canApprove && (
          <Button size="sm" onClick={() => { setEntering(true); setSelected(null); }} data-action="enter">
            Enter a claim
          </Button>
        )}
      </div>
      <AiRoiState load={queue} skeleton={<KpiSkeletonGrid />}>
        {(q) => (
          <div className="space-y-4">
            {!q.workflow_available && (
              <p className="text-xs text-signal-warn" data-testid="ai-roi-claims-trail-down">
                The sign-off trail is unavailable right now: the queue reads, actions are paused.
              </p>
            )}
            <p className="text-xs text-fg-subtle" data-testid="ai-roi-claims-scope">The queue and its totals cover every month, not
              the window on the other tabs. {monthLabel(q.close_period)} is still in close: its claims join the queue as they
              arrive. A claim of an earlier month decided now counts in {monthLabel(q.close_period)}, so the closed months do
              not move.</p>
            <ClaimsTotals q={q} status={status} onStatus={(s) => { setStatus(s); setSelected(null); }} />
            <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-5">
              <div className="xl:col-span-3">
                <ClaimsTable q={q} copy={copy} selected={selected} onSelect={(id) => { setEntering(false); setSelected(id); }}
                             status={status}
                             onStatus={(s) => { setStatus(s); setSelected(null); }}
                             actions={<ClaimsExport claims={q.claims} status={status} copy={copy} industry={label} />} />
              </div>
              <div className="xl:col-span-2">
                {entering ? (
                  <EntryPanel onCancel={() => setEntering(false)}
                              onDone={(id) => { setEntering(false); setStatus("open"); setSelected(id); setVersion((v) => v + 1); }} />
                ) : selected ? (
                  <SelectedClaim id={selected} version={version} canApprove={canApprove} actor={actor}
                                 onDone={() => setVersion((v) => v + 1)} />
                ) : (
                  <p className="tile ring-1 ring-line p-5 text-sm text-fg-muted" data-testid="ai-roi-claim-empty">
                    Select a claim to see its checks and history.
                  </p>
                )}
              </div>
            </div>
          </div>
        )}
      </AiRoiState>
    </div>
  );
}
