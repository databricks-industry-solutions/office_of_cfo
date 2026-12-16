"""seed_ai_roi against a fake warehouse: write targets, v1 isolation, reads, DDL, grants, cutover, wiring."""
from __future__ import annotations

import ast
import dataclasses
import re
import sys
from pathlib import Path

import pytest

DATA_GENERATION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA_GENERATION))

from ai_roi import seed as seed_mod  # noqa: E402
from ai_roi.cutover import RELEASE_MARKER, cutover, drop_v1, release_blockers, v1_readers  # noqa: E402
from ai_roi.demo.gl import gl_aggregates_from_parquet  # noqa: E402
from ai_roi.schemas import AI_ROI_TABLES, columns_for, ddl, signature  # noqa: E402
from ai_roi.settings import load_settings  # noqa: E402
from ai_roi.v1 import V1_MARKER, V1_OBJECTS, V1_TABLES  # noqa: E402

LEGACY_CATALOG = "blau"  # the team's old single-industry catalog, which writer.py refuses

IND = "software"
DST = {k: f"office_of_cfo.{IND}_{k}" for k in ("raw", "close", "serving", "ops")}
RAW, CLOSE, SERVING = DST["raw"], DST["close"], DST["serving"]
GL_ROWS = [list(r) for r in gl_aggregates_from_parquet().itertuples(index=False)]
WRITE = re.compile(r"^\s*(CREATE|INSERT|MERGE|UPDATE|DELETE|ALTER|GRANT|DROP)\b", re.I)


class FakeFiles:
    def __init__(self):
        self.uploads = []

    def upload(self, path, contents, overwrite=False):
        self.uploads.append(path)


class Warehouse:
    """Captures statements; answers the GL aggregate, the live-columns and the marker queries.

    ``visible``: the marker tables the seeding principal can see; ``on_contract``: whether the
    module's tables already exist with the contract's columns.
    """

    def __init__(self, visible: set[str], on_contract: bool = False):
        self.visible, self.on_contract, self.runs, self.queries = set(visible), on_contract, [], []

    def run(self, stmt: str):
        self.runs.append(stmt)
        m = re.match(rf"DROP TABLE IF EXISTS {SERVING}\.(\w+)", stmt)
        if m:
            self.visible.discard(m.group(1))
        if stmt.startswith(f"CREATE OR REPLACE TABLE {SERVING}.{RELEASE_MARKER} "):
            self.visible.add(RELEASE_MARKER)

    def query(self, stmt: str):
        self.queries.append(stmt)
        if "gl_journal_entries" in stmt:
            return GL_ROWS
        if "information_schema.columns" in stmt:
            if not self.on_contract:
                return []
            schema = re.search(r"table_schema = '(\w+)'", stmt).group(1)
            names = [t for t in list(AI_ROI_TABLES) + [f"sys_{k}" for k in
                                                     ("ai_gateway_usage", "billing_usage", "list_prices",
                                                      "external_model_spend")]
                     if (t.startswith("sys_") or t == "ai_roi_truth_ledger") == schema.endswith("_raw")]
            return [[t, c.name, c.type, "YES" if c.nullable else "NO", c.comment or None]
                    for t in names for c in columns_for(t)]
        if "information_schema.tables" in stmt and V1_MARKER in stmt and RELEASE_MARKER in stmt:
            return [[t] for t in sorted(self.visible & {V1_MARKER, RELEASE_MARKER})]
        raise AssertionError(f"unexpected query: {stmt[:120]}")


def _seed(visible: set[str], settings=None, on_contract: bool = False):
    wh, files = Warehouse(visible, on_contract), FakeFiles()
    seed_mod.seed_ai_roi(IND, DST, wh.run, wh.query, files, settings)
    return wh, files


@pytest.fixture(scope="module")
def v1_live():
    return _seed({V1_MARKER})


@pytest.fixture(scope="module")
def v1_gone():
    return _seed({RELEASE_MARKER})


def _target(stmt: str) -> str:
    s = " ".join(stmt.split())
    for pat in (r"^CREATE OR REPLACE (?:TABLE|VIEW) ([\w.]+)", r"^CREATE VOLUME IF NOT EXISTS ([\w.]+)",
                r"^INSERT (?:INTO|OVERWRITE) ([\w.]+)", r"^DROP (?:TABLE|VIEW) IF EXISTS ([\w.]+)",
                r"^GRANT .*? ON (?:CATALOG|SCHEMA|TABLE) ([\w.]+) TO"):
        m = re.match(pat, s)
        if m:
            return m.group(1)
    raise AssertionError(f"unclassified write: {s[:120]}")


def test_every_write_targets_the_module_only(v1_gone):
    wh, files = v1_gone
    writes = [s for s in wh.runs if WRITE.match(s)]
    assert writes and len(writes) == len(wh.runs)
    for stmt in writes:
        t = _target(stmt)
        if stmt.lstrip().startswith("GRANT"):
            assert t in ("office_of_cfo", SERVING, f"{SERVING}.ai_roi_benefit_decisions",
                         f"{SERVING}.ai_roi_submitted_benefits"), t
            continue
        schema, name = t.rsplit(".", 1)
        ok = (schema == RAW and name.startswith(("sys_", "ai_roi_"))) or \
             (schema == SERVING and (name.startswith("ai_roi_") or name == "mv_ai_roi"))
        assert ok, t
        assert name not in V1_OBJECTS - {"mv_ai_roi"}, t
    assert all(p.startswith(f"/Volumes/office_of_cfo/{IND}_raw/ai_roi_landing/") for p in files.uploads)


def test_v1_is_never_touched_while_live(v1_live):
    wh, _ = v1_live
    for stmt in wh.runs:
        for name in V1_OBJECTS:
            assert not re.search(rf"\.{name}\b", stmt), (name, stmt[:120])
    assert any("ai_roi_facts" in s for s in wh.runs)


def _views(runs: list[str]) -> list[str]:
    return [s.split("\n", 1)[0] for s in runs if "WITH METRICS" in s]


def test_metric_view_only_once_v1_is_gone(v1_live, v1_gone):
    """While v1 is live the seed builds the pre-release copy; mv_ai_roi only after cutover."""
    assert _views(v1_live[0].runs) == [f"CREATE OR REPLACE VIEW {SERVING}.mv_ai_roi_v2"]
    assert _views(v1_gone[0].runs) == [f"CREATE OR REPLACE VIEW {SERVING}.mv_ai_roi"]
    mv = [s for s in v1_gone[0].runs if "WITH METRICS" in s][0]
    assert f"source: {SERVING}.ai_roi_facts" in mv
    copy = [s for s in v1_live[0].runs if "WITH METRICS" in s][0]
    assert copy.split("\n", 1)[1] == mv.split("\n", 1)[1]                  # the same definition


def test_metric_view_check_fails_closed():
    """A principal that can see neither marker (no privilege on v1) must not replace mv_ai_roi."""
    wh, _ = _seed(set())
    assert _views(wh.runs) == [f"CREATE OR REPLACE VIEW {SERVING}.mv_ai_roi_v2"]


def test_tables_on_the_contract_are_overwritten_never_emptied():
    wh, _ = _seed({V1_MARKER}, on_contract=True)
    # entered claims and finance's decisions are app-written demo state, reset (recreated empty) by every seed
    resets = [s for s in wh.runs if s.startswith("CREATE OR REPLACE TABLE")]
    assert [s.split(" (")[0] for s in resets] == [f"CREATE OR REPLACE TABLE {SERVING}.ai_roi_benefit_decisions",
                                                  f"CREATE OR REPLACE TABLE {SERVING}.ai_roi_submitted_benefits"]
    loads = [s for s in wh.runs if s.startswith("INSERT")]
    assert len(loads) == len(AI_ROI_TABLES) - 2 + 4 and all(s.startswith("INSERT OVERWRITE ") for s in loads)


def test_reads_outside_the_module_are_gl_coa_and_org_only(v1_gone):
    wh, _ = v1_gone
    text = "\n".join(wh.runs + wh.queries)
    assert set(re.findall(rf"{CLOSE}\.(\w+)", text)) == {"gl_journal_entries", "chart_of_accounts", "dim_org"}
    schemas = set(re.findall(r"office_of_cfo\.(\w+)\.", text))
    assert schemas <= {f"{IND}_raw", f"{IND}_close", f"{IND}_serving", "information_schema"}
    assert f"{LEGACY_CATALOG}." not in text and "system." not in text


def test_every_contract_table_is_created_with_its_pinned_ddl(v1_gone):
    runs = v1_gone[0].runs
    for name in AI_ROI_TABLES:
        schema = RAW if name == "ai_roi_truth_ledger" else SERVING
        assert ddl(name, f"{schema}.{name}") in runs, name


def test_grant_principals_come_from_settings():
    s = dataclasses.replace(load_settings(), grant_principals=("p-1",))
    wh, _ = _seed({V1_MARKER}, s)
    grants = [x for x in wh.runs if x.startswith("GRANT")]
    assert grants and all(x.endswith("TO `p-1`") for x in grants)


def test_validation_failure_raises_before_any_write(monkeypatch):
    real = seed_mod.build_frames

    def broken(*a, **k):
        frames = real(*a, **k)
        frames["ai_roi_benefits"] = frames["ai_roi_benefits"].assign(flagged=True)
        return frames

    monkeypatch.setattr(seed_mod, "build_frames", broken)
    wh, files = Warehouse({V1_MARKER}), FakeFiles()
    with pytest.raises(ValueError, match="flagged"):
        seed_mod.seed_ai_roi(IND, DST, wh.run, wh.query, files)
    assert wh.runs == [] and files.uploads == []


def test_drop_v1_drops_exactly_the_v1_tables():
    runs = []
    drop_v1(SERVING, runs.append)
    assert {s.rsplit(".", 1)[1] for s in runs} == set(V1_TABLES) == set(V1_OBJECTS) - {"mv_ai_roi"}
    assert all(s.startswith("DROP TABLE IF EXISTS") for s in runs)


def test_cutover_builds_v2_before_touching_v1():
    wh, files = Warehouse({V1_MARKER}), FakeFiles()
    cutover(IND, DST, wh.run, wh.query, files, git_sha="abc123")
    drops = [i for i, s in enumerate(wh.runs) if s.startswith("DROP TABLE")]
    mv = [i for i, s in enumerate(wh.runs) if s.startswith(f"CREATE OR REPLACE VIEW {SERVING}.mv_ai_roi\n")]
    facts = max(i for i, s in enumerate(wh.runs) if "ai_roi_facts AS" in s)
    marker = [i for i, s in enumerate(wh.runs) if RELEASE_MARKER in s]
    assert len(mv) == 1 and len(drops) == len(V1_TABLES) and len(marker) == 1
    assert facts < mv[0] < min(drops) and max(drops) < marker[0]       # replaced, never missing
    assert "'abc123' AS git_sha" in wh.runs[marker[0]]
    # the pre-release copy goes last, once v2's mv_ai_roi is in place
    assert wh.runs[-1] == f"DROP VIEW IF EXISTS {SERVING}.mv_ai_roi_v2" and marker[0] < len(wh.runs) - 1


def test_a_failed_build_leaves_v1_untouched(monkeypatch):
    monkeypatch.setattr(seed_mod, "validate_frames", lambda *a: (_ for _ in ()).throw(ValueError("boom")))
    wh, files = Warehouse({V1_MARKER}), FakeFiles()
    with pytest.raises(ValueError):
        cutover(IND, DST, wh.run, wh.query, files, git_sha="abc123")
    assert wh.runs == []


def test_cutover_refuses_outside_the_release():
    assert release_blockers(True, "a" * 40, "a" * 40, []) == []
    assert len(release_blockers(False, "a" * 40, "b" * 40, ["app/server/ai_roi_queries.py"])) == 3
    assert v1_readers() == []          # the app, Genie and the dashboards all read v2 (layer 4)


def test_v1_readers_finds_v1_tables_and_v1_metric_fields(tmp_path):
    (tmp_path / "aibi" / "generated").mkdir(parents=True)
    (tmp_path / "genie").mkdir()
    (tmp_path / "app").mkdir()
    (tmp_path / "aibi" / "generated" / "x.dashboard.json").write_text('{"e": "MEASURE(`Fully Loaded Cost`)"}')
    (tmp_path / "genie" / "build.py").write_text('TABLE = "dim_use_case"')
    (tmp_path / "app" / "ok.py").write_text('X = "MEASURE(`Token Spend`)"  # v2, and "Fully Loaded Cost" unquoted')
    assert v1_readers(tmp_path) == ["genie/build.py", "aibi/generated/x.dashboard.json"]


# --- wiring: seed_industries.py, statically (it opens a workspace client on import) ----------
def _seed_industries_tree():
    return ast.parse((DATA_GENERATION / "seed_industries.py").read_text())


def test_seed_industries_imports_v2():
    tree = _seed_industries_tree()
    froms = {(n.module, a.name) for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    assert ("ai_roi", "seed_ai_roi") in froms
    assert not any(m == "ai_roi_semantic" for m, _ in froms)
    assert "AI_ROI_END_PERIOD" not in ast.unparse(tree)


def test_both_call_sites_pass_dst_behind_the_dependency_check():
    tree = _seed_industries_tree()
    parents = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "seed_ai_roi"]
    assert len(calls) == 2
    for call in calls:
        assert [ast.unparse(a) for a in call.args[2:]] == ["run", "query", "w.files"]
        assert ast.unparse(call.args[1]) in ("dst", "schemas(ind)")
        node, guarded = call, False
        while node in parents:
            node = parents[node]
            if isinstance(node, ast.If) and "find_spec" in ast.unparse(node.test) \
                    and "'pandas'" in ast.unparse(node.test) and "'pyarrow'" in ast.unparse(node.test):
                guarded = True
                break
        assert guarded, ast.unparse(call)


def test_ai_roi_package_import_needs_no_pandas():
    src = (DATA_GENERATION / "ai_roi" / "__init__.py").read_text()
    tree = ast.parse(src)
    top = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert top == []                                            # the seed is imported lazily
