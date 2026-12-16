import type { AiRoiCompare, AiRoiOptions, AiRoiProjectOption, AiRoiScopeType, AiRoiSelection } from "../../api";
import { compareLabel, missingNote, monthsLabel } from "../../lib/aiRoiFormat";
import type { AiRoiCopy } from "../../lib/industries";
import { Select, type SelectOption } from "../ui";
import { CompareSelect, PeriodPicker } from "./PeriodPicker";

const LEVEL: Record<Exclude<AiRoiScopeType, "consolidated">, string> = {
  region: "Region", legal_entity: "Legal entity", business_unit: "Business unit", business_line: "Business line",
};

/** Entity options as a tree: each region, its legal entities, their business units; then business lines. A legal
 *  entity with one business unit is one line (the same figures), hinted with the unit's name, as the tables show it. */
export function entityOptions(options: AiRoiOptions): SelectOption[] {
  const out: SelectOption[] = [{ value: "consolidated:ALL", label: "Consolidated" }];
  for (const r of options.regions) {
    out.push({ value: `region:${r.region}`, label: `All of ${r.region}`, hint: LEVEL.region, group: r.region });
    for (const le of r.legal_entities) {
      const only = le.business_units.length === 1 ? le.business_units[0].business_unit_name : null;
      out.push({ value: `legal_entity:${le.legal_entity_id}`, label: le.legal_entity_name,
        hint: only && only !== le.legal_entity_name ? only : LEVEL.legal_entity, group: r.region });
      if (only) continue;
      for (const bu of le.business_units) {
        out.push({ value: `business_unit:${bu.business_unit_id}`, label: bu.business_unit_name,
          hint: LEVEL.business_unit, group: r.region });
      }
    }
  }
  for (const line of options.business_lines) {
    out.push({ value: `business_line:${line}`, label: line, group: LEVEL.business_line });
  }
  return out;
}

/** Does ``project`` have figures in the entity ``sel`` picks? (Consolidated, or a server that doesn't say: yes.) */
export function hasData(project: AiRoiProjectOption, sel: Pick<AiRoiSelection, "scope_type" | "scope_id">,
                        options: AiRoiOptions): boolean {
  const { scope_type: type, scope_id: id } = sel;
  if (type === "consolidated" || !project.business_units) return true;
  if (type === "business_line") return (project.business_lines ?? []).includes(id);
  const units = options.regions.filter((r) => type !== "region" || r.region === id)
    .flatMap((r) => r.legal_entities).filter((le) => type !== "legal_entity" || le.legal_entity_id === id)
    .flatMap((le) => le.business_units.map((u) => u.business_unit_id)).filter((u) => type !== "business_unit" || u === id);
  return units.some((u) => project.business_units!.includes(u));
}

/** The projects with figures in the chosen entity first; the others below, greyed out, under "No data for …". */
export function projectOptions(options: AiRoiOptions, copy: AiRoiCopy,
                               sel?: Pick<AiRoiSelection, "scope_type" | "scope_id">): SelectOption[] {
  const entity = sel && entityOptions(options).find((o) => o.value === entityValue(sel, options))?.label;
  const opt = (p: AiRoiProjectOption, group: string, disabled = false) => ({ value: p.project_code,
    label: p.project_name, hint: p.project_code, group, disabled });
  const withData = options.projects.filter((p) => !sel || hasData(p, sel, options));
  const without = options.projects.filter((p) => !withData.includes(p));
  return [
    { value: "all", label: `All ${copy.groupingNoun}` },
    ...withData.map((p) => opt(p, copy.groupingLabel)),
    ...without.map((p) => opt(p, `No data for ${entity ?? "this entity"}`, true)),
    { value: "none", label: copy.bucketLabels.NO_PROJECT, group: " " },
  ];
}

/** The entity control's value for ``sel``: a business unit that is its legal entity's only one shows as the legal
 *  entity's line (a link or an older bookmark may still name the unit). */
export function entityValue(sel: Pick<AiRoiSelection, "scope_type" | "scope_id">, options: AiRoiOptions): string {
  if (sel.scope_type === "business_unit") {
    const le = options.regions.flatMap((r) => r.legal_entities)
      .find((l) => l.business_units.length === 1 && l.business_units[0].business_unit_id === sel.scope_id);
    if (le) return `legal_entity:${le.legal_entity_id}`;
  }
  return `${sel.scope_type}:${sel.scope_id}`;
}

/** The selection after picking ``value`` in the entity or the project control. */
export function applyChoice(sel: AiRoiSelection, control: "entity" | "project", value: string): AiRoiSelection {
  if (control === "project") return { ...sel, project: value };
  const i = value.indexOf(":");
  return { ...sel, scope_type: value.slice(0, i) as AiRoiScopeType, scope_id: value.slice(i + 1) };
}

/** The module's own selection: entity, project (or desk), the window (quick picks or a range of months) and the
 *  comparison. */
export function ModuleSelector({ sel, period, options, copy, onChange, against }: {
  sel: AiRoiSelection;
  /** the month the global picker is on (the quick picks end in it) */
  period: string;
  options: AiRoiOptions;
  copy: AiRoiCopy;
  onChange: (sel: AiRoiSelection) => void;
  /** The tab compares with this whatever the selection (e.g. "vs budget and plan"): the comparison is kept
   *  for the other tabs but not offered here. */
  against?: string;
}) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2" data-testid="ai-roi-selector">
      <Control label="Entity">
        <Select aria-label="Entity" size="sm" value={entityValue(sel, options)}
                options={entityOptions(options)} onChange={(v) => onChange(applyChoice(sel, "entity", v))} />
      </Control>
      <Control label={copy.groupingLabel}>
        <Select aria-label={copy.groupingLabel} size="sm" value={sel.project}
                options={projectOptions(options, copy, sel)} onChange={(v) => onChange(applyChoice(sel, "project", v))} />
      </Control>
      <Control label="Window" as="div">
        <PeriodPicker sel={sel} period={period} options={options} onChange={onChange} />
      </Control>
      {against ? <span className="text-xs text-fg-muted" data-testid="ai-roi-against">{against}</span> : (
        <Control label="Compare">
          <CompareSelect sel={sel} period={period} onChange={onChange} />
        </Control>
      )}
    </div>
  );
}

function Control({ label, children, as = "label" }: { label: string; children: React.ReactNode; as?: "label" | "div" }) {
  const Tag = as;      // the window picker holds buttons of its own: a div, not a label
  return (
    <Tag className="flex items-center gap-2 text-[11px] uppercase tracking-wide text-fg-subtle">
      <span>{label}</span>
      {children}
    </Tag>
  );
}

/** "Jan–Jun 2026 vs Jan–Jun 2025", from a payload's own months: the window and what it is compared with. The
 *  "Needs attention" box leads with it, so the period every figure on the tab covers is the first thing read. */
export function windowAndComparison({ months, compare, against }: {
  months: { actual: string[]; forecast: string[]; compare: string[] };
  compare: AiRoiCompare;
  /** What the tab compares with, when it is not the selection's comparison (e.g. "vs plan"). */
  against?: string;
}): string {
  return [monthsLabel([...months.actual, ...months.forecast]), against ?? compareLabel(compare, months.compare)]
    .filter(Boolean).join(" ");
}

/** What the window label doesn't say: the forecast months, and the data-start note when it applies. */
export function WindowCaption({ months, missing, firstPeriod }: {
  months: { actual: string[]; forecast: string[]; compare: string[] };
  missing: { actual: string[]; compare: string[] };
  firstPeriod: string | null;
}) {
  const note = missingNote(missing, firstPeriod);
  if (!months.forecast.length && !note) return null;
  return (
    <p className="text-xs text-fg-muted" data-testid="ai-roi-window-caption">
      {months.forecast.length > 0 && <>{monthsLabel(months.forecast)} forecast</>}
      {months.forecast.length > 0 && note && " · "}
      {note && <span className="text-fg-subtle">{note}</span>}
    </p>
  );
}

/** The selection in words, as the controls show it ("Consolidated", "All projects"). */
export function selectionLabels(sel: AiRoiSelection, options: AiRoiOptions, copy: AiRoiCopy) {
  const entity = entityOptions(options).find((o) => o.value === entityValue(sel, options));
  const project = projectOptions(options, copy).find((o) => o.value === sel.project);
  return { entity: entity?.label ?? sel.scope_id, project: project?.label ?? sel.project };
}
