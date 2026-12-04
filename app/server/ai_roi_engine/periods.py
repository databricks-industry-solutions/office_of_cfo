"""Month arithmetic on "YYYY-MM" periods. The engine works in seed months only; mapping to the display
calendar is the API's job (``server.demo_calendar``)."""
from __future__ import annotations

import re

_PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def months_between(a: str, b: str) -> int:
    if not (_PERIOD_RE.match(a) and _PERIOD_RE.match(b)):
        return 0
    ay, am = int(a[:4]), int(a[5:7])
    by, bm = int(b[:4]), int(b[5:7])
    return (by * 12 + bm) - (ay * 12 + am)


def shift_period(period: str, months: int) -> str:
    if not _PERIOD_RE.match(period):
        return period
    y, m = int(period[:4]), int(period[5:7])
    total = y * 12 + (m - 1) + months
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def span(start: str, end: str) -> list[str]:
    """Every month from ``start`` to ``end``, both included (empty if ``end`` is before ``start``)."""
    out, m = [], start
    while m <= end:
        out.append(m)
        m = shift_period(m, 1)
    return out
