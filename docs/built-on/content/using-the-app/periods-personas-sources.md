---
title: Periods, personas and source systems
description: How the period picker works, the three personas and their scope, and the synthetic source systems.
sidebar_position: 4
---

## History and the period picker

The sample data holds 24 months of history. The period picker in the top bar sets
the month for the reporting pages: Executive KPIs, Trial Balance, Financial
Statements, Variance Analysis, Exposure, Historical Insights and the other FP&A
reports. The close workflow (Tasks, Approvals, data quality and reconciliation)
always shows the active close.

The serving layer makes the accounting rules explicit:

- The balance sheet is cumulative through the selected period (a running total in
  `account_balance_asof`), so selecting a month shows the position at that
  month-end.
- The income statement and trial balance show that period's activity only.
- `kpi_history` is computed from the per-period GL at every scope: consolidated,
  region, legal entity, business unit and business line.

## Personas and scope

The same three personas apply to every industry:

- **CFO**: the consolidated view, read-only, with drill-down and Genie; signs off
  the close.
- **Controller**: one geography or business line, with KPIs, close readiness,
  variance and tasks.
- **Accountant**: the transactional workbench, with reconciliation, data quality,
  correcting entries and tasks.

The persona switcher in the top bar changes the navigation, the landing page and
the data scope. Scope follows the org hierarchy (Region → Country → Legal Entity →
Business Unit), crossed with Business Line, and every query is filtered to it. The
ids are the same in every industry; only the display names change.

## Source systems

The finance domains are synthetic subledgers, each labelled with a typical source
system: **SAP** (GL, AR, AP, Inventory, Product Costs, Sales Orders, Procurement,
Fixed Assets), **Workday** (Payroll, Staff Expenses), **AFAS** (the Netherlands
legal entity) and a **Bank Feed**. **Lineage & Data Quality** shows live coverage
(row counts and freshness) and order-to-cash and procure-to-pay lineage.
