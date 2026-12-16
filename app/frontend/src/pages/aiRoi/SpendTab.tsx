import { aiRoiV2 } from "../../api";
import { AiRoiState, useAiRoiData } from "../../components/aiRoi/data";
import { Methodology } from "../../components/aiRoi/Methodology";
import { WindowCaption, windowAndComparison } from "../../components/aiRoi/ModuleSelector";
import { NeedsAttention } from "../../components/aiRoi/NeedsAttention";
import { MixSimulator } from "../../components/aiRoi/MixSimulator";
import { ModelMix } from "../../components/aiRoi/ModelMix";
import { SpendByProject } from "../../components/aiRoi/SpendByProject";
import { SpendByProvider } from "../../components/aiRoi/SpendByProvider";
import { SpendPanels, spendScope } from "../../components/aiRoi/SpendPanels";
import { SpendTrend } from "../../components/aiRoi/SpendTrend";
import { CardSkeleton, KpiSkeletonGrid, TextSkeleton } from "../../components/ui";
import { attentionOf } from "../../lib/aiRoiAttention";
import { useOverlay } from "../../lib/industry";
import type { AiRoiTabProps } from "./types";

export default function SpendTab({ sel, period }: AiRoiTabProps) {
  const copy = useOverlay().aiRoi;
  const deps = [JSON.stringify(sel), period];
  const spend = useAiRoiData(() => aiRoiV2.spend(sel, period), deps);
  const method = useAiRoiData(() => aiRoiV2.methodology(sel, period), deps);
  return (
    <div className="space-y-4" data-testid="ai-roi-tab-spend">
      <AiRoiState load={spend} skeleton={<KpiSkeletonGrid />}>
        {(s) => (
          <div className="space-y-4">
            <WindowCaption months={s.months} missing={{ actual: s.missing_months.actual, compare: [] }}
                           firstPeriod={s.selection.first_period} />
            <NeedsAttention copy={copy} scope={windowAndComparison({ months: s.months, compare: "budget", against: "vs budget and plan" })}
                            items={attentionOf([s.attention], copy)} clear="AI spend is within budget and plan." />
            <SpendPanels s={s} copy={copy} />
            {spendScope(s.selection.project).byProject ? (
              // a chart beside a table: each its own height (stretched, the chart's card would be half empty)
              <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
                <SpendTrend s={s} copy={copy} />
                <SpendByProject s={s} copy={copy} />
              </div>
            ) : <SpendTrend s={s} copy={copy} wide />}
            {s.by_provider && s.by_tier && (
              <>
                <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
                  <SpendByProvider s={s} copy={copy} />
                  <ModelMix s={s} copy={copy} />
                </div>
                {/* keyed by the selection: a new scope or window starts again from its own mix */}
                <MixSimulator key={`${JSON.stringify(sel)}|${period}`} s={s} sel={sel} period={period} copy={copy} />
              </>
            )}
          </div>
        )}
      </AiRoiState>
      <AiRoiState load={method} skeleton={<CardSkeleton><TextSkeleton lines={3} /></CardSkeleton>}>
        {(m) => <Methodology m={m} copy={copy} />}
      </AiRoiState>
    </div>
  );
}
