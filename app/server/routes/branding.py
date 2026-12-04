"""Customer-logo branding — Brandfetch Brand Search proxy.

Only on when BRANDFETCH_CLIENT_ID is set (/api/deployment reports it as ``branding``,
and the top bar shows the picker only then). The demo user types a company name in
the top-left brand popover; we resolve it to a logo via Brandfetch's Brand Search API
(name -> {name, domain, icon}). Proxying through the backend keeps the Brandfetch
client ID in app config and sidesteps browser CORS/CSP. Stdlib-only (urllib), matching company_lookup.py —
the app is offline-vendored for wheels, but external HTTP at runtime is fine.

Brandfetch note: the icon URLs it returns are meant to be hotlinked and expire after
~24h, so the frontend persists only the customer name/domain and re-resolves the icon
on load. If BRANDFETCH_CLIENT_ID is unset or the call fails, we return [] so the UI
degrades gracefully to the default "Office of the CFO" brand.
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request

from fastapi import APIRouter

router = APIRouter()

# Same outbound User-Agent as company_lookup.py (CFO_CONTACT_EMAIL is set by the bundle).
_CONTACT = os.environ.get("CFO_CONTACT_EMAIL", "").strip()
_UA = f"office-of-cfo-demo/1.0 (contact: {_CONTACT})" if _CONTACT else "office-of-cfo-demo/1.0"
_SEARCH = "https://api.brandfetch.io/v2/search/{name}?c={cid}"


def _logo_from_icon(icon: str) -> str:
    """Derive the wide *wordmark* logo URL from the square icon URL the search API
    returns. Brandfetch serves both variants off the same signed CDN URL — swap the
    `icon.webp` asset for `logo.webp` and widen the requested box so the horizontal
    wordmark isn't cropped to a square. The wordmark is far more legible in the
    top-left brand slot than the tiny square symbol. Falls back to the icon if the
    URL shape is unexpected (the frontend also falls back to the icon on <img>
    error)."""
    if not icon:
        return ""
    u = re.sub(r"/w/\d+/h/\d+/", "/w/800/h/200/", icon)
    u = re.sub(r"/icon\.webp", "/logo.webp", u)
    return u if u != icon else icon


@router.get("/branding/search")
def search(name: str = ""):
    q = (name or "").strip()
    cid = os.environ.get("BRANDFETCH_CLIENT_ID", "").strip()
    if len(q) < 2 or not cid:
        return []
    url = _SEARCH.format(name=urllib.parse.quote(q), cid=urllib.parse.quote(cid))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=8.0) as resp:  # noqa: S310 (trusted host)
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 — search is best-effort; any failure -> no candidates
        return []
    out: list[dict] = []
    for r in data if isinstance(data, list) else []:
        icon = r.get("icon")
        nm = r.get("name") or r.get("domain")
        if not icon or not nm:
            continue
        out.append({"name": nm, "domain": r.get("domain") or "",
                    "icon": icon, "logo": _logo_from_icon(icon)})
    return out
