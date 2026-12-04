"""Sign-in through Databricks Apps SSO: roles from groups, then emails, then a default."""
from __future__ import annotations

import json
import pathlib
import sys

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server import auth  # noqa: E402

GROUPS = {"cfo": ["ocfo-cfo"], "controller": ["ocfo-controller"], "accountant": ["ocfo-accountant"]}


@pytest.fixture(autouse=True)
def _sso(monkeypatch):
    monkeypatch.setenv("CFO_AUTH_MODE", "sso")
    monkeypatch.setenv("CFO_ROLE_GROUPS", json.dumps(GROUPS))
    monkeypatch.delenv("CFO_ROLE_USERS", raising=False)
    monkeypatch.delenv("CFO_DEFAULT_ROLE", raising=False)
    monkeypatch.delenv("CFO_DATA_IDENTITY", raising=False)
    auth.clear_groups_cache()
    yield
    auth.clear_groups_cache()
    auth.set_identity(None)


def _headers(email="ana@example.com", user_id="123@456", token="tok"):
    return {"X-Forwarded-Email": email, "X-Forwarded-User": user_id,
            "X-Forwarded-Access-Token": token}


def _with_groups(monkeypatch, groups, name="Ana Lopez"):
    calls = []

    def fake(token):
        calls.append(token)
        return groups, name
    monkeypatch.setattr(auth, "_fetch_groups", fake)
    return calls


def test_role_from_group(monkeypatch):
    _with_groups(monkeypatch, ["users", "OCFO-Controller"])
    ident = auth.identity_from_headers(_headers())
    assert ident.roles == ["controller"]
    assert ident.source == "groups"
    assert ident.name == "Ana Lopez"


def test_several_groups_give_several_roles_in_order(monkeypatch):
    _with_groups(monkeypatch, ["ocfo-accountant", "ocfo-cfo"])
    ident = auth.identity_from_headers(_headers())
    assert ident.roles == ["cfo", "accountant"]
    assert ident.persona(None) == "cfo"
    assert ident.persona("accountant") == "accountant"


def test_browser_cannot_pick_a_role_it_does_not_hold(monkeypatch):
    _with_groups(monkeypatch, ["ocfo-accountant"])
    ident = auth.identity_from_headers(_headers())
    assert ident.persona("cfo") == "accountant"


def test_email_list_then_default(monkeypatch):
    _with_groups(monkeypatch, ["users"])
    monkeypatch.setenv("CFO_ROLE_USERS", json.dumps({"cfo": ["Ana@Example.com"]}))
    assert auth.identity_from_headers(_headers()).roles == ["cfo"]
    assert auth.identity_from_headers(_headers()).source == "users"

    monkeypatch.setenv("CFO_DEFAULT_ROLE", "accountant")
    other = auth.identity_from_headers(_headers(email="bob@example.com", user_id="9@456"))
    assert (other.roles, other.source) == (["accountant"], "default")


def test_no_match_no_role(monkeypatch):
    _with_groups(monkeypatch, ["users"])
    ident = auth.identity_from_headers(_headers())
    assert ident.roles == [] and ident.source == "none"
    assert ident.persona("cfo") is None


def test_group_names_are_configuration(monkeypatch):
    """A fork maps the same roles onto its own group names, no code change."""
    monkeypatch.setenv("CFO_ROLE_GROUPS", json.dumps({"cfo": "finance-directors"}))
    _with_groups(monkeypatch, ["finance-directors"])
    assert auth.identity_from_headers(_headers()).roles == ["cfo"]


def test_bad_configuration_is_reported(monkeypatch):
    monkeypatch.setenv("CFO_ROLE_GROUPS", '{"ceo": ["x"]}')
    with pytest.raises(ValueError, match="unknown role"):
        auth.role_groups()
    monkeypatch.setenv("CFO_ROLE_GROUPS", "not json")
    with pytest.raises(ValueError, match="must be JSON"):
        auth.role_groups()


def test_groups_are_cached_per_user(monkeypatch):
    calls = _with_groups(monkeypatch, ["ocfo-cfo"])
    auth.identity_from_headers(_headers(token="t1"))
    auth.identity_from_headers(_headers(token="t2"))
    assert calls == ["t1"]


def test_group_lookup_failure_falls_back_to_email_list(monkeypatch):
    def boom(token):
        raise RuntimeError("scope missing")
    monkeypatch.setattr(auth, "_fetch_groups", boom)
    monkeypatch.setenv("CFO_ROLE_USERS", json.dumps({"controller": ["ana@example.com"]}))
    assert auth.identity_from_headers(_headers()).roles == ["controller"]


def test_demo_mode_keeps_the_role_picker(monkeypatch):
    monkeypatch.setenv("CFO_AUTH_MODE", "demo")
    ident = auth.identity_from_headers({})
    assert ident.roles == auth.ROLE_ORDER
    assert ident.persona("controller") == "controller"
    assert auth.data_identity() == "app"


def test_data_identity_defaults_to_user_in_sso(monkeypatch):
    assert auth.data_identity() == "user"
    monkeypatch.setenv("CFO_DATA_IDENTITY", "app")
    assert auth.data_identity() == "app"


def test_cache_partition_is_per_viewer_in_user_mode(monkeypatch):
    _with_groups(monkeypatch, ["ocfo-cfo"])
    auth.set_identity(auth.identity_from_headers(_headers()))
    assert auth.data_scope_key() == "123@456"
    monkeypatch.setenv("CFO_DATA_IDENTITY", "app")
    assert auth.data_scope_key() == ""


# ---- the middleware: the role a request acts as is the server's, not the browser's ----

def _client(monkeypatch, groups):
    from fastapi import FastAPI, Header, Request
    from fastapi.testclient import TestClient

    import app as app_module

    _with_groups(monkeypatch, groups)
    mini = FastAPI()

    @mini.middleware("http")
    async def mw(request: Request, call_next):
        denied = await app_module._resolve_identity(request)
        return denied if denied is not None else await call_next(request)

    @mini.get("/api/probe")
    def probe(x_persona: str | None = Header(default=None)):
        from server.config import current_user
        return {"persona": x_persona, "actor": current_user()}

    mini.include_router(app_module.me.router, prefix="/api")
    mini.include_router(app_module.personas.router, prefix="/api")
    return TestClient(mini)


def test_x_persona_is_rewritten_to_a_held_role(monkeypatch):
    c = _client(monkeypatch, ["ocfo-accountant"])
    r = c.get("/api/probe", headers={**_headers(), "X-Persona": "cfo"})
    assert r.json() == {"persona": "accountant", "actor": "ana@example.com"}
    assert [p["id"] for p in c.get("/api/personas", headers=_headers()).json()["personas"]] == ["accountant"]


def test_user_without_role_reaches_only_sign_in(monkeypatch):
    c = _client(monkeypatch, ["users"])
    assert c.get("/api/probe", headers=_headers()).status_code == 403
    me = c.get("/api/me", headers=_headers()).json()
    assert me["signed_in"] and me["roles"] == [] and me["role_groups"] == GROUPS


def test_not_signed_in_is_401(monkeypatch):
    c = _client(monkeypatch, [])
    assert c.get("/api/probe").status_code == 401


def test_bad_configuration_is_a_clear_500(monkeypatch):
    c = _client(monkeypatch, ["ocfo-cfo"])
    monkeypatch.setenv("CFO_ROLE_GROUPS", '{"ceo": ["x"]}')
    r = c.get("/api/probe", headers=_headers())
    assert r.status_code == 500 and "Role configuration" in r.json()["detail"]
