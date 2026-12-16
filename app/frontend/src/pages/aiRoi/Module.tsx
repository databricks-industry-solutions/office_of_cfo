import { useCallback, useMemo, type ComponentType } from "react";
import { aiRoiV2 } from "../../api";
import { AssetLinks } from "../../components/aiRoi/AssetLinks";
import { AiRoiState, cachedDefinitions, cachedOptions, useAiRoiData } from "../../components/aiRoi/data";
import { ExportButton } from "../../components/aiRoi/ExportButton";
import { ModuleSelector, selectionLabels } from "../../components/aiRoi/ModuleSelector";
import { useIndustry, useOverlay } from "../../lib/industry";
import { effectivePeriod, lastClosed, selectionFromQuery, selectionToQuery, validSelection } from "../../lib/aiRoiFormat";
import { DefinitionsProvider } from "../../lib/aiRoiTerms";
import { monthLabel } from "../../lib/demoCalendar";
import type { PageId } from "../../nav";
import BenefitsTab from "./BenefitsTab";
import ClaimsTab from "./ClaimsTab";
import OverviewTab from "./OverviewTab";
import SpendTab from "./SpendTab";
import type { AiRoiTabId, AiRoiTabProps } from "./types";

/** Tabs that compare with budget and plan whatever the selection's comparison. */
const AGAINST: Partial<Record<AiRoiTabId, string>> = {
  "ai-roi-spend": "vs budget and plan", "ai-roi-benefits": "vs plan",
};

const TABS: Record<AiRoiTabId, ComponentType<AiRoiTabProps>> = {
  "ai-roi-overview": OverviewTab,
  "ai-roi-spend": SpendTab,
  "ai-roi-benefits": BenefitsTab,
  "ai-roi-claims": ClaimsTab,
};

/** Tabs without the entity / project / window selection (the claims queue has its own filters). */
const NO_SELECTOR = new Set<AiRoiTabId>(["ai-roi-claims"]);

/** The AI ROI module (lazy-loaded): its selection lives in the hash, its period follows the global picker. */
export default function AiRoiModule({ page, hashQuery, period, onNavigate, canApprove = false, actor }: {
  page: AiRoiTabId;
  hashQuery: string;
  period: string;
  onNavigate: (page: PageId, query?: string) => void;
  canApprove?: boolean;
  actor?: string;
}) {
  const { industry } = useIndustry();
  const options = useAiRoiData(() => cachedOptions(industry, aiRoiV2.options), [industry]);
  // the explanations load beside the options (one small read each), so a tab never draws without its labels
  const definitions = useAiRoiData(() => cachedDefinitions(industry, aiRoiV2.definitions), [industry]);
  const onQuery = useCallback((q: string) => onNavigate(page, q), [onNavigate, page]);
  return (
    <div className="ai-roi-surface min-w-0 space-y-5" data-testid="ai-roi-module">
      <AiRoiState load={options}>
        {(opts) => (
          <AiRoiState load={definitions}>
            {(defs) => (
              <DefinitionsProvider value={defs}>
                <Tab page={page} options={opts} hashQuery={hashQuery} period={period} onQuery={onQuery}
                     canApprove={canApprove} actor={actor} />
              </DefinitionsProvider>
            )}
          </AiRoiState>
        )}
      </AiRoiState>
    </div>
  );
}

function Tab({ page, options, hashQuery, period, onQuery, canApprove, actor }: {
  page: AiRoiTabId; options: AiRoiTabProps["options"]; hashQuery: string; period: string;
  onQuery: (q: string) => void; canApprove: boolean; actor?: string;
}) {
  const sel = useMemo(() => validSelection(selectionFromQuery(hashQuery), options), [hashQuery, options]);
  const { aiRoi: copy, label } = useOverlay();
  const View = TABS[page];
  if (NO_SELECTOR.has(page)) {
    return <View sel={sel} period={effectivePeriod(period, options)} options={options} query={hashQuery}
                 onQuery={onQuery} canApprove={canApprove} actor={actor} />;
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <ModuleSelector sel={sel} period={effectivePeriod(period, options)} options={options} copy={copy}
                        against={AGAINST[page]}
                        onChange={(next) => onQuery(selectionToQuery(next, hashQuery))} />
        <div className="flex items-center gap-2">
          <AssetLinks links={options.links} />
          <ExportButton sel={sel} period={effectivePeriod(period, options)} copy={copy}
                        context={{ industry: label, ...selectionLabels(sel, options, copy) }} />
        </div>
      </div>
      {lastClosed(options) !== options.close_period && (
        <p className="pt-2 text-xs text-fg-muted" data-testid="ai-roi-close-note">
          Figures run to {monthLabel(lastClosed(options))}, the last closed month. {monthLabel(options.close_period)} is
          still in close: the charts show it as an estimate, with its pending claims.
        </p>
      )}
      <View sel={sel} period={effectivePeriod(period, options)} options={options} query={hashQuery}
            onQuery={onQuery} />
    </div>
  );
}
