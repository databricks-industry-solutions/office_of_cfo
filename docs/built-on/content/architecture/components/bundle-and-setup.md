---
title: Bundle and setup
description: The bundle that defines the solution's infrastructure, and the setup script that installs it in ten resumable steps.
sidebar_position: 2
---

## What it does

`databricks.yml` and `resources/` are the bundle: the infrastructure as code for
the solution. `scripts/setup.py` drives a full install on top of it, in ten steps
that are each idempotent, so a failed run resumes with `--from <step>`.

## What the bundle creates

| File | Resource |
|---|---|
| `resources/warehouse.sql_warehouse.yml` | The serverless SQL warehouse |
| `resources/lakebase.postgres.yml` | The Lakebase Autoscaling project, with one database per industry |
| `resources/close_pipeline.pipeline.yml` | The Lakeflow close pipeline |
| `resources/ai_roi_usage.job.yml` | The AI Gateway usage-refresh job (paused) |
| `resources/app.app.yml` | The Databricks App and its environment |

The variables it accepts are listed in [Configuration](../../operate/configuration.md).

## The setup steps

| Step | What it runs |
|---|---|
| `catalog` | Creates the catalog if it doesn't exist |
| `deploy` | Deploys the bundle |
| `data` | Generates the synthetic company and documents, and loads them into Unity Catalog |
| `pipeline` | Runs the close pipeline |
| `baseline` | Builds the serving views, Close Support and governance for the baseline company |
| `industries` | Copies the baseline into each industry's schemas and relabels it |
| `grants` | Grants the app's service principal access to the solution's schemas |
| `genie` | Creates and curates the Genie spaces |
| `dashboards` | Builds and publishes the AI/BI dashboards |
| `app` | Deploys and starts the app |

Run a range with `--from` and `--to`, one step with `--only`, and remove everything
with `--teardown`.

## Where it lives

`databricks.yml`, `resources/`, `scripts/setup.py`, and
`data_generation/_common.py` for the configuration every setup script reads.
