---
title: AI ROI dashboards
description: One published AI/BI dashboard per industry for the AI ROI module, built from deterministic payloads.
sidebar_position: 8
---

## What it does

Setup publishes one AI/BI dashboard per industry, named `AI ROI — <Industry>`. The
dashboard payloads are built deterministically, without touching the workspace, and
then created or updated in it. Their ids and URLs are recorded, so the app can link
to them and later runs update the same dashboards.

Live AI Gateway usage appears only after you unpause the usage job
(`resources/ai_roi_usage.job.yml`) and grant it `SELECT` on `system.ai_gateway`.
Until then, AI ROI shows no live usage.

## Access

The dashboards are published with `CAN_READ` for the workspace `users` group. To
limit who can open them, change their sharing after setup.

## Where it lives

`aibi/ai_roi/build.py` builds the payloads and `aibi/ai_roi/deploy.py` deploys them.
Setup step: `dashboards`.

More: [aibi/ai_roi/README.md](https://github.com/databricks-industry-solutions/office_of_cfo/blob/main/aibi/ai_roi/README.md).
