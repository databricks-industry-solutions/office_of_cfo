"""Branding (the Brandfetch company picker) is on only when BRANDFETCH_CLIENT_ID is set.

Without the key the app reports branding off, the logo search returns nothing, and
benchmarking ignores a company sent by the browser: it uses the one named at install.
"""
from __future__ import annotations

import server.routes.branding as branding
import server.routes.competitor_search as cs
from server.routes.deployment import deployment


def test_branding_is_off_without_the_key(monkeypatch):
    monkeypatch.delenv("BRANDFETCH_CLIENT_ID", raising=False)
    assert deployment()["branding"] is False
    assert branding.search("Acme") == []


def test_branding_is_on_with_the_key(monkeypatch):
    monkeypatch.setenv("BRANDFETCH_CLIENT_ID", "test-key")
    assert deployment()["branding"] is True


def test_peers_follow_the_picked_company_only_with_branding(monkeypatch):
    asked: list[str] = []
    monkeypatch.setattr(cs, "_suggest_peers", lambda company: asked.append(company) or {})
    monkeypatch.setattr(cs, "COMPANY_NAME", "Installed Co")

    monkeypatch.delenv("BRANDFETCH_CLIENT_ID", raising=False)
    cs.peer_suggestions("Picked Co")
    monkeypatch.setenv("BRANDFETCH_CLIENT_ID", "test-key")
    cs.peer_suggestions("Picked Co")
    cs.peer_suggestions("")

    assert asked == ["Installed Co", "Picked Co", "Installed Co"]
