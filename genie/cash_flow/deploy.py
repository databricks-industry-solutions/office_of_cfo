"""Create or update the per-industry Cash Flow Forecasting Genie spaces.

Separate from the builder so generating artifacts never provisions workspace
resources. Records each space id in the assets file and its
``GENIE_CASH_SPACE_ID_<INDUSTRY>`` env block (scripts/setup.py passes the ids to the app).

    python genie/cash_flow/build.py all && python genie/cash_flow/deploy.py all

Environment:
  DATABRICKS_CONFIG_PROFILE (or DATABRICKS_PROFILE): CLI profile, unless --profile
  DATABRICKS_WAREHOUSE_ID: SQL warehouse (else the assets file's warehouse_id)
  CFO_CASH_ASSETS_FILE: where the space ids are recorded (scripts/setup.py sets it)
  CFO_GENERATED_DIR: the built artifacts (the folder build.py writes)
  CFO_APP_SP_IDS: app service principals granted CAN RUN (comma-separated; besides the
                  assets file's app_service_principals)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from databricks.sdk import WorkspaceClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "data_generation"))
from _common import WAREHOUSE_ID, app_sp_ids, assets_file, require_warehouse, workspace_client  # noqa: E402
from industry_profiles import INDUSTRIES  # noqa: E402  (the one industry list)

ASSETS = assets_file("CFO_CASH_ASSETS_FILE", "cash_genie_assets.json")
GENERATED = Path(os.environ["CFO_GENERATED_DIR"]) / "cash" if os.environ.get("CFO_GENERATED_DIR") \
    else Path(__file__).resolve().parent / "generated"
LABELS = {"consumer": "Consumer Goods", "software": "Software & SaaS", "fsi": "Financial Services",
          "energy": "Energy & Utilities", "capmarkets": "Capital Markets"}


def _refresh_env(config: dict) -> None:
    config["app_env"] = {f"GENIE_CASH_SPACE_ID_{ind.upper()}": rec["genie_space_id"]
                         for ind, rec in sorted(config["industries"].items()) if rec.get("genie_space_id")}


def deploy(industry: str, client: WorkspaceClient, warehouse_id: str, principals: list[str],
           config: dict) -> None:
    artifact = GENERATED / f"{industry}.serialized_space.json"
    if not artifact.exists():
        raise SystemExit(f"Build first: python genie/cash_flow/build.py {industry}")
    serialized = artifact.read_text()
    record = config["industries"].setdefault(industry, {})
    space_id = record.get("genie_space_id")
    if space_id:
        current = client.api_client.do("GET", f"/api/2.0/genie/spaces/{space_id}",
                                       query={"include_serialized_space": "true"})
        client.api_client.do("PATCH", f"/api/2.0/genie/spaces/{space_id}",
                             body={"serialized_space": serialized, "etag": current["etag"]})
    else:
        response = client.api_client.do("POST", "/api/2.0/genie/spaces", body={
            "title": f"Cash Flow Forecasting — {LABELS[industry]}",
            "description": ("13-week treasury cash and the monthly cash outlook to year-end: where cash lands, "
                            "what drives it, how accurate it is and how much stress it can take."),
            "warehouse_id": warehouse_id,
            "serialized_space": serialized,
        })
        space_id = response.get("space_id") or response.get("id")
        if not space_id:
            raise RuntimeError(f"Genie create response omitted space id: {response}")
    # The apps call Genie as the signed-in user, falling back to their own SP.
    if principals:
        client.api_client.do("PATCH", f"/api/2.0/permissions/genie/{space_id}", body={
            "access_control_list": [{"service_principal_name": sp, "permission_level": "CAN_RUN"}
                                    for sp in principals]})
    host = (client.config.host or "").rstrip("/")
    record["genie_space_id"] = space_id
    record["genie_url"] = f"{host}/genie/rooms/{space_id}"
    print(f"{industry}: {record['genie_url']}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("industry", nargs="*", choices=(*INDUSTRIES, "all"),
                        help="industries to process (default: all)")
    parser.add_argument("--profile", help="CLI profile (default: DATABRICKS_CONFIG_PROFILE)")
    args = parser.parse_args()
    config = json.loads(ASSETS.read_text()) if ASSETS.exists() else {"industries": {}}
    config.setdefault("industries", {})
    warehouse_id = WAREHOUSE_ID or config.get("warehouse_id") or require_warehouse()
    principals = list(dict.fromkeys([*config.get("app_service_principals", []), *app_sp_ids()]))
    client = WorkspaceClient(profile=args.profile) if args.profile else workspace_client()
    for industry in (INDUSTRIES if not args.industry or "all" in args.industry else args.industry):
        deploy(industry, client, warehouse_id, principals, config)
    _refresh_env(config)
    ASSETS.parent.mkdir(parents=True, exist_ok=True)
    ASSETS.write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
