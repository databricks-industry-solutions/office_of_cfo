import type { ReactNode } from "react";
import type { AiRoiSummaryV2, AiRoiValue } from "../../api";
import { useTerms, type Definition } from "../../lib/aiRoiTerms";
import {
  TONE_TEXT, compareLabel, fmtMoneyChange, fmtPointsChange, fmtRatio, fmtShare,
  fmtUsd, missingNote, naLabel, ratioDisplay, fmtTarget, type Tone } from "../../lib/aiRoiFormat";
import type { AiRoiCopy } from "../../lib/industries";
import { Figure, moneyOf } from "./Figure";
import { InfoTip } from "./InfoTip";

function Tile({ def, value, children, testId }: { def: Definition; value: ReactNode; children: ReactNode; testId: string }) {
  return (
    <section className="tile ring-1 ring-line p-5 min-w-0" data-testid={testId}>
      <h3 className="flex items-center text-[11px] uppercase tracking-wide text-fg-subtle">
        {def.title}<InfoTip def={def} />
      </h3>
      <div className="mt-2 text-3xl font-semibold tracking-tight text-fg">{value}</div>
      <dl className="mt-3 space-y-1 text-xs">{children}</dl>
    </section>
  );
}

function Row({ label, def, children, muted = false }: {
  label: string; def?: Definition; children: ReactNode; muted?: boolean;
}) {
  return (
    <div className={`flex items-baseline justify-between gap-3 ${muted ? "text-fg-subtle" : "text-fg-muted"}`}>
      <dt className="flex items-center">{label}{def && <InfoTip def={def} />}</dt>
      <dd className="num text-right">{children}</dd>
    </div>
  );
}

/** "n/a" with the reason when either side of a change is gated. */
function Change({ text, cur, base, tone = "neutral" }: { text: string; cur?: AiRoiValue; base?: AiRoiValue; tone?: Tone }) {
  if (text !== "n/a") return <span className={TONE_TEXT[tone]} data-tone={tone}>{text}</span>;
  const gated = [base, cur].find((v) => v && v.value == null);
  const d = gated ? ratioDisplay(gated) : null;
  return <span className="text-fg-subtle" title={d?.title}>n/a{d?.label ? ` (${d.label})` : ""}</span>;
}

/** The headline: return on token spend, net AI return, token spend and approved benefits, each with its
 *  definition, its measured-or-signed-off floor and its change against the comparison. Only claims finance
 *  has approved count; what is still pending review is shown apart, with a link to the claims. */
export function Headline({ s, copy }: { s: AiRoiSummaryV2; copy: AiRoiCopy }) {
  const D = useTerms(copy);
  const budget = s.selection.compare === "budget";
  const cmp = compareLabel(s.selection.compare, s.months.compare) || "Change";
  const noCompare = missingNote(s.missing_months, s.selection.first_period);
  const b = s.benefits;
  const plan = b.planned ?? 0;
  const measured = b.floor ?? 0;
  const money = (v: number | null) => ({ value: v } as AiRoiValue);
  const toDate = s.rotu.floor_to_date ? " (to date)" : "";
  const target = s.rotu.target;
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4" data-testid="ai-roi-headline">
      <Tile testId="ai-roi-rotu" def={D.rotu} value={<Figure v={s.rotu} />}>
        {target?.value != null && (
          <Row label="Target" def={D.rotu_target}>
            <span data-testid="ai-roi-rotu-target">
              {fmtTarget(target)}
              {s.rotu.value != null && (
                <span className={`ml-1 ${TONE_TEXT[s.rotu.tone]}`} data-tone={s.rotu.tone}>
                  ({fmtPointsChange(s.rotu, target)})
                </span>
              )}
            </span>
          </Row>
        )}
        <Row label={`Measured or signed off${toDate}`} def={D.rotu_floor}><Figure v={s.rotu.floor} /></Row>
        {s.rotu.with_pending && (
          <Row label={`If pending claims are approved${toDate}`} def={D.rotu_with_pending} muted>
            <Figure v={s.rotu.with_pending} />
          </Row>
        )}
        <Row label={cmp} def={D.comparison} muted>
          {/* the earlier return, then the change in points: as the target line reads */}
          {s.rotu.value != null && s.rotu.compare.value != null ? (
            <span data-testid="ai-roi-rotu-compare">
              <Figure v={s.rotu.compare} />
              <span className={`ml-1 ${TONE_TEXT[s.rotu.change_tone]}`} data-tone={s.rotu.change_tone}>
                ({fmtPointsChange(s.rotu, s.rotu.compare)})
              </span>
            </span>
          ) : <Change text="n/a" cur={s.rotu} base={s.rotu.compare} />}
        </Row>
      </Tile>
      <Tile testId="ai-roi-net" def={D.net_ai_return} value={<Figure v={s.net_ai_return} fmt={moneyOf} />}>
        <Row label={`Measured or signed off${toDate}`} def={D.net_ai_return_floor}>
          <Figure v={s.net_ai_return.floor} fmt={moneyOf} />
        </Row>
        <Row label="AI OpEx" def={D.ai_opex}>{fmtUsd(s.ai_opex)}</Row>
        <Row label="AI CapEx (not deducted)" def={D.ai_capex}>{fmtUsd(s.ai_capex)}</Row>
        <Row label={cmp} def={D.comparison} muted>
          <Change text={s.net_ai_return.value == null || s.net_ai_return.compare.value == null ? "n/a"
            : fmtMoneyChange(s.net_ai_return.value, s.net_ai_return.compare.value)}
                  cur={s.net_ai_return} base={s.net_ai_return.compare}
                  tone={s.net_ai_return.change_tone} />
        </Row>
      </Tile>
      <Tile testId="ai-roi-spend" def={D.token_spend} value={<span className="num">{fmtUsd(s.token_spend.value)}</span>}>
        <Row label="% of revenue" def={D.pct_of_revenue}><Figure v={s.context.pct_of_revenue} fmt={fmtShare} /></Row>
        <Row label={budget ? "vs budget" : cmp} def={D.comparison} muted>
          <Change text={fmtMoneyChange(s.token_spend.value, s.token_spend.compare)} base={money(s.token_spend.compare)}
                  tone={s.token_spend.change_tone} />
        </Row>
      </Tile>
      <Tile testId="ai-roi-benefits" value={<span className="num">{fmtUsd(b.realised)}</span>}
            def={(b.forecast ?? 0) ? { ...D.realised_benefits, title: "Benefits (actual + forecast)" } : D.realised_benefits}>
        <Row label="Of plan" def={D.benefits_vs_plan}>
          {plan > 0 ? (
            <span className={TONE_TEXT[b.tone]} data-tone={b.tone}>
              {fmtShare({ value: (b.realised ?? 0) / plan })} of {fmtUsd(plan)}
            </span>
          ) : "no plan"}
        </Row>
        <Row label="Measured or signed off" def={D.benefits_floor}>
          {fmtUsd(measured)}{b.realised ? ` (${fmtShare({ value: measured / b.realised })})` : ""}
        </Row>
        <Row label="Pending review (not counted)" def={D.pending}>
          {(b.pending ?? 0) > 0 ? <a href="#/ai-roi-claims" className="underline-offset-2 hover:underline"
                                     data-testid="ai-roi-pending-link">{fmtUsd(b.pending)}</a> : fmtUsd(b.pending)}
        </Row>
        {(b.forecast ?? 0) !== 0 && <Row label="Forecast" def={D.forecast_benefits}>{fmtUsd(b.forecast)}</Row>}
        <Row label="Flagged (not counted)" def={D.flagged} muted>{fmtUsd(b.flagged)}</Row>
        {!budget && (
          <Row label={cmp} def={D.comparison} muted>
            <Change text={fmtMoneyChange(b.realised, b.compare)} base={money(b.compare)}
                    tone={b.change_tone} />
          </Row>
        )}
      </Tile>
      {noCompare && (
        <p className="text-xs text-fg-subtle md:col-span-2 xl:col-span-4" data-testid="ai-roi-no-compare">
          {noCompare}: comparisons that reach before it show n/a ({naLabel("no_data").toLowerCase()}).
        </p>
      )}
    </div>
  );
}
