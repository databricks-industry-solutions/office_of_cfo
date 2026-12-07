---
title: Close Support
description: "Document processing for the close: AI Functions parse synthetic filings and contracts into governed tables the Close Support page reads."
sidebar_position: 9
---

## What it does

Close Support turns unstructured close documents into governed data. The documents
are synthetic PDFs: competitor annual-report filings, and vendor and customer
contracts with renewal dates, payment terms, liability caps and a few seeded risk
clauses.

1. `ai_parse_document` parses each PDF once.
2. `ai_extract` pulls out the competitor KPIs and the contracts' facts.
3. `ai_query` adds a risk assessment for each contract.

## What it creates

- **Close tables:** `close_documents_parsed`, `close_documents_elements`,
  `competitor_benchmarks`, `contract_obligations` and `close_documents_catalog`.
- **Serving views:** `close_documents_catalog`, `contract_obligations` and
  `competitor_benchmark_vs_us`, which the app's Close Support page reads.

It needs `ai_parse_document` to be available in your workspace's region, and
`ai_query` uses the `databricks-claude-sonnet-4-5` serving endpoint.

## Where it lives

- `close_support/build_close_support.py`, which runs `build_close_support.sql`, then
  `serving_close_support.sql`.
- The documents come from `data_generation/generate_close_documents.py` and are
  loaded by `load_documents.py`.

Setup steps: `data` creates the documents, `baseline` builds the tables.
