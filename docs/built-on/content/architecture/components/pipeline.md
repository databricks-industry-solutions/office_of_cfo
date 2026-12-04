---
title: Close pipeline and data quality
description: The Lakeflow pipeline that ingests the close data into governed tables, runs the data-quality checks and finds reconciliation breaks.
sidebar_position: 4
---

## What it does

A Lakeflow Spark Declarative Pipeline ingests the subledgers, the GL and the
close-folder spreadsheets into governed Unity Catalog tables. Auto Loader picks up
the spreadsheets with schema evolution, so a renamed column is captured rather than
silently dropped. Declared data-quality expectations flag problems instead of
dropping rows, so breaks stay visible.

## What it creates

- **`baseline_close`:** the governed close tables, including `close_adjustments`,
  which keeps each spreadsheet's provenance (`source_spreadsheet`, `submitted_by`).
- **`baseline_ops.recon_breaks`:** subledger-to-GL reconciliation by control account
  and business unit, with the breaks that need a person's judgment.
- **`baseline_ops.dq_results`:** one row per check across six dimensions:
  completeness, freshness, validity, referential integrity, reconciliation and
  schema evolution.
- **`baseline_ops.dq_summary`:** the single go/no-go badge for the close.

## Where it lives

`pipelines/src/transformations/` (ingest, governed close, data quality), deployed by
`resources/close_pipeline.pipeline.yml`. Setup step: `pipeline`. To run it again on
its own:

```bash
databricks bundle run close_pipeline --profile <profile>
```

More: [pipelines/README.md](https://github.com/databricks-industry-solutions/office_of_cfo/blob/main/pipelines/README.md).
