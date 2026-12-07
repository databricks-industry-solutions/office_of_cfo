---
title: Introduction
description: What the Office of the CFO app is, what's in it, and the Databricks terms these docs use.
sidebar_position: 1
slug: /
---

A month-end close and FP&A app for finance teams, built on Databricks. It runs as
one Databricks App (React and FastAPI), comes with sample data for five
industries, and installs into your own workspace with one command.

Many finance teams run the close on spreadsheets that are hard to inventory,
validate or trace. This solution moves those spreadsheets, and every subledger
feed, onto one governed platform in Unity Catalog. Data-quality checks catch
reconciliation breaks and propose repairs for someone to approve. The trial
balance is computed from the governed data whenever it is read. Accountants post
adjustments in the app instead of in Excel, and controllers approve them. The CFO
asks questions in plain language through Genie, and every number traces back to
its source. On top of the close, the FP&A pages use 24 months of governed history
for trends, variance, scenarios and peer benchmarking.

All data is synthetic. Setup generates a sample company for each industry and
creates everything else in your workspace: the pipeline, a Lakebase project,
Genie spaces, dashboards and the app.

## What's in the app

1. **Close Dashboard** shows where the current close stands: tasks by owner,
   approvals waiting, and a data-quality badge that tells you whether today's
   numbers can be trusted.
2. **Reconciliation Breaks** lists subledgers that don't tie to the GL, with the
   invoices behind each gap. An accountant posts a correcting adjustment, a
   controller approves it (four-eyes), and the trial balance picks it up on the
   next refresh.
3. **Ask Genie** (bottom right) answers questions such as "What's our
   operating-expense variance to forecast this month, and which business unit is
   driving it?" from the same governed numbers.
4. **FP&A** covers variance against budget and prior year, 24 months of history,
   scenario planning, and benchmarking against listed peers' public filings. The
   model suggests the peers for the company you name at install.

Switch industry in **Settings**, and switch persona (CFO, Controller or
Accountant) in the top bar. The same screens change their labels and data scope
for each.

| Close Dashboard (Controller) | Reconciliation Breaks (Accountant) |
|---|---|
| ![Close Dashboard: go/no-go, close progress, data-quality checks and task breakdown](/img/screenshots/close-dashboard.png) | ![Reconciliation Breaks: an inventory subledger that does not tie to the GL, with Explain and Post adjustment](/img/screenshots/reconciliation-breaks.png) |

![FP&A overview for the Financial Services industry: bank headline KPIs, budget variance and cash-flow reconciliation](/img/screenshots/fpa-overview-financial-services.png)

*Screenshots from a fresh install for a fictional company, "Acme Corp". The FP&A
overview shows the Financial Services industry.*

## Databricks terms used here

| Term | What it is here |
|---|---|
| **Unity Catalog** | Where all the governed finance tables live, with permissions and lineage. |
| **Lakeflow pipeline** | The ingest job that loads subledgers and close-folder spreadsheets and runs the data-quality checks. |
| **SQL warehouse** | The compute that runs the app's reports and the trial balance. |
| **Lakebase** | A managed Postgres database: the system of record for close tasks, adjustments and approvals. |
| **Genie** | Natural-language questions and answers over the governed tables. |
| **AI/BI dashboard** | A published dashboard (here, AI ROI for each industry). |
| **Databricks App** | Hosts the web app itself, running as its own service principal. |
| **Bundle** | `databricks.yml` and `resources/`: the infrastructure as code that creates all of the above. |
