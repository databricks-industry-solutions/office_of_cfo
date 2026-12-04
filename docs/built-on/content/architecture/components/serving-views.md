---
title: Serving views
description: The views the app and Genie read, including the trial balance, which recomputes from governed data whenever it is read.
sidebar_position: 5
---

## What it does

The serving layer is a set of views over the governed close tables, so it
recomputes on every read. An adjustment the app posts flows into the trial balance
straight away, with no batch job in between.

## What it creates

| Object | Purpose |
|---|---|
| `posted_adjustments` (table) | The adjustments posted through the app, which feed the trial balance |
| `v_postings` | GL entries and posted adjustments, normalised |
| `account_balance_by_bu` | Signed balances per account and business unit |
| `trial_balance` | One row per account, with debit and credit columns |
| `trial_balance_dq` | The trial balance carrying the close's data-quality badge |
| `opex_variance` | Operating expenses, actual against forecast, by account and business unit |
| `close_metrics` (metric view) | Governed measures such as revenue, operating expenses and net income, for Genie and dashboards |

The views run on the serverless SQL warehouse. Each industry gets its own copy in
`{industry}_serving`.

## Where it lives

`serving/build_serving.py`. Setup step: `baseline`, then `industries` for the
per-industry copies.

More: [serving/README.md](https://github.com/databricks-industry-solutions/office_of_cfo/blob/main/serving/README.md).
