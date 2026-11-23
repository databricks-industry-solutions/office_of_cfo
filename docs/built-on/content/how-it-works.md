---
title: How it works
description: The five industries, the Month-End Close and FP&A modules, the period picker, personas and scope, and the source systems.
sidebar_position: 3
---

## Five industries

The app serves five industries, each with synthetic FY2025 figures. Each one is a
generic company of its type. Its headline figures are illustrative and don't
match any real company's reported results.

| id | label | basis |
|------------|---------------------|--------------------|
| `consumer` | Consumer Goods | Global home & personal care and foods group |
| `software` | Software & SaaS | Global enterprise SaaS vendor |
| `fsi` | Financial Services | European retail & wholesale bank |
| `energy` | Energy & Utilities | Integrated energy company (USD) |
| `capmarkets` | Capital Markets | Global ETP market maker |

Each industry has its own data (`{catalog}.{industry}_{raw,close,serving,ops}`),
its own Lakebase database (`close_{industry}`) and its own headline KPIs. All
industries share the same pages, and you switch between them in **Settings**.

**Month-End Close** and **FP&A** are the two working modules. Treasury and Tax
appear in the module bar as placeholders. The command palette (⌘/) and the
**Genie** window are available from every page.

## Month-End Close

| Topic | Pages |
|-------|--------|
| Overview | Close Dashboard |
| Close Execution | Tasks, Approvals (four-eyes: post, approve, sign off) |
| Ledger & Variance | Trial Balance, Reconciliation Breaks |
| Reporting | Financial Statements |
| Data & Audit | Lineage & Data Quality |

Behind those pages:

- A spreadsheet on-ramp (Lakeflow Connect and Auto Loader) ingests close-folder
  spreadsheets and adapts when their columns change.
- A Lakeflow pipeline with built-in data-quality checks ingests the subledgers and
  the GL and flags breaks. A ZeroOps insights inbox proposes repairs, which a
  person approves.
- The trial balance is recomputed when it's read, so an adjustment posted in the
  app flows straight through.
- Reconciliation and adjustments run on **Lakebase** (Postgres), which holds the
  Accountant → Controller → CFO approval workflow and is the system of record for
  adjustments.
- Genie gives the CFO self-service answers, and Unity Catalog provides governance
  and lineage.

## FP&A

| Topic | Pages |
|-------|--------|
| Overview | Executive KPIs: working capital (DSO, DPO, DIO, CCC) and the industry's headline tiles |
| Performance & Trends | Variance Analysis, Historical Insights, Market Insights |
| Risk & Insights | Scenario Planning, Concentration Risk |
| Competitors benchmarking | Peers suggested for your company, their public filings, curated metrics and an AI note |

**Variance Analysis** compares the income statement, balance sheet and cash-flow
statement against budget, the prior period or the prior year, with driver
breakdowns, commentary and a visual dashboard.

**Historical Insights** shows how this month compares with history:

- KPI trend explorer (month on month and year on year)
- A normal range from the trailing average, with a z-score flag
- Area leaderboard (best and worst month on month)
- CCC drivers (DSO + DIO − DPO) with CCC overlaid
- Seasonality heatmap
- An `ai_query` narrative based on the computed metrics (left out when `ai_query` isn't available)

**Market Insights** shows commodity, macro and sector signals and driver
sensitivities, and links into Scenario Planning.

**Scenario Planning** projects P&L and cash from driver levers. You can draft,
commit and publish plans, and compare eligible plans with the baseline.

**Concentration Risk** is the live exposure graph. **Competitors benchmarking**
asks the model (`ai_query`) for the listed peers of the company you named at
install, keeps those whose public XBRL filings (ESEF or SEC EDGAR) yield metrics,
and benchmarks them. You can also search for any listed company by name or ticker.

Three more pages are built but hidden from the navigation: Payment Behaviour,
Stress Test and Inventory Exposure. Their APIs still work, and the generator still
builds the payment-behaviour profiles.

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
