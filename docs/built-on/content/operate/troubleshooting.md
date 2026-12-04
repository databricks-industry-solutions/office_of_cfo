---
title: Troubleshooting
description: Common install and runtime problems and how to fix them.
sidebar_position: 2
---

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
