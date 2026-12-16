"""setup.py --teardown reaches the bundle destroy even when the deploy never finished.

The release check's clean install always tears down; after a deploy that failed
before the SQL warehouse existed, there are no schemas to drop but there may be a
Lakebase project or app to destroy.
"""
from __future__ import annotations

import importlib.util
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("setup_script", ROOT / "scripts" / "setup.py")
setup_script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(setup_script)


def _setup(tmp_path, warehouse_id):
    s = setup_script.Setup(types.SimpleNamespace(profile=None, target="test", var=[]))
    s.assets_file = tmp_path / "ai_roi_assets.json"
    s.cash_assets_file = tmp_path / "cash_genie_assets.json"
    s.overrides_file = tmp_path / "variable-overrides.json"
    s._summary = {"variables": {"catalog": {"value": "cat"}, "app_name": {"value": "app"}},
                  "resources": {"sql_warehouses": {setup_script.WAREHOUSE_KEY: {"id": warehouse_id}}}}
    s._w = types.SimpleNamespace()
    calls: list[tuple] = []
    s.sql = lambda statement, *a, **k: calls.append(("sql", statement))
    s.bundle = lambda *cmd, **k: calls.append(("bundle", cmd))
    return s, calls


def test_teardown_without_a_warehouse_still_destroys(tmp_path):
    s, calls = _setup(tmp_path, None)
    s.teardown(assume_yes=True)
    assert calls == [("bundle", ("destroy", "--auto-approve"))]


def test_teardown_drops_every_schema_then_destroys(tmp_path):
    s, calls = _setup(tmp_path, "wh")
    s.teardown(assume_yes=True)
    dropped = [stmt for kind, stmt in calls if kind == "sql"]
    assert "DROP SCHEMA IF EXISTS cat.app_ops CASCADE" in dropped
    assert all(f"cat.{ind}_serving" in " ".join(dropped) for ind in setup_script.INDUSTRIES)
    assert calls[-1] == ("bundle", ("destroy", "--auto-approve"))
