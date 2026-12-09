import math

import pytest

from market_dash.valuation.quality import Quality, above_review_level, classify
from market_dash.watchlist.model import WatchlistEntry


def entry(**kwargs) -> WatchlistEntry:
    return WatchlistEntry(ticker="AAAA", name="A", type="stock", **kwargs)


@pytest.mark.parametrize("value", [None, math.nan])
def test_missing(value):
    assert classify(value, "pe", None) is Quality.MISSING
    assert classify(value, "pe", entry(not_meaningful=("pe",))) is Quality.MISSING


@pytest.mark.parametrize("value", [0.0, -0.01, -50.0])
def test_zero_or_negative_not_meaningful(value):
    assert classify(value, "pb", None) is Quality.NOT_MEANINGFUL
    assert classify(value, "pb", entry()) is Quality.NOT_MEANINGFUL


def test_positive_ok_without_entry():
    assert classify(900.0, "pe", None) is Quality.OK


def test_marked_metric_not_meaningful():
    e = entry(not_meaningful=("pb",))
    assert classify(1.5, "pb", e) is Quality.NOT_MEANINGFUL
    assert classify(1.5, "pe", e) is Quality.OK


def test_ceiling_boundary():
    e = entry(ceilings={"pe": 200.0})
    assert classify(200.0, "pe", e) is Quality.OK
    assert classify(200.01, "pe", e) is Quality.NOT_MEANINGFUL
    assert classify(500.0, "ps", e) is Quality.OK  # ceiling is per metric


def test_above_review_level():
    assert above_review_level(200.0, 200.0) is False
    assert above_review_level(200.5, 200.0) is True
    assert above_review_level(None, 200.0) is False
    assert above_review_level(math.nan, 200.0) is False
