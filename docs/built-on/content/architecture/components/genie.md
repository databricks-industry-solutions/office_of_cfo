---
title: Genie spaces
description: The curated self-service Genie space and the AI ROI Genie spaces, one per industry, and how they are built.
sidebar_position: 7
---

## What it does

Genie answers the CFO's questions in plain language from the governed numbers, and
also from whether those numbers can be trusted.

- **Self-service space, one per industry.** It is kept to four objects:
  `close_metrics` (the metric view), `opex_variance`, `dq_summary` and
  `recon_breaks`. A curated knowledge store comes with it: example SQL for the
  sample questions, text instructions, SQL expressions, join relationships and
  benchmark questions.
- **AI ROI space, one per industry**, for the AI ROI module.

## Access

Setup gives the workspace `users` group `CAN_RUN` on the spaces, and the app's
service principal needs `CAN_RUN` too. Genie calls from the app use the viewer's
token first, and fall back to the service principal when that token lacks Genie
scope.

## Where it lives

- `genie/genie_space.yaml`: the self-service space's tables, description and sample
  questions.
- `genie/curate_space.py`: deploys the curated knowledge store.
- `genie/question_sets.md`: the question sets.
- `genie/ai_roi/`: builds and deploys the AI ROI spaces.

Setup step: `genie`. It records the space ids so later runs update the same spaces.

More: [genie/README.md](https://github.com/databricks-industry-solutions/office_of_cfo/blob/main/genie/README.md)
and [genie/ai_roi/README.md](https://github.com/databricks-industry-solutions/office_of_cfo/blob/main/genie/ai_roi/README.md).
