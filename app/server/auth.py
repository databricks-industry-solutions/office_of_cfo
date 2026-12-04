"""Sign-in identity and roles (Databricks Apps SSO).

Databricks Apps puts every viewer through the workspace login (SSO through the
workspace identity provider, Entra or other) before a request reaches the app,
and forwards who they are in headers:

- ``X-Forwarded-Email`` / ``X-Forwarded-Preferred-Username``: the signed-in user
- ``X-Forwarded-User``: ``<user id>@<workspace id>``
- ``X-Forwarded-Access-Token``: their downscoped OAuth token (user authorization)

The role (CFO, Controller, Accountant) comes from configuration, never from the
browser:

1. workspace groups (synced from Entra by SCIM): ``CFO_ROLE_GROUPS``
2. then an email list: ``CFO_ROLE_USERS``
3. then ``CFO_DEFAULT_ROLE`` (empty: no access)

Both maps are JSON, role id to a list, for example
``{"cfo": ["ocfo-cfo"], "controller": ["ocfo-controller"]}``. A user who matches
several roles gets all of them and can switch between them in the app.

``CFO_AUTH_MODE``:

- ``sso`` (default in Databricks Apps): the role comes from the mapping above.
  The ``X-Persona`` header is only honoured for a role the user holds.
- ``demo`` (default locally): the original "enter as a role" picker, no
  enforcement. Use it for a demo where one presenter shows every role.
"""
from __future__ import annotations

import contextvars
import json
import os
import threading
import time
from dataclasses import dataclass, field

from .personas import PERSONAS

ROLE_ORDER = [p["id"] for p in PERSONAS]  # cfo, controller, accountant

# Paths reachable before a role is known (the sign-in page needs them).
PUBLIC_API_PATHS = {"/api/health", "/api/me"}


def auth_mode() -> str:
    raw = (os.environ.get("CFO_AUTH_MODE") or "").strip().lower()
    if raw in ("sso", "demo"):
        return raw
    return "sso" if os.environ.get("DATABRICKS_APP_NAME") else "demo"


def data_identity() -> str:
    """Who governed reads run as: ``user`` (on behalf of the viewer) or ``app``.

    ``user`` needs the app's user authorization scopes to include ``sql``, and the
    role groups need ``CAN USE`` on the warehouse plus SELECT in Unity Catalog
    (``scripts/grant_role_groups.py``). Defaults to ``user`` in sso mode.
    """
    raw = (os.environ.get("CFO_DATA_IDENTITY") or "").strip().lower()
    if raw in ("user", "app"):
        return raw
    return "user" if auth_mode() == "sso" else "app"


def _role_map(env: str) -> dict[str, list[str]]:
    raw = (os.environ.get(env) or "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"{env} must be JSON, role id to a list: {e}") from e
    if not isinstance(data, dict):
        raise ValueError(f"{env} must be a JSON object, role id to a list")
    out: dict[str, list[str]] = {}
    for role, values in data.items():
        rid = str(role).strip().lower()
        if rid not in ROLE_ORDER:
            raise ValueError(f"{env}: unknown role {role!r} (expected one of {ROLE_ORDER})")
        if isinstance(values, str):
            values = [values]
        out[rid] = [str(v).strip() for v in values if str(v).strip()]
    return out


def role_groups() -> dict[str, list[str]]:
    return _role_map("CFO_ROLE_GROUPS")


def role_users() -> dict[str, list[str]]:
    return {r: [e.lower() for e in emails] for r, emails in _role_map("CFO_ROLE_USERS").items()}


def default_role() -> str | None:
    raw = (os.environ.get("CFO_DEFAULT_ROLE") or "").strip().lower()
    if not raw:
        return None
    if raw not in ROLE_ORDER:
        raise ValueError(f"CFO_DEFAULT_ROLE: unknown role {raw!r} (expected one of {ROLE_ORDER})")
    return raw


def resolve_roles(email: str | None, groups: list[str]) -> tuple[list[str], str]:
    """Roles for a user, and where they came from (groups, users, default, none)."""
    member = {g.lower() for g in groups}
    by_group = [r for r in ROLE_ORDER
                if any(g.lower() in member for g in role_groups().get(r, []))]
    if by_group:
        return by_group, "groups"
    mail = (email or "").lower()
    by_user = [r for r in ROLE_ORDER if mail and mail in role_users().get(r, [])]
    if by_user:
        return by_user, "users"
    fallback = default_role()
    if fallback:
        return [fallback], "default"
    return [], "none"


@dataclass
class Identity:
    mode: str
    email: str | None = None
    name: str | None = None
    user_id: str | None = None
    groups: list[str] = field(default_factory=list)
    roles: list[str] = field(default_factory=list)
    source: str = "none"

    @property
    def signed_in(self) -> bool:
        return bool(self.email or self.user_id)

    def allows(self, role: str | None) -> bool:
        return self.mode == "demo" or (role or "").lower() in self.roles

    def persona(self, requested: str | None) -> str | None:
        """The role a request acts as: the requested one if held, else the first."""
        want = (requested or "").strip().lower()
        if self.mode == "demo":
            return want or None
        if want in self.roles:
            return want
        return self.roles[0] if self.roles else None


_identity_var: "contextvars.ContextVar[Identity | None]" = contextvars.ContextVar(
    "cfo_identity", default=None)


def current_identity() -> Identity | None:
    return _identity_var.get()


def set_identity(identity: Identity | None) -> None:
    _identity_var.set(identity)


# Groups per user, cached: SCIM ``Me`` costs a round trip and membership changes
# (an Entra sync) are rare. CFO_GROUPS_TTL=0 disables the cache.
_GROUPS_TTL = float(os.environ.get("CFO_GROUPS_TTL", "300"))
_groups_cache: dict[str, tuple[float, list[str], str | None]] = {}
_groups_lock = threading.Lock()


def _fetch_groups(token: str) -> tuple[list[str], str | None]:
    """The user's workspace groups and display name, read as the user (scope
    ``iam.current-user:read``, granted by default)."""
    from .config import user_client_for_token
    me = user_client_for_token(token).current_user.me()
    groups = [g.display for g in (me.groups or []) if g.display]
    return groups, me.display_name


def lookup_groups(cache_key: str, token: str | None) -> tuple[list[str], str | None]:
    if not token:
        return [], None
    now = time.monotonic()
    with _groups_lock:
        hit = _groups_cache.get(cache_key)
    if hit and _GROUPS_TTL > 0 and now - hit[0] < _GROUPS_TTL:
        return hit[1], hit[2]
    try:
        groups, name = _fetch_groups(token)
    except Exception as e:  # noqa: BLE001
        # Fall back to the email list and the default role rather than fail the request.
        print(f"[auth] could not read groups for {cache_key}: {e}")
        return [], None
    with _groups_lock:
        _groups_cache[cache_key] = (now, groups, name)
    return groups, name


def clear_groups_cache() -> None:
    with _groups_lock:
        _groups_cache.clear()


def identity_from_headers(headers) -> Identity:
    mode = auth_mode()
    email = (headers.get("X-Forwarded-Email") or "").strip() or None
    username = (headers.get("X-Forwarded-Preferred-Username") or "").strip() or None
    user_id = (headers.get("X-Forwarded-User") or "").strip() or None
    token = headers.get("X-Forwarded-Access-Token")
    ident = Identity(mode=mode, email=email or username, name=username or email, user_id=user_id)
    if mode == "demo":
        ident.roles = list(ROLE_ORDER)
        ident.source = "demo"
        return ident
    if not ident.signed_in:
        return ident
    groups, display = lookup_groups(user_id or ident.email or "", token)
    ident.groups = groups
    if display:
        ident.name = display
    ident.roles, ident.source = resolve_roles(ident.email, groups)
    return ident


def actor() -> str | None:
    """The signed-in user's email for audit records, when known."""
    ident = current_identity()
    return ident.email if ident and ident.email else None


def data_scope_key() -> str:
    """Partition for shared caches: reads run as the viewer in ``user`` mode, so
    one viewer's cached results must never be served to another."""
    if data_identity() != "user":
        return ""
    ident = current_identity()
    return (ident.user_id or ident.email or "") if ident else ""
