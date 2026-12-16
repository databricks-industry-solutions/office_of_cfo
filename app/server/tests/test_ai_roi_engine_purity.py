"""The AI ROI engine is pure: only the standard library and itself, so the app, the seed and the Genie build can
all load it, and nothing in it reads, writes or keeps per-request state."""
from __future__ import annotations

import ast
import pathlib

ENGINE = pathlib.Path(__file__).resolve().parents[1] / "ai_roi_engine"
ALLOWED = {"__future__", "dataclasses", "typing", "collections", "math", "statistics", "re", "datetime",
           "functools", "itertools", "enum", "types", "decimal"}


def _imports(path: pathlib.Path) -> list[tuple[str, int]]:
    """(module, level) for every import: level 0 is absolute, 1 is the engine itself, 2+ reaches outside it."""
    out = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out += [(a.name, 0) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            out.append((node.module or "", node.level))
    return out


def test_the_engine_imports_only_the_standard_library_and_itself():
    files = sorted(ENGINE.glob("*.py"))
    assert files
    bad = [(f.name, m, lvl) for f in files for m, lvl in _imports(f)
           if (lvl == 0 and m.split(".")[0] not in ALLOWED) or lvl > 1]
    assert bad == [], bad


def test_the_fact_contract_is_what_the_reads_supply():
    import sys
    sys.path.insert(0, str(ENGINE.parents[1]))
    from server.ai_roi import reads
    from server.ai_roi_engine.facts import Fact
    supplied = set(reads.FACT_KEYS) | {"target_ratio", "amount", "tokens"}
    assert set(Fact.__annotations__) - {"forecast"} == supplied
