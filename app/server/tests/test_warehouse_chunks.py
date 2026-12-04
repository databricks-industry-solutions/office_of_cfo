"""warehouse._run follows every result chunk and refuses a truncated result."""
from __future__ import annotations

import pathlib
import sys
from types import SimpleNamespace as NS

import pytest

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server import warehouse  # noqa: E402


class FakeStatements:
    def __init__(self, truncated=False):
        self.truncated = truncated

    def execute_statement(self, **_):
        return NS(status=NS(state=NS(value="SUCCEEDED"), error=None), statement_id="s-1",
                  manifest=NS(schema=NS(columns=[NS(name="n")]), truncated=self.truncated),
                  result=NS(data_array=[["1"], ["2"]], next_chunk_index=1))

    def get_statement_result_chunk_n(self, statement_id, chunk_index):
        assert statement_id == "s-1"
        return {1: NS(data_array=[["3"]], next_chunk_index=2), 2: NS(data_array=[["4"]], next_chunk_index=None)}[
            chunk_index]


def test_every_chunk_is_read(monkeypatch):
    monkeypatch.setattr(warehouse, "get_read_client", lambda: NS(statement_execution=FakeStatements()))
    assert [r["n"] for r in warehouse._run("SELECT n FROM t")] == ["1", "2", "3", "4"]


def test_a_truncated_result_fails_loudly(monkeypatch):
    monkeypatch.setattr(warehouse, "get_read_client",
                        lambda: NS(statement_execution=FakeStatements(truncated=True)))
    with pytest.raises(RuntimeError, match="truncated"):
        warehouse._run("SELECT n FROM t")


def test_a_truncated_result_is_not_retried(monkeypatch):
    calls = []
    monkeypatch.setattr(warehouse, "_run", lambda sql: calls.append(sql) or (_ for _ in ()).throw(
        warehouse.ResultTruncated("truncated")))
    with pytest.raises(warehouse.ResultTruncated):
        warehouse._execute("SELECT n FROM t", retries=3)
    assert len(calls) == 1                                         # the same query would be cut again


def test_reads_run_as_the_viewer_and_writes_as_the_app(monkeypatch):
    """SELECTs go through the read client (the viewer in CFO_DATA_IDENTITY=user), writes never do."""
    used = []
    monkeypatch.setattr(warehouse, "get_read_client", lambda: used.append("read") or NS(statement_execution=FakeStatements()))
    monkeypatch.setattr(warehouse, "get_workspace_client", lambda: used.append("app") or NS(statement_execution=FakeStatements()))
    warehouse._run("SELECT n FROM t")
    warehouse._run("INSERT INTO t VALUES (1)")
    assert used == ["read", "app"]


def test_cached_reads_are_partitioned_per_viewer(monkeypatch):
    rows = {"ana": [{"n": "a"}], "bob": [{"n": "b"}]}
    who = {"v": "ana"}
    monkeypatch.setattr(warehouse, "data_scope_key", lambda: who["v"])
    monkeypatch.setattr(warehouse, "_execute", lambda sql, retries=0: rows[who["v"]])
    warehouse.invalidate_cache()
    assert warehouse.query("SELECT n FROM t") == [{"n": "a"}]
    who["v"] = "bob"
    assert warehouse.query("SELECT n FROM t") == [{"n": "b"}]
