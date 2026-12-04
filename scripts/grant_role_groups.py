"""Give the Office of the CFO role groups what sign-in through SSO needs.

With CFO_AUTH_MODE=sso and CFO_DATA_IDENTITY=user, the app reads Unity Catalog
on behalf of the signed-in user, so the users need the grants, not only the app
service principal. Grants go to the role groups (synced from Entra), never to
individual users:

- the app: CAN USE (to open it)
- the SQL warehouse: CAN USE
- Unity Catalog: USE CATALOG, then USE SCHEMA and SELECT on each industry's
  close, serving and ops schemas (and app_ops when it exists)
- the Genie spaces in app.yaml: CAN RUN
- the app's user authorization scopes: sql, dashboards.genie (the iam.* read
  scopes are granted by default and cannot be requested)

The groups come from CFO_ROLE_GROUPS in app/app.yaml (or --groups), so a fork
with its own group names runs the same script. Groups must already exist in the
workspace (an Entra group synced to the account and assigned to the workspace).

    uv run --with databricks-sdk --with pyyaml python scripts/grant_role_groups.py \\
        --profile <profile> --app <app name> [--catalog office_of_cfo] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
INDUSTRIES = ["consumer", "software", "fsi", "energy", "capmarkets"]
LAYERS = ["close", "serving", "ops"]
SCOPES = ["sql", "dashboards.genie"]  # iam.current-user:read is a default, not requestable


def app_env() -> dict[str, str]:
    data = yaml.safe_load((ROOT / "app" / "app.yaml").read_text())
    return {e["name"]: str(e.get("value", "")) for e in data.get("env", [])}


def role_groups(env: dict[str, str], override: str | None) -> list[str]:
    raw = override or env.get("CFO_ROLE_GROUPS") or "{}"
    mapping = json.loads(raw)
    groups: list[str] = []
    for values in mapping.values():
        for g in [values] if isinstance(values, str) else values:
            if g and g not in groups:
                groups.append(g)
    return groups


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--app", required=True, help="Databricks App name")
    ap.add_argument("--catalog", help="default: MULTI_CATALOG in app.yaml")
    ap.add_argument("--warehouse-id", help="default: DATABRICKS_WAREHOUSE_ID in app.yaml")
    ap.add_argument("--industries", default=",".join(INDUSTRIES))
    ap.add_argument("--groups", help='JSON like CFO_ROLE_GROUPS, default: app.yaml')
    ap.add_argument("--genie-spaces", help="comma-separated Genie space ids, default: the GENIE_*SPACE_ID* values in app.yaml")
    ap.add_argument("--skip-scopes", action="store_true", help="leave the app's user API scopes alone")
    ap.add_argument("--dry-run", action="store_true", help="print what would be granted")
    args = ap.parse_args()

    env = app_env()
    catalog = args.catalog or env.get("MULTI_CATALOG") or "office_of_cfo"
    warehouse = args.warehouse_id or env.get("DATABRICKS_WAREHOUSE_ID")
    groups = role_groups(env, args.groups)
    industries = [i.strip() for i in args.industries.split(",") if i.strip()]
    if args.genie_spaces is not None:
        spaces = [s.strip() for s in args.genie_spaces.split(",") if s.strip()]
    else:
        spaces = sorted({v for k, v in env.items() if k.startswith("GENIE_") and "SPACE_ID" in k and v})
    if not groups:
        print("No groups in CFO_ROLE_GROUPS: nothing to grant.", file=sys.stderr)
        return 1

    from databricks.sdk import WorkspaceClient
    from databricks.sdk.service import iam

    w = WorkspaceClient(profile=args.profile)

    missing, local = [], []
    for g in groups:
        found = list(w.groups.list(filter=f'displayName eq "{g}"'))
        if not found:
            missing.append(g)
        elif (w.groups.get(found[0].id).meta or iam.ResourceMeta()).resource_type == "WorkspaceGroup":
            local.append(g)
    if missing:
        print(f"Not in this workspace (sync them from Entra and assign them first): {', '.join(missing)}",
              file=sys.stderr)
        groups = [g for g in groups if g not in missing]
        if not groups:
            return 1
    if local:
        # Unity Catalog only grants to account-level principals. Entra groups synced by
        # SCIM are account groups; a group created in the workspace UI or API is not.
        print(f"Workspace-local groups (roles and workspace permissions work, Unity Catalog grants "
              f"do not; use account groups, e.g. synced from Entra): {', '.join(local)}", file=sys.stderr)

    def run_sql(stmt: str) -> None:
        print(f"  {stmt}")
        if args.dry_run:
            return
        r = w.statement_execution.execute_statement(statement=stmt, warehouse_id=warehouse, wait_timeout="50s")
        if r.status and r.status.state and r.status.state.value != "SUCCEEDED":
            msg = r.status.error.message if r.status.error else r.status.state.value
            print(f"    failed: {msg}", file=sys.stderr)

    def grant_perm(kind: str, object_id: str, level: str) -> None:
        print(f"  {kind} {object_id}: {level} to {', '.join(groups)}")
        if args.dry_run:
            return
        acl = [iam.AccessControlRequest(group_name=g, permission_level=iam.PermissionLevel(level)) for g in groups]
        try:
            w.permissions.update(kind, object_id, access_control_list=acl)
        except Exception as e:  # noqa: BLE001
            print(f"    failed: {e}", file=sys.stderr)

    print(f"Groups: {', '.join(groups)}")
    print("Workspace objects")
    grant_perm("apps", args.app, "CAN_USE")
    if warehouse:
        grant_perm("warehouses", warehouse, "CAN_USE")
    for space in spaces:
        grant_perm("genie", space, "CAN_RUN")

    print(f"Unity Catalog ({catalog})")
    existing = {s.name for s in w.schemas.list(catalog_name=catalog)}
    schemas = [f"{i}_{layer}" for i in industries for layer in LAYERS] + ["app_ops"]
    for g in [g for g in groups if g not in local]:
        run_sql(f"GRANT USE CATALOG ON CATALOG `{catalog}` TO `{g}`")
        for schema in schemas:
            if schema in existing:
                run_sql(f"GRANT USE SCHEMA, SELECT ON SCHEMA `{catalog}`.`{schema}` TO `{g}`")

    if not args.skip_scopes:
        app = w.apps.get(args.app)
        current = set(app.user_api_scopes or [])
        wanted = sorted(current | set(SCOPES))
        print(f"App user authorization scopes: {', '.join(wanted)}")
        if not args.dry_run and set(wanted) != current:
            app.user_api_scopes = wanted
            w.apps.update(name=args.app, app=app)
            print("  updated: users must reload the app (and consent again if asked)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
