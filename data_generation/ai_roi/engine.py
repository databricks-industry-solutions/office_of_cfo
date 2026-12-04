"""The app's AI ROI engine (``app/server/ai_roi_engine``), loaded by file path for the seed and the Genie build.

The engine is pure (standard library only), so it loads without the app. It is loaded by path rather than by
putting ``app/server`` on ``sys.path``: that folder has an ``ai_roi`` package of its own, which would shadow this
one.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[2] / "app" / "server" / "ai_roi_engine"


def load():
    """The ``ai_roi_engine`` package (its submodules import as ``ai_roi_engine.<name>``)."""
    if "ai_roi_engine" not in sys.modules:
        spec = importlib.util.spec_from_file_location("ai_roi_engine", ENGINE / "__init__.py",
                                                      submodule_search_locations=[str(ENGINE)])
        module = importlib.util.module_from_spec(spec)
        sys.modules["ai_roi_engine"] = module
        spec.loader.exec_module(module)
    return sys.modules["ai_roi_engine"]


load()
from ai_roi_engine import explain, params  # noqa: E402

Params, ParamsError = params.Params, params.ParamsError
