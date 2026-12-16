import { aiRoiV2 } from "../../api";
import { BreakevenGraph } from "../../components/aiRoi/BreakevenGraph";
import { AiRoiState, useAiRoiData } from "../../components/aiRoi/data";
import { Contribution, contributionBy } from "../../components/aiRoi/Contribution";
import { Evolution } from "../../components/aiRoi/Evolution";
import { Headline } from "../../components/aiRoi/Headline";
import { WindowCaption, windowAndComparison } from "../../components/aiRoi/ModuleSelector";
import { NeedsAttention } from "../../components/aiRoi/NeedsAttention";
import { attentionOf } from "../../lib/aiRoiAttention";
import { Portfolio } from "../../components/aiRoi/Portfolio";
import { CardSkeleton, ChartSkeleton, KpiSkeletonGrid, TableSkeleton } from "../../components/ui";
import { useOverlay } from "../../lib/industry";
import type { AiRoiTabProps } from "./types";

export default function OverviewTab({ sel, period, query, onQuery }: AiRoiTabProps) {
  const copy = useOverlay().aiRoi;
  const by = contributionBy(query);
  const deps = [JSON.stringify(sel), period];
  const summary = useAiRoiData(() => aiRoiV2.summary(sel, period), deps);
  const breakeven = useAiRoiData(() => aiRoiV2.breakeven(sel, period), deps);
  const evolution = useAiRoiData(() => aiRoiV2.evolution(sel, period), deps);
  const portfolio = useAiRoiData(() => aiRoiV2.portfolio(sel, period), deps);
  const contribution = useAiRoiData(() => aiRoiV2.contribution(sel, period, by), [...deps, by]);
  const table = <CardSkeleton><TableSkeleton rows={6} cols={6} /></CardSkeleton>;
  const setBy = (next: string) => {
    const q = new URLSearchParams(query);
    if (next === "entity") q.delete("by"); else q.set("by", next);
    onQuery(q.toString());
  };
  const chart = <CardSkeleton><ChartSkeleton height={300} /></CardSkeleton>;
  return (
    <div className="space-y-4" data-testid="ai-roi-tab-overview">
      <AiRoiState load={summary} skeleton={<KpiSkeletonGrid />}>
        {(s) => (
          <div className="space-y-3">
            <WindowCaption months={s.months} missing={s.missing_months} firstPeriod={s.selection.first_period} />
            <NeedsAttention copy={copy} scope={windowAndComparison({ months: s.months, compare: s.selection.compare })} items={attentionOf([s.attention, portfolio.status === "ready" ? portfolio.data.attention
              : null], copy)}
                            clear="Returns, benefits and every project are on plan." />
            <Headline s={s} copy={copy} />
          </div>
        )}
      </AiRoiState>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <AiRoiState load={breakeven} skeleton={chart}>{(be) => <BreakevenGraph be={be} copy={copy} />}</AiRoiState>
        <AiRoiState load={evolution} skeleton={chart}>{(ev) => <Evolution ev={ev} copy={copy} />}</AiRoiState>
      </div>
      <AiRoiState load={portfolio} skeleton={table}>{(pf) => <Portfolio pf={pf} copy={copy} onShowAll={() => {
        const q = new URLSearchParams(query);
        q.delete("project");
        onQuery(q.toString());
      }} />}</AiRoiState>
      <AiRoiState load={contribution} skeleton={table}>
        {(c) => <Contribution c={c} copy={copy} onBy={setBy} />}
      </AiRoiState>
    </div>
  );
}
