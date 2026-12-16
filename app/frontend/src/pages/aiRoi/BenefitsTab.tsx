import { aiRoiV2 } from "../../api";
import {
  BenefitsByProject, BenefitsByType, BenefitsTiles, BenefitsTrend, EvidenceAndValidation, FlaggedClaims, UpliftAndContext,
} from "../../components/aiRoi/BenefitsPanels";
import { AiRoiState, useAiRoiData } from "../../components/aiRoi/data";
import { WindowCaption, windowAndComparison } from "../../components/aiRoi/ModuleSelector";
import { NeedsAttention } from "../../components/aiRoi/NeedsAttention";
import { KpiSkeletonGrid } from "../../components/ui";
import { attentionOf } from "../../lib/aiRoiAttention";
import { useOverlay } from "../../lib/industry";
import type { AiRoiTabProps } from "./types";

export default function BenefitsTab({ sel, period, options }: AiRoiTabProps) {
  const copy = useOverlay().aiRoi;
  const benefits = useAiRoiData(() => aiRoiV2.benefits(sel, period), [JSON.stringify(sel), period]);
  return (
    <div className="space-y-4" data-testid="ai-roi-tab-benefits">
      <AiRoiState load={benefits} skeleton={<KpiSkeletonGrid />}>
        {(b) => { const all = b.selection.project === "all"; return (
          <div className="space-y-4">
            <WindowCaption months={b.months} missing={{ actual: b.missing_months.actual, compare: [] }}
                           firstPeriod={b.selection.first_period} />
            <NeedsAttention copy={copy} scope={windowAndComparison({ months: b.months, compare: "budget", against: "vs plan" })}
                            items={attentionOf([b.attention], copy)} clear="Benefits are on plan, measured and validated." />
            <BenefitsTiles b={b} copy={copy} />
            <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
              <BenefitsByType b={b} copy={copy} />
              {all ? <BenefitsByProject b={b} copy={copy} options={options} /> : <BenefitsTrend b={b} copy={copy} />}
            </div>
            {all && <BenefitsTrend b={b} copy={copy} wide />}
            <EvidenceAndValidation b={b} copy={copy} />
            <FlaggedClaims b={b} copy={copy} options={options} />
            <UpliftAndContext b={b} copy={copy} />
          </div>
        ); }}
      </AiRoiState>
    </div>
  );
}
