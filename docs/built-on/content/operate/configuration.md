---
title: Configuration
description: The bundle variables setup accepts, a second copy in the same workspace, and how to remove the solution.
sidebar_position: 1
---

Set any of these with `--var name=value` (setup passes them to every bundle
command), or create a git-ignored `databricks.local.yml` with your own target.

| Variable | Default | What it controls |
|---|---|---|
| `catalog` | `office_of_cfo` | The catalog for every schema the solution creates. Setup creates it if it's missing. |
| `app_name` | `office-of-cfo` | The app name; it also names the SQL warehouse. |
| `lakebase_project` | `office-of-cfo` | The Lakebase Autoscaling project id. |
| `close_period` | `2026-06` | The month-end that the sample data closes. |
| `industries` | all five | Comma-separated industries to install and show. Set it with `--industries`. |
| `company_name` | *(asked by setup)* | Your company: the name in the top bar, and the company whose peers benchmarking suggests. Set it with `--company`. |
| `contact_email` | the deploying user | The contact address for SEC EDGAR lookups. Set it if you deploy as a service principal. |

Setup fills in the Genie space and dashboard variables in `databricks.yml`, so you
don't set them. It records the ids it created in `.databricks/bundle/<target>/`
(git-ignored), so running it again updates the same spaces and dashboards instead
of creating new ones. To install a second, separate copy in the same workspace,
add a target in `databricks.local.yml` with different `app_name`,
`lakebase_project` and `catalog` values, and pass `--target <name>`.

## Remove it

```bash
uv run scripts/setup.py --profile my-workspace --teardown
```

After you type `delete` to confirm, this deletes the app, warehouse, Lakebase
project, pipeline, job, Genie spaces, dashboards and every schema the solution
created. It keeps the catalog itself, in case it holds anything else. If setup
created the catalog, drop it yourself (`DROP CATALOG office_of_cfo CASCADE`).
