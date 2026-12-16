# AI ROI AI/BI dashboards

One dashboard per industry on v2's `mv_ai_roi` (the CFO lens). Build the
deterministic payloads without provisioning:

```bash
uv run --with pyyaml python aibi/ai_roi/build.py all
```

Deploy on release day, after `data_generation/ai_roi/cutover.py --release`:

```bash
uv run --with databricks-sdk --with pyyaml python aibi/ai_roi/deploy.py all --profile <profile>
```

The deploy refuses an industry where cutover has not run, PATCHes and republishes
the existing dashboard, and records its id in the assets file (`CFO_ASSETS_FILE`;
`scripts/setup.py` keeps it in the bundle target's state). The
per-industry URLs are emitted as `AI_ROI_DASHBOARD_URL_<INDUSTRY>` entries in
`app_env`, which the app resolves from the active industry.
