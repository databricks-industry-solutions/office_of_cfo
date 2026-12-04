"""The API orchestrates; the engine calculates. ``service.py`` and ``claims.py`` hold no rule constants and no
arithmetic: a threshold, a ratio or a sum of money there belongs in ``ai_roi_engine``.

Allowed: rounding and slicing in the shaping, HTTP status codes, and input validation (bounds on an entered amount).
"""
from __future__ import annotations

import ast
import pathlib

AI_ROI = pathlib.Path(__file__).resolve().parents[1] / "ai_roi"
FILES = ("service.py", "claims.py")


def _tree(name: str) -> ast.Module:
    return ast.parse((AI_ROI / name).read_text())


def test_no_numeric_rule_constants_at_module_level():
    for name in FILES:
        for node in _tree(name).body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) \
                    and isinstance(node.value.value, (int, float)) and not isinstance(node.value.value, bool):
                raise AssertionError(f"{name}:{node.lineno}: a numeric constant; put it in ai_roi_engine.params")


def test_no_multiplication_or_division():
    """Products and ratios are calculations (the claims' SQL text and id building aside, which are strings)."""
    for name in FILES:
        for node in ast.walk(_tree(name)):
            if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mult, ast.Div, ast.FloorDiv)):
                raise AssertionError(f"{name}:{node.lineno}: arithmetic; move it into ai_roi_engine")


def test_the_service_compares_with_no_threshold():
    for node in ast.walk(_tree("service.py")):
        if isinstance(node, ast.Compare):
            for side in (node.left, *node.comparators):
                if isinstance(side, ast.Constant) and isinstance(side.value, float) and side.value not in (0.0,):
                    raise AssertionError(f"service.py:{node.lineno}: a threshold; it belongs in ai_roi_engine")
