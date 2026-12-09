"""The single "not meaningful" rule (FR-012, research.md R8, contracts/store-api.md).

Storage keeps raw values; quality is decided when data is read, so changes to the owner's
ceilings or marks apply to all stored history without re-ingesting. Feature 002 and later must
filter history with :func:`classify` and nothing else.
"""

from __future__ import annotations

import math
from enum import Enum
from typing import Protocol
from collections.abc import Mapping


class Quality(Enum):
    OK = "ok"
    MISSING = "missing"
    NOT_MEANINGFUL = "not_meaningful"


class _HasQualitySettings(Protocol):
    ceilings: Mapping[str, float]
    not_meaningful: tuple[str, ...]


def _is_missing(value: float | None) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def classify(value: float | None, metric: str, entry: _HasQualitySettings | None) -> Quality:
    """Classify one multiple. Rules, in order:

    1. None/NaN -> MISSING
    2. zero or negative -> NOT_MEANINGFUL
    3. metric in entry.not_meaningful -> NOT_MEANINGFUL
    4. value above entry.ceilings[metric] -> NOT_MEANINGFUL
    5. otherwise -> OK

    With ``entry=None`` (ticker not on the watchlist) only rules 1-2 apply.
    """
    if _is_missing(value):
        return Quality.MISSING
    if value <= 0:
        return Quality.NOT_MEANINGFUL
    if entry is not None:
        if metric in entry.not_meaningful:
            return Quality.NOT_MEANINGFUL
        ceiling = entry.ceilings.get(metric)
        if ceiling is not None and value > ceiling:
            return Quality.NOT_MEANINGFUL
    return Quality.OK


def above_review_level(value: float | None, review_level: float) -> bool:
    """True for a present value strictly above the review level (reported, never flagged)."""
    return not _is_missing(value) and value > review_level
