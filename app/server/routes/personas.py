"""Persona hierarchy + org tree for the demo 'view as' control (Item 5)."""
from fastapi import APIRouter

from ..auth import current_identity
from ..personas import org_tree, personas

router = APIRouter()


@router.get("/personas")
def list_personas():
    # In sso mode, only the roles the signed-in user holds (from their groups).
    ident = current_identity()
    roster = personas()
    if ident is not None and ident.mode == "sso":
        roster = [p for p in roster if p["id"] in ident.roles]
    return {"personas": roster}


@router.get("/org-tree")
def get_org_tree():
    return org_tree()
