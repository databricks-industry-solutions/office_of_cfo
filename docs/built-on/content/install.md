---
title: Install in your workspace
description: What you need, the one-command quick start, the guided Genie Code install, what setup creates, configuration, removal and troubleshooting.
sidebar_position: 2
---

## What you need

| | |
|---|---|
| **Workspace** | AWS or Azure, with Unity Catalog, serverless compute (SQL warehouses, Lakeflow pipelines, Databricks Apps), Lakebase Autoscaling, and AI Functions (`ai_query`, `ai_parse_document`). |
| **Permissions** | A workspace admin has everything needed. Otherwise you need permission to create serverless SQL warehouses, Lakebase projects, Databricks Apps, pipelines, jobs, Genie spaces and AI/BI dashboards. You also need either `CREATE CATALOG` on the metastore, or `USE CATALOG` and `CREATE SCHEMA` on an existing catalog. Setup grants the app's service principal access to the schemas it creates, which works because you own them. |
| **On your machine** | [Databricks CLI](https://docs.databricks.com/aws/en/dev-tools/cli/install) v1.20 or later, [uv](https://docs.astral.sh/uv/getting-started/installation/) and git. You only need Node.js to work on the frontend. |
| **Optional** | [Genie Code CLI](https://docs.databricks.com/aws/en/genie-code/genie-code-cli), for the guided install below. |

## Quick start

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

## Install step by step with Genie Code

[Genie Code CLI](https://docs.databricks.com/aws/en/genie-code/genie-code-cli) reads
this repo's `AGENTS.md` and its install skill
(`.agents/skills/install-office-of-cfo/`), which tell it how to install the app and
what to ask you. Install Genie Code and start it from the repo root. When it asks
which profile to use for itself, pick one.

```bash
curl -fsSL https://github.com/databricks/genie-code-cli/releases/latest/download/install.sh | bash
cd office-of-cfo && genie
```

Then ask:

> Install the Office of the CFO app into my workspace.

Genie Code asks which Databricks CLI profile to install with, your company name,
which industries and catalog to use, and whether you want a different app name. It
checks the workspace, then runs setup in four stages and reports after each one.
It asks before every command that touches your workspace; approve each one. If
you'd rather run the commands yourself, these are the ones it runs:

1. **Check the workspace** (read-only): who you are, whether you're an admin,
   which catalogs you can use, and whether Lakebase Autoscaling and Apps respond.

   ```bash
   databricks current-user me --profile my-workspace
   databricks catalogs list --profile my-workspace
   databricks postgres list-projects --profile my-workspace
   databricks apps list --profile my-workspace
   ```

2. **Create the catalog and deploy the infrastructure**: the catalog (if it
   doesn't exist yet), the SQL warehouse, the Lakebase project with one database
   per industry, the close pipeline, the usage job and the app, which is still
   empty at this point.

   ```bash
   uv run scripts/setup.py --profile my-workspace --company "<your company>" --to deploy
   ```

3. **Load and seed the data**: loads the baseline company, runs the pipeline and
   copies the result into each industry. This is the longest stage, about 7
   minutes per industry.

   ```bash
   uv run scripts/setup.py --profile my-workspace --from data --to industries
   ```

4. **Set up access, Genie and dashboards**: grants the app's service principal
   access to the solution's schemas, then creates a curated self-service Genie
   space, plus an AI ROI Genie space and dashboard for each industry.

   ```bash
   uv run scripts/setup.py --profile my-workspace --from grants --to dashboards
   ```

5. **Start the app** and print its URL.

   ```bash
   uv run scripts/setup.py --profile my-workspace --only app
   ```

Open the URL, switch industries in **Settings**, and try the Genie window on the
Close Dashboard. **FP&A → Competitors benchmarking** lists the peers the model
suggests for your company. Setup saves the company and industries on the first
run, so the later commands don't repeat them. You can also ask Genie Code to
change the company, add an industry or run the app locally; it uses the same
skill.

## What gets created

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

## Configuration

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

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Could not create catalog …` | You don't have `CREATE CATALOG`. Run setup again with `--var catalog=<existing catalog>`, or ask an admin to create the catalog. |
| A step fails partway | Fix the cause and run setup again with `--from <step>`. Steps are idempotent. |
| Close Support or document extraction fails in `baseline` | `ai_parse_document` isn't available in your region or workspace. |
| Tasks, Approvals or Scenarios are empty | Check `databricks apps logs office-of-cfo` for `password authentication failed` or `lakebase circuit open`, then run setup with `--only deploy`, then with `--only app`. |
| Competitor benchmarking finds nothing | SEC EDGAR needs a contact email in the request header. The bundle sets it to the deploying user (`CFO_CONTACT_EMAIL`); check that it's in the app's environment. |
| No peer suggestions on Competitors benchmarking | The model suggests peers through `ai_query` on the `databricks-claude-sonnet-4-5` serving endpoint, which must be available in your workspace. The app drops peers that have no public structured filing, so a company whose competitors are private or don't file shows none. Search for them by name instead. |
| `No company name given` in a non-interactive run | Pass `--company "<company name>"`. |
| AI ROI shows no live AI Gateway usage | Expected until you unpause the usage job and grant it `SELECT` on `system.ai_gateway`. |
