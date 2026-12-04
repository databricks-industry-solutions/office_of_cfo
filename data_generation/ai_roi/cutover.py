"""One-off release step: reseed v2, swap ``mv_ai_roi`` to v2, then drop the v1 tables.

Run once on release day, after ``internal/deploy-prod.sh``; deleted in a follow-up commit.

    uv run --with databricks-sdk --with pyyaml --with pandas --with pyarrow --with numpy \
        python data_generation/ai_roi/cutover.py --profile <profile> --release [industries...]

Order: v2 is built and validated while v1 is still live (a failure leaves v1 untouched);
``mv_ai_roi`` is replaced in one statement (no moment without it); only then are v1's
tables dropped, and the release marker that lets later reseeds rebuild ``mv_ai_roi`` written.
Last, the pre-release copy ``mv_ai_roi_v2`` (the seed's v2 metric view while v1 is live) is dropped.

Refuses unless ``--release`` is given, HEAD is ``origin/main`` and nothing under ``app/``,
``genie/`` or ``aibi/`` still reads a v1 table or names a v1 metric-view field.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

DATA_GENERATION = Path(__file__).resolve().parents[1]
REPO = DATA_GENERATION.parent
if str(DATA_GENERATION) not in sys.path:
    sys.path.insert(0, str(DATA_GENERATION))

from ai_roi.v1 import RELEASE_MARKER, STAGING_METRIC_VIEW, V1_METRIC_NAMES, V1_TABLES  # noqa: E402

READER_DIRS = ("app", "genie", "aibi")
METRIC_VIEW_READERS = ("genie", "aibi")             # the app reads the facts view, never mv_ai_roi
SKIP_PARTS = {"tests", "node_modules", "dist", "__pycache__"}


def drop_v1(serving: str, run) -> None:
    """Drop exactly v1's tables in ``serving`` (``mv_ai_roi`` is replaced by v2's, not dropped)."""
    for name in sorted(V1_TABLES):
        run(f"DROP TABLE IF EXISTS {serving}.{name}")


def cutover(industry: str, dst: dict[str, str], run, query, files_api, git_sha: str) -> None:
    from ai_roi import seed_ai_roi
    from ai_roi.portable.render import render_metric_view
    from ai_roi.settings import load_settings
    s, serving = load_settings(), dst["serving"]
    seed_ai_roi(industry, dst, run, query, files_api)        # v1 still live: skips mv_ai_roi
    run(render_metric_view(target=f"{serving}.mv_ai_roi", facts=f"{serving}.ai_roi_facts",
                           materiality_usd=s.params.materiality_usd, coverage_threshold=s.params.coverage_threshold))
    drop_v1(serving, run)
    run(f"CREATE OR REPLACE TABLE {serving}.{RELEASE_MARKER} AS "
        f"SELECT current_timestamp() AS released_at, '{git_sha}' AS git_sha")
    run(f"DROP VIEW IF EXISTS {serving}.{STAGING_METRIC_VIEW}")


def v1_readers(repo: Path = REPO) -> list[str]:
    """Files under ``READER_DIRS`` (tests and docs aside) that name a v1 table, and files under
    ``METRIC_VIEW_READERS`` that name a v1 metric-view field."""
    tables = re.compile(r"\b(" + "|".join(sorted(V1_TABLES)) + r")\b")
    fields = re.compile(r"`(" + "|".join(sorted(map(re.escape, V1_METRIC_NAMES))) + r")`")
    out = []
    for top in READER_DIRS:
        for f in sorted((repo / top).rglob("*")):
            rel = f.relative_to(repo)
            if (not f.is_file() or f.suffix not in (".py", ".json", ".sql", ".yaml", ".yml", ".ts", ".tsx")
                    or SKIP_PARTS & set(rel.parts) or any(p.startswith(".") for p in rel.parts)):
                continue
            text = f.read_text(errors="ignore")
            if tables.search(text) or (top in METRIC_VIEW_READERS and fields.search(text)):
                out.append(str(rel))
    return out


def release_blockers(release: bool, head: str, main: str, readers: list[str]) -> list[str]:
    problems = []
    if not release:
        problems.append("--release not given")
    if head != main:
        problems.append(f"HEAD {head[:12]} is not origin/main {main[:12]}")
    if readers:
        problems.append("still reading v1 tables: " + ", ".join(readers))
    return problems


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO, check=True, capture_output=True, text=True).stdout.strip()


def main() -> None:
    from databricks.sdk import WorkspaceClient
    from industry_profiles import INDUSTRIES
    import seed_industries as si

    ap = argparse.ArgumentParser()
    ap.add_argument("industries", nargs="*", choices=INDUSTRIES)
    ap.add_argument("--profile", required=True, help="the workspace that hosts office_of_cfo")
    ap.add_argument("--release", action="store_true", help="confirm this is the release-day cutover")
    args = ap.parse_args()
    if si.PROFILE != args.profile:
        sys.exit(f"--profile {args.profile} differs from the seed's profile {si.PROFILE}; "
                 f"set DATABRICKS_PROFILE={args.profile}")
    _git("fetch", "origin", "main", "--quiet")
    head, main_sha = _git("rev-parse", "HEAD"), _git("rev-parse", "origin/main")
    problems = release_blockers(args.release, head, main_sha, v1_readers())
    if problems:
        sys.exit("Refusing the AI ROI cutover:\n  " + "\n  ".join(problems))
    w = WorkspaceClient(profile=args.profile)
    for ind in args.industries or list(INDUSTRIES):
        print(f"\n=== {ind} AI ROI cutover ===")
        cutover(ind, si.schemas(ind), si.run, si.query, w.files, head)


if __name__ == "__main__":
    main()
