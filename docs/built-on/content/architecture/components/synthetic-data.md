---
title: Synthetic data
description: The deterministic synthetic company behind every industry, the issues seeded into it, and how each industry is copied from it.
sidebar_position: 3
---

## What it does

`data_generation/` builds one synthetic company, deterministically (seed 42), shaped
like a real month-end close. It lands in Unity Catalog in the `baseline_*` schemas,
and each industry is then copied from it. All of it is synthetic.

## What it creates

- **ERP feeds:** the org hierarchy (`dim_org`), chart of accounts, GL journal
  entries, and subledgers for AP, AR, payroll, fixed assets, inventory, sales orders,
  procurement, bank and staff expenses, plus a budget forecast and KPI history.
- **Close-folder spreadsheets:** accruals, reclasses, intercompany and FX overlays,
  in a Unity Catalog volume that stands in for a shared "Month-End Close" folder.
- **Close documents:** synthetic PDFs (competitor filings and contracts) for
  [Close Support](./close-support.md).

## Seeded issues

The data carries deliberate problems so the checks have something to find: a
reconciliation timing break, an unbalanced journal batch, an invoice pointing at an
unknown account, a stale source feed, a renamed spreadsheet column, inventory and
bank control breaks, and a purchase order that doesn't match its invoice.
`output/landing/seeded_issues_manifest.json` lists them.

## Industries

`seed_industries.py` copies the baseline into each industry's own
`{industry}_raw/_close/_serving/_ops` schemas and relabels it from
`industry_profiles.py`. Display names change; ids stay the same.

## Where it lives

`generate_close_data.py`, `generate_close_documents.py`, `load_to_uc.py`,
`load_documents.py` and `seed_industries.py`. Setup steps: `data` and `industries`.

More: [data_generation/README.md](https://github.com/databricks-industry-solutions/office_of_cfo/blob/main/data_generation/README.md).
