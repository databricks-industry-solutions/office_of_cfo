"""Setup.sql() pauses between polls of a running statement and gives up on a stuck one."""
from __future__ import annotations

import importlib.util
import types
from pathlib import Path

import pytest
from databricks.sdk.service.sql import StatementState

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("setup_script", ROOT / "scripts" / "setup.py")
setup_script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(setup_script)


def _resp(state, rows=None):
    return types.SimpleNamespace(
        statement_id="s1", status=types.SimpleNamespace(state=state, error=None),
        result=types.SimpleNamespace(data_array=rows) if rows is not None else None)


def _setup(first, polls):
    s = setup_script.Setup(types.SimpleNamespace(profile=None, target="test", var=[]))
    polled = iter(polls)
    s._w = types.SimpleNamespace(statement_execution=types.SimpleNamespace(
        execute_statement=lambda **k: first,
        get_statement=lambda statement_id: next(polled)))
    return s


def test_running_statement_is_polled_with_a_pause(monkeypatch):
    sleeps = []
    monkeypatch.setattr(setup_script.time, "sleep", sleeps.append)
    s = _setup(_resp(StatementState.RUNNING),
               [_resp(StatementState.RUNNING), _resp(StatementState.SUCCEEDED, [["1"]])])
    assert s.sql("SELECT 1", warehouse_id="wh") == [["1"]]
    assert sleeps == [setup_script.SQL_POLL_SECONDS] * 2


def test_stuck_statement_times_out(monkeypatch):
    clock = iter(range(0, 10_000, 400))
    monkeypatch.setattr(setup_script.time, "sleep", lambda _s: None)
    monkeypatch.setattr(setup_script.time, "monotonic", lambda: next(clock))
    s = _setup(_resp(StatementState.PENDING), [_resp(StatementState.PENDING)] * 50)
    with pytest.raises(RuntimeError, match="still running"):
        s.sql("SELECT 1", warehouse_id="wh")
