"""Create or update per-industry AI/BI dashboards.

This script is intentionally not called by the builder. Run it explicitly only
when provisioning is desired.

    python3 aibi/ai_roi/deploy.py [--profile PROFILE] [all|industry ...]

Environment:
  DATABRICKS_CONFIG_PROFILE (or DATABRICKS_PROFILE): CLI profile, unless --profile
  DATABRICKS_WAREHOUSE_ID: SQL warehouse (else the assets file's warehouse_id)
  CFO_CATALOG: catalog holding the industry schemas (default: office_of_cfo)
  CFO_ASSETS_FILE: where created ids are recorded (scripts/setup.py sets it)
  CFO_GENERATED_DIR: the built artifacts (the folder build.py writes)
  CFO_APP_NAME: names a second install's dashboards apart from the first
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from databricks.sdk import WorkspaceClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "data_generation") not in sys.path:
    sys.path.insert(0, str(ROOT / "data_generation"))

from _common import WAREHOUSE_ID, assets_file, require_warehouse, workspace_client  # noqa: E402
from ai_roi.v1 import markers_sql, v2_released  # noqa: E402
from industry_profiles import INDUSTRIES, profile  # noqa: E402  (the one industry list)

CATALOG = os.environ.get("CFO_CATALOG", "office_of_cfo")
ASSETS = assets_file("CFO_ASSETS_FILE", "ai_roi_assets.json")
GENERATED = Path(os.environ["CFO_GENERATED_DIR"]) / "aibi" if os.environ.get("CFO_GENERATED_DIR") \
    else Path(__file__).resolve().parent / "generated"


def _host(client: WorkspaceClient) -> str:
    return (client.config.host or "").rstrip("/")


def _refresh_env(config: dict) -> None:
    env: dict[str, str] = {}
    for industry, asset in config["industries"].items():
        suffix = industry.upper()
        if asset.get("dashboard_url"):
            env[f"AI_ROI_DASHBOARD_URL_{suffix}"] = asset["dashboard_url"]
        if asset.get("genie_space_id"):
            env[f"AI_ROI_GENIE_SPACE_ID_{suffix}"] = asset["genie_space_id"]
        if asset.get("genie_url"):
            env[f"AI_ROI_GENIE_URL_{suffix}"] = asset["genie_url"]
    config["app_env"] = env


def _released(client: WorkspaceClient, warehouse_id: str, industry: str) -> bool:
    """v2's mv_ai_roi has replaced v1's in this industry (cutover has run)."""
    r = client.statement_execution.execute_statement(
        warehouse_id=warehouse_id, statement=markers_sql(f"{CATALOG}.{industry}_serving"), wait_timeout="30s")
    state = r.status.state.value if r.status and r.status.state else "UNKNOWN"
    if state != "SUCCEEDED":
        raise SystemExit(f"{industry}: could not read the release markers ({state})")
    rows = (r.result.data_array if r.result else None) or []
    return v2_released({row[0] for row in rows})


def _refuse_before_release(client: WorkspaceClient, warehouse_id: str, industries) -> None:
    """These assets read v2's mv_ai_roi: PATCHing them while v1 is live would break v1's prod app."""
    pending = [i for i in industries if not _released(client, warehouse_id, i)]
    if pending:
        raise SystemExit("Refusing to deploy: cutover has not run in " + ", ".join(pending)
                         + " (data_generation/ai_roi/cutover.py --release)")


def _display_name(industry: str) -> str:
    """Dashboard names must be unique in the folder they are created in, so a second
    install in the same workspace (another app name, via --target) gets its own."""
    name = f"AI ROI — {profile(industry)['label']}"
    app = os.environ.get("CFO_APP_NAME", "").strip()
    return f"{name} ({app})" if app and app != "office-of-cfo" else name


def deploy(industry: str, client: WorkspaceClient, warehouse_id: str, config: dict) -> None:
    dashboard = GENERATED / f"{industry}.dashboard.json"
    if not dashboard.exists():
        raise SystemExit(f"Build first: python3 aibi/ai_roi/build.py {industry}")
    serialized = dashboard.read_text()
    # setdefault: a newly added industry has no record in ai_roi_assets.json yet.
    record = config["industries"].setdefault(industry, {})
    dashboard_id = record.get("dashboard_id")
    body = {
        "display_name": _display_name(industry),
        "warehouse_id": warehouse_id,
        "serialized_dashboard": serialized,
    }
    if dashboard_id:
        response = client.api_client.do(
            "PATCH", f"/api/2.0/lakeview/dashboards/{dashboard_id}", body=body
        )
    else:
        response = client.api_client.do(
            "POST", "/api/2.0/lakeview/dashboards", body=body
        )
        dashboard_id = response["dashboard_id"]
    client.api_client.do(
        "POST",
        f"/api/2.0/lakeview/dashboards/{dashboard_id}/published",
        body={"warehouse_id": warehouse_id},
    )
    record["dashboard_id"] = dashboard_id
    record["dashboard_url"] = (
        f"{_host(client)}/sql/dashboardsv3/{dashboard_id}/published"
    )
    print(f"{industry}: {record['dashboard_url']}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("industry", nargs="*", choices=(*INDUSTRIES, "all"),
                        help="industries to process (default: all)")
    parser.add_argument("--profile", help="CLI profile (default: DATABRICKS_CONFIG_PROFILE)")
    args = parser.parse_args()
    config = json.loads(ASSETS.read_text()) if ASSETS.exists() else {"industries": {}}
    warehouse_id = WAREHOUSE_ID or config.get("warehouse_id") or require_warehouse()
    client = WorkspaceClient(profile=args.profile) if args.profile else workspace_client()
    selected = INDUSTRIES if not args.industry or "all" in args.industry else tuple(args.industry)
    _refuse_before_release(client, warehouse_id, selected)
    for industry in selected:
        deploy(industry, client, warehouse_id, config)
    _refresh_env(config)
    ASSETS.parent.mkdir(parents=True, exist_ok=True)
    ASSETS.write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
