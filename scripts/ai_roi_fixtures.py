"""Dev only: write the AI ROI payloads the frontend tests run on, from a local DuckDB copy of the module's data.

The payloads the component tests import (``FIXTURES``: consolidated, year to date, as of a fixed demo date), the
definitions they run with (software's), and ``docs/ai_roi/calculations.md``, the calculation reference at the
default parameters in software's words. Re-run after a payload or an explanation changes and commit the result
(tests check the definitions and the reference are current). A test that needs another payload adds it here.

    uv run --no-project --with fastapi --with httpx --with databricks-sdk --with "psycopg[binary,pool]" \
        --with pyyaml --with pandas --with pyarrow --with numpy --with duckdb --with sqlglot \
        python -I scripts/ai_roi_fixtures.py
"""
from __future__ import annotations

import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "app"))

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server.ai_roi import claims, reads  # noqa: E402
from server.ai_roi_engine import explain  # noqa: E402
from server.ai_roi_engine.params import Params  # noqa: E402
from server.config import current_industry, set_current_industry  # noqa: E402
from server.demo_calendar import set_browser_today  # noqa: E402
from server.routes import ai_roi  # noqa: E402
from server.tests.ai_roi_local import warehouse  # noqa: E402

OUT = REPO / "app/frontend/src/test/fixtures/aiRoi"
DOC = REPO / "docs/ai_roi/calculations.md"
# software's copy, as the Overlay sets it (the reference in the repo reads as the app does for software)
SOFTWARE_COPY = json.loads((REPO / "app/server/tests/fixtures/ai_roi_ts_definitions.json").read_text())["copy"]["software"]
TODAY = "2026-09-15"
YTD = {"window": "ytd", "compare": "prior"}
# (industry, payload) the component tests import; each is written as {industry}.ytd.{payload}.json
FIXTURES = (("software", "benefits"), ("capmarkets", "summary"), ("capmarkets", "portfolio"),
            ("capmarkets", "ai-spend"))

app = FastAPI()


@app.middleware("http")
async def _context(request: Request, call_next):
    set_current_industry(request.headers.get("X-Industry"))
    set_browser_today(request.headers.get("X-Demo-Today"))
    return await call_next(request)

reads.query = lambda sql, use_cache=True: warehouse(current_industry()).query(sql)
claims.load_activity, claims.append_activity = (lambda: []), (lambda r: None)
app.include_router(ai_roi.router, prefix="/api")
client = TestClient(app)


def get(industry: str, path: str, params: dict) -> dict:
    r = client.get(f"/api/ai-roi/{path}", params=params, headers={"X-Industry": industry, "X-Demo-Today": TODAY})
    r.raise_for_status()
    return r.json()


def write(name: str, body: dict) -> None:
    (OUT / f"{name}.json").write_text(json.dumps(body, sort_keys=True, indent=1) + "\n")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for stale in OUT.glob("*.json"):                      # only what the tests use: a dropped fixture goes
        stale.unlink()
    write("software.definitions", get("software", "definitions", {}))
    for industry, path in FIXTURES:
        write(f"{industry}.ytd.{path}", get(industry, path, YTD))
    DOC.parent.mkdir(parents=True, exist_ok=True)
    DOC.write_text(explain.fill_copy(explain.reference_markdown(explain.reference_sections(Params())), SOFTWARE_COPY))
    print(f"{len(list(OUT.glob('*.json')))} fixtures in {OUT.relative_to(REPO)}; {DOC.relative_to(REPO)}")
