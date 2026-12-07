---
title: The app
description: One Databricks App, a FastAPI backend serving a React single-page app, that reads governed views and keeps its workflow state in Lakebase.
sidebar_position: 1
---

## What it does

The Office of the CFO is one Databricks App. A FastAPI backend (`app/server/`)
serves the React single-page app (`app/frontend/`) and its API. One set of pages
serves every industry: per-industry differences come from the declarative overlay
in `app/frontend/src/lib/industries.ts` or from the industry's own data. The active
industry travels on every request in the `X-Industry` header, and the selected
persona in the `X-Persona` header.

## What it reads and writes

- **Governed data** through the SQL warehouse (`app/server/warehouse.py`): the
  serving views, trial balance, statements and KPIs of the active industry.
- **Workflow state** in Lakebase (`app/server/lakebase.py`): close tasks, approvals,
  adjustments and scenarios, in one Postgres database per industry. The app creates
  its own tables on first use.
- **Genie** for the Ask Genie window.

## How it runs

Databricks Apps runs it with `uvicorn app:app` (`app/app.yaml`), as the app's own
service principal. The bundle (`resources/app.app.yml`) adds everything
workspace-specific: the SQL warehouse, the Lakebase project and databases, and the
Genie space and dashboard ids. `app/wheels/` holds the Python dependencies, so the
app installs without reaching PyPI.

## Where it lives

- `app/server/routes/`: one module per area (close, tasks, statements, scenario,
  genie, ai_roi and others).
- `app/frontend/src/pages/`: one component per page.
- Setup step: `app` deploys and starts it.

More: [Development](../../development.md), and the rules for changing the app in
[AGENTS.md](https://github.com/databricks-industry-solutions/office_of_cfo/blob/main/AGENTS.md).
