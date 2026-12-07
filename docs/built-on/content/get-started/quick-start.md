---
title: Quick start
description: What you need in your workspace and on your machine, and the one command that installs the app.
sidebar_position: 1
---

## What you need

| | |
|---|---|
| **Workspace** | AWS or Azure, with Unity Catalog, serverless compute (SQL warehouses, Lakeflow pipelines, Databricks Apps), Lakebase Autoscaling, and AI Functions (`ai_query`, `ai_parse_document`). |
| **Permissions** | A workspace admin has everything needed. Otherwise you need permission to create serverless SQL warehouses, Lakebase projects, Databricks Apps, pipelines, jobs, Genie spaces and AI/BI dashboards. You also need either `CREATE CATALOG` on the metastore, or `USE CATALOG` and `CREATE SCHEMA` on an existing catalog. Setup grants the app's service principal access to the schemas it creates, which works because you own them. |
| **On your machine** | [Databricks CLI](https://docs.databricks.com/aws/en/dev-tools/cli/install) v1.20 or later, [uv](https://docs.astral.sh/uv/getting-started/installation/) and git. You only need Node.js to work on the frontend. |
| **Optional** | [Genie Code CLI](https://docs.databricks.com/aws/en/genie-code/genie-code-cli), for the [guided install](./genie-code.md). |

## Install

```bash
git clone https://github.com/databricks-industry-solutions/office_of_cfo.git office-of-cfo && cd office-of-cfo
databricks auth login --host https://<your-workspace-url> --profile my-workspace
uv run scripts/setup.py --profile my-workspace --company "<your company>"
```

`--company` is your company's name. The app shows it in the top bar, and the
Competitors benchmarking page asks the model for that company's listed peers. No
company is built into the code. If you leave `--company` out, setup asks for it.
Setup saves the name, so later runs reuse it. To change it, run setup again with
`--company "<new name>" --only app`.

Setup deploys the bundle, generates and loads the sample data, runs the close
pipeline and seeds the industries (all five by default). It then creates the Genie
spaces and AI/BI dashboards, grants the app access, starts the app and prints its
URL. A full install takes about 45 minutes, most of it seeding the five
industries, and stores under 10 MB of data. Setup prints `=== <step> ===` before
each step, and every step is idempotent: if one fails, fix the cause and resume
with `--from <step>`.

To install only some industries, add `--industries`, for example
`--industries consumer,fsi`. The app then lists only those, and each industry you
leave out saves about 7 minutes.

Setup creates a catalog called `office_of_cfo`. To use a catalog you already have
instead:

```bash
uv run scripts/setup.py --profile my-workspace --company "<your company>" --var catalog=<your_catalog>
```
