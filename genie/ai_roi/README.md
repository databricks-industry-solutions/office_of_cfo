# AI ROI Genie spaces

One space per industry on v2's `mv_ai_roi` (the CFO lens), plus the module's
registers (`ai_roi_project`, `ai_roi_benefits`, `ai_roi_proposed_journals`,
`ai_roi_token_ledger`, `ai_roi_settings`). Build the deterministic payloads,
example SQL and benchmarks:

```bash
uv run --with pyyaml python genie/ai_roi/build.py all
```

Deploy on release day, after `data_generation/ai_roi/cutover.py --release`:

```bash
uv run --with databricks-sdk --with pyyaml python genie/ai_roi/deploy.py all --profile <profile>
```

The deploy refuses an industry where cutover has not run, PATCHes the existing
space in place, and records the space ID, URL and the `AI_ROI_GENIE_URL_<INDUSTRY>`
entries in `app_env` in the assets file (`CFO_ASSETS_FILE`; `scripts/setup.py` keeps it in
the bundle target's state). Builders never call
workspace APIs.
