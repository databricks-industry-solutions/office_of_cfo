"""setup.py gives the installer every role and keeps JSON bundle variables out of --var."""
from __future__ import annotations

import importlib.util
import json
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("setup_script", ROOT / "scripts" / "setup.py")
setup_script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(setup_script)


def _setup(user_vars=(), user_name="installer@example.com"):
    s = setup_script.Setup(types.SimpleNamespace(profile=None, target="test", var=list(user_vars)))
    me = types.SimpleNamespace(user_name=user_name)
    s._w = types.SimpleNamespace(current_user=types.SimpleNamespace(me=lambda: me))
    return s


def test_installer_holds_every_role_by_default():
    users = json.loads(_setup().json_vars()["role_users"])
    assert users == {role: ["installer@example.com"] for role in setup_script.ROLES}


def test_role_users_given_with_var_wins_and_is_not_looked_up():
    given = json.dumps({"cfo": ["a@x.com", "b@x.com"]})
    s = _setup([f"role_users={given}"])
    s._w = None  # a lookup would fail
    assert s.json_vars() == {"role_users": given}


def test_installer_lookup_failure_is_not_fatal():
    s = _setup()
    s._w = types.SimpleNamespace(current_user=types.SimpleNamespace(me=lambda: 1 / 0))
    assert s.json_vars() == {}


def test_json_vars_reach_the_cli_through_the_environment(monkeypatch):
    groups = json.dumps({"cfo": ["g1", "g2"]})
    s = _setup([f"role_groups={groups}", "catalog=main"])
    seen = {}

    def run(argv, **kw):
        seen["argv"], seen["env"] = argv, kw["env"]
        return types.SimpleNamespace(returncode=0, stdout="")

    monkeypatch.setattr(setup_script.subprocess, "run", run)
    s.bundle("validate")
    assert not any(a.startswith(("role_groups=", "role_users=")) for a in seen["argv"])
    assert "catalog=main" in seen["argv"]
    assert seen["env"]["BUNDLE_VAR_role_groups"] == groups
    assert json.loads(seen["env"]["BUNDLE_VAR_role_users"])["cfo"] == ["installer@example.com"]


def test_app_env_wires_the_sign_in_variables():
    env = (ROOT / "resources" / "app.app.yml").read_text()
    bundle = (ROOT / "databricks.yml").read_text()
    for name, var in (("CFO_AUTH_MODE", "auth_mode"), ("CFO_DATA_IDENTITY", "data_identity"),
                      ("CFO_ROLE_GROUPS", "role_groups"), ("CFO_ROLE_USERS", "role_users")):
        assert f"name: {name}" in env and "${var." + var + "}" in env
        assert f"\n  {var}:" in bundle
    # Starting the app rejects an empty env value, and the default role is empty.
    assert "name: CFO_DEFAULT_ROLE" not in env
