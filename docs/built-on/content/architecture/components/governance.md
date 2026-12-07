---
title: Governance and lineage
description: The ZeroOps insights inbox that proposes repairs for a person to approve, and the lineage that traces every number to its source.
sidebar_position: 6
---

## What it does

Two things close the loop on data quality and audit:

- **The ZeroOps insights inbox** (`zeroops_insights`) turns the pipeline's real
  data-quality results into signals: detect, triage, diagnose, propose a repair, and
  wait for a person to approve it. A renamed spreadsheet column is resolved
  automatically; an unbalanced batch, an unknown account, a stale feed or a
  reconciliation break waits for the Controller.
- **Lineage:** Unity Catalog records lineage across the whole build, from a
  close-folder spreadsheet through `close_adjustments`, `v_postings` and
  `account_balance_by_bu` to `trial_balance`. `close_adjustments` keeps the original
  file and the analyst who submitted it, and the key tables carry descriptive
  comments.

## Trace a number

1. In Catalog Explorer, open `{industry}_serving.trial_balance` and its **Lineage** tab.
2. Walk upstream to `gl_journal_entries`, `posted_adjustments` or `close_adjustments`.
3. For a value that came from a spreadsheet, continue to the close-folder file, and
   read its `source_spreadsheet` and `submitted_by` columns.
4. Check the period's evidence in `{industry}_ops.dq_results` and
   `{industry}_ops.zeroops_insights`.

## Where it lives

`governance/build_governance.py` and `governance/governance.sql`. Setup step:
`baseline`, then `industries` for the per-industry copies.

More: [governance/README.md](https://github.com/databricks-industry-solutions/office_of_cfo/blob/main/governance/README.md).
