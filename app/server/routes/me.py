"""The signed-in user and their roles, for the sign-in page (server/auth.py)."""
from fastapi import APIRouter

from ..auth import auth_mode, current_identity, data_identity, role_groups

router = APIRouter()


@router.get("/me")
def me():
    ident = current_identity()
    groups = role_groups()
    return {
        "mode": auth_mode(),
        "data_identity": data_identity(),
        "signed_in": bool(ident and ident.signed_in),
        "email": ident.email if ident else None,
        "name": ident.name if ident else None,
        "roles": ident.roles if ident else [],
        "role_source": ident.source if ident else "none",
        # Which groups grant which role, so a user without one knows what to ask for.
        "role_groups": groups,
    }
