"""Dev only: serve the AI ROI v2 API from a local DuckDB copy of the module's data.

No warehouse, no workspace: each industry's tables are built in memory with layer 1's own
code (``app/server/tests/ai_roi_local.py``), on first use (~10 s per industry).

    uv run --no-project --with fastapi --with uvicorn --with databricks-sdk \
        --with "psycopg[binary,pool]" --with pyyaml --with pandas --with pyarrow --with numpy \
        --with duckdb --with sqlglot python -I scripts/ai_roi_local_api.py [--port 8765]

Then open http://localhost:8765/docs. As in the app, the industry and the demo date travel in
the ``X-Industry`` / ``X-Demo-Today`` headers; for browsing, ``?industry=`` and ``?today=`` work
too (this server only). The finance sign-off trail (Lakebase in the app) is kept in memory, and
decisions go to the in-memory warehouse: nothing leaves this process.
"""
from __future__ import annotations

import argparse
import pathlib
import sys

APP = pathlib.Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))

from datetime import datetime, timezone  # noqa: E402

import uvicorn  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402

from server.ai_roi import claims, reads  # noqa: E402
from server.config import current_industry, set_current_industry  # noqa: E402
from server.demo_calendar import set_browser_today  # noqa: E402
from server.routes import ai_roi  # noqa: E402
from server.tests.ai_roi_local import warehouse  # noqa: E402

app = FastAPI(title="AI ROI v2 API (local DuckDB)",
              description="Layer 2 endpoints on a local copy of the module's data. Pass `industry` "
                          "(consumer, software, fsi, energy, capmarkets) and optionally `today` (YYYY-MM-DD).")


@app.middleware("http")
async def _context(request: Request, call_next):
    set_current_industry(request.headers.get("X-Industry") or request.query_params.get("industry") or "software")
    set_browser_today(request.headers.get("X-Demo-Today") or request.query_params.get("today"))
    return await call_next(request)


def _local_query(sql: str, use_cache: bool = True) -> list[dict]:
    return warehouse(current_industry()).query(sql)


_trail: dict[str, list[dict]] = {}          # industry -> sign-off events (Lakebase in the app)


def _load_activity() -> list[dict]:
    return list(_trail.get(current_industry(), []))


def _append_activity(row: dict) -> None:
    _trail.setdefault(current_industry(), []).append({**row, "created_at": datetime.now(timezone.utc),
                                                      "benefit_amount": row.get("benefit_amount"),
                                                      "evidence_level": row.get("evidence_level")})


reads.query = _local_query
claims.load_activity, claims.append_activity = _load_activity, _append_activity
app.include_router(ai_roi.router, prefix="/api")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    uvicorn.run(app, host="127.0.0.1", port=ap.parse_args().port)
