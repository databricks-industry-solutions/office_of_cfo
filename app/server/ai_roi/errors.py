"""The ways a v2 request stops early."""
from __future__ import annotations


class SelectionError(ValueError):
    """An invalid selection parameter: the route answers 400."""


class Unavailable(RuntimeError):
    """The module can't answer. ``code``:

    - ``not_seeded``: the industry's v2 tables are missing -> 200 ``{"available": false}``;
    - ``settings``: ``ai_roi_settings`` is empty or malformed -> the same empty state;
    - ``org``: the industry's org can't be read (transient) -> 503.
    """

    def __init__(self, message: str, code: str = "not_seeded"):
        super().__init__(message)
        self.code = code
