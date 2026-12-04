"""load_documents.py warns, and does not crash, when no documents were generated."""
from __future__ import annotations

import importlib.util
import types
from pathlib import Path

import _common

ROOT = Path(__file__).resolve().parents[2]


def _load(monkeypatch):
    monkeypatch.setattr(_common, "workspace_client", lambda: types.SimpleNamespace())
    monkeypatch.setattr(_common, "require_warehouse", lambda: "wh")
    spec = importlib.util.spec_from_file_location("load_documents_script", ROOT / "data_generation" / "load_documents.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_missing_documents_folder_loads_zero_documents(monkeypatch, tmp_path, capsys):
    mod = _load(monkeypatch)
    monkeypatch.setattr(mod, "DOCS_OUT", tmp_path / "does-not-exist")
    monkeypatch.setattr(mod, "require_warehouse", lambda: "wh")
    monkeypatch.setattr(mod, "run_sql", lambda stmt, warehouse_id: None)
    mod.main()
    out = capsys.readouterr().out
    assert "No generated documents found" in out
    assert "Loaded 0 documents" in out
