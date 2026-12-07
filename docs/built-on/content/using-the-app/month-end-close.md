---
title: Month-End Close
description: "The close pages and what runs behind them: ingest, data quality, the trial balance and the approval workflow."
sidebar_position: 2
---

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
