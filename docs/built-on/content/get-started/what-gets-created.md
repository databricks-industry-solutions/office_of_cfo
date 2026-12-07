---
title: What gets created
description: The schemas, warehouse, Lakebase project, pipeline, job, app, Genie spaces and dashboards that setup creates, and the access it grants.
sidebar_position: 3
---

| Resource | Name (defaults) | Notes |
|---|---|---|
| Unity Catalog schemas | `office_of_cfo.baseline_*`, `office_of_cfo.<industry>_{raw,close,serving,ops}` | 24 schemas of synthetic data, plus `app_ops` if you enable the usage job. |
| SQL warehouse | `office-of-cfo-warehouse` | Serverless, Small, stops after 10 idle minutes. |
| Lakebase Autoscaling project | `office-of-cfo` | One database per industry (`close_<industry>`), 0.5 to 2 CU, scales to zero after 5 idle minutes. |
| Lakeflow pipeline | `[default] Office of the CFO — Self-Healing Close` | Serverless; setup runs it once. |
| Job | `office-of-cfo-ai-gateway-usage-refresh` | **Paused.** Optional; needs `SELECT` on `system.ai_gateway`. |
| Databricks App | `office-of-cfo` | Runs as its own service principal. |
| Genie spaces | one self-service space, plus one AI ROI space per industry | `CAN_RUN` for the workspace `users` group (everyone in the workspace). |
| AI/BI dashboards | `AI ROI — <Industry>` | Published; `CAN_READ` for `users`. |

The bundle gives the app's service principal a Lakebase role that owns the five
`close_<industry>` databases, so the app creates its own tables on first use and
nothing needs attaching by hand. In Unity Catalog, setup grants the same service
principal `USE CATALOG`, plus read and write on the solution's schemas only. To
limit who can open the Genie spaces and dashboards, change their sharing after
setup.

The warehouse and Lakebase stop on their own when idle. The app's compute keeps
running until you stop it (`databricks apps stop office-of-cfo`) or remove the
solution.
