---
title: Install step by step with Genie Code
description: A guided install with Genie Code CLI, in four stages, and the commands it runs.
sidebar_position: 2
---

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
