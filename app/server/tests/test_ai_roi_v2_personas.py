"""AI ROI v2 is a CFO module; the Controller and the CFO sign off benefit claims; the Accountant sees none of it."""
from __future__ import annotations

import pathlib
import sys

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server.ai_roi.claims import may_sign_off  # noqa: E402
from server.personas import PERSONAS, can  # noqa: E402

V2 = ["ai-roi-overview", "ai-roi-spend", "ai-roi-benefits", "ai-roi-claims"]


def _pages(pid: str) -> list[str]:
    return next(p for p in PERSONAS if p["id"] == pid)["pages"]


def test_cfo_lists_the_tabs_and_signs_off_claims():
    assert [p for p in _pages("cfo") if p.startswith("ai-roi")] == V2
    assert may_sign_off("cfo") and not can("cfo", "can_approve")      # by its sign-off authority


def test_the_controller_signs_off_claims_and_the_accountant_sees_none():
    assert [p for p in _pages("controller") if p.startswith("ai-roi")] == ["ai-roi-claims"]
    assert may_sign_off("controller")
    assert not [p for p in _pages("accountant") if p.startswith("ai-roi")] and not may_sign_off("accountant")
    assert not may_sign_off(None)
