"""Offline regression tests that pin the current behaviour of ``vix_alert``.

Constitution Principle III: existing ``vix_alert`` behaviour must never change. These tests
were written against the unchanged code before any other feature-001 change, and every later
feature must keep them green.

All data here is made up. Network sources are replaced, so nothing leaves the machine.

Snapshots live in ``tests/regression/snapshots/``. To regenerate them deliberately (only when
the owner has agreed that behaviour may change, which Principle III forbids), run with
``VIX_ALERT_UPDATE_SNAPSHOTS=1``.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pandas as pd
import pytest

from vix_alert import VIXAnalyzer
from vix_alert import cli as vix_cli

SNAPSHOTS = Path(__file__).parent / "snapshots"
UPDATE = os.environ.get("VIX_ALERT_UPDATE_SNAPSHOTS") == "1"

# Made-up VIX closes: 30 business days with a gentle wave and a spike at the end.
_CLOSES = [
    15.2, 15.8, 16.1, 15.5, 14.9, 14.6, 15.0, 15.9, 16.7, 17.2,
    16.8, 16.0, 15.4, 15.1, 15.6, 16.4, 17.5, 18.1, 17.3, 16.6,
    16.2, 15.7, 15.3, 15.9, 16.8, 18.0, 19.4, 21.2, 23.5, 26.1,
]


def _made_up_frame() -> pd.DataFrame:
    index = pd.bdate_range("2026-01-02", periods=len(_CLOSES), name="Date")
    return pd.DataFrame(
        {
            "Open": _CLOSES,
            "High": [c + 0.5 for c in _CLOSES],
            "Low": [c - 0.5 for c in _CLOSES],
            "Close": _CLOSES,
            "Volume": [0] * len(_CLOSES),
        },
        index=index,
    )


def _fail(name: str):
    def _raise(self, period):  # noqa: ARG001
        raise AssertionError(f"{name} must not be reached in this test")

    return _raise


@pytest.fixture
def offline(monkeypatch):
    """yfinance source returns made-up data; the other sources must not be reached."""
    monkeypatch.setattr(VIXAnalyzer, "_fetch_from_yahoo", lambda self, period: _made_up_frame())
    monkeypatch.setattr(VIXAnalyzer, "_fetch_from_stooq", _fail("Stooq"))
    monkeypatch.setattr(VIXAnalyzer, "_fetch_from_yahoo_direct", _fail("Yahoo direct"))


def _check_snapshot(name: str, actual: str) -> None:
    path = SNAPSHOTS / name
    if UPDATE:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(actual, encoding="utf-8", newline="\n")
    assert path.exists(), f"missing snapshot {path}; see module docstring"
    expected = path.read_text(encoding="utf-8")
    assert actual == expected


# --- VIXAnalyzer API ---------------------------------------------------------------------


def test_calculate_statistics_values(offline):
    analyzer = VIXAnalyzer()
    analyzer.fetch_data(period="1y")
    stats = analyzer.calculate_statistics()
    _check_snapshot("statistics.json", json.dumps(stats, indent=2, sort_keys=True) + "\n")


def test_to_dict_matches_statistics(offline):
    analyzer = VIXAnalyzer()
    analyzer.fetch_data(period="1y")
    stats = analyzer.calculate_statistics()
    as_dict = analyzer.to_dict()
    assert as_dict == stats
    assert as_dict is not analyzer.stats  # a copy, not the internal dict
    assert list(as_dict) == [
        "mean",
        "std",
        "mean_minus_2std",
        "mean_minus_1std",
        "mean_plus_1std",
        "mean_plus_2std",
        "current_vix",
        "last_updated",
        "observations",
    ]


def test_to_dict_calculates_when_needed(offline):
    analyzer = VIXAnalyzer()
    analyzer.fetch_data(period="1y")
    assert analyzer.to_dict()["observations"] == float(len(_CLOSES))


def test_summary_text(offline):
    analyzer = VIXAnalyzer()
    analyzer.fetch_data(period="1y")
    _check_snapshot("summary.txt", analyzer.get_summary())


def test_default_ticker():
    assert VIXAnalyzer().ticker == "^VIX"


def test_calculate_without_data_raises():
    with pytest.raises(ValueError, match="No data available"):
        VIXAnalyzer().calculate_statistics()


@pytest.mark.parametrize(
    ("current", "level"),
    [
        (25.0, "EXTREME HIGH (>+2std)"),
        (24.0, "EXTREME HIGH (>+2std)"),
        (23.0, "HIGH (+1std to +2std)"),
        (22.0, "HIGH (+1std to +2std)"),
        (21.0, "ABOVE AVERAGE (mean to +1std)"),
        (20.0, "ABOVE AVERAGE (mean to +1std)"),
        (19.0, "BELOW AVERAGE (-1std to mean)"),
        (18.0, "BELOW AVERAGE (-1std to mean)"),
        (17.0, "LOW (-2std to -1std)"),
        (16.0, "LOW (-2std to -1std)"),
        (15.0, "EXTREME LOW (<-2std)"),
    ],
)
def test_current_level_bands(current, level):
    analyzer = VIXAnalyzer()
    analyzer.stats = {
        "mean": 20.0,
        "std": 2.0,
        "mean_minus_2std": 16.0,
        "mean_minus_1std": 18.0,
        "mean_plus_1std": 22.0,
        "mean_plus_2std": 24.0,
        "current_vix": current,
        "last_updated": "2026-01-01 00:00:00",
        "observations": 10.0,
    }
    assert analyzer.get_current_level() == (current, level)


@pytest.mark.parametrize(
    ("period", "days"),
    [("1y", 365), ("2y", 730), ("6mo", 180), ("30d", 30), ("garbage", 365)],
)
def test_period_to_start_date(period, days):
    from datetime import datetime, timedelta

    end = datetime(2026, 6, 30, 12, 0, 0)
    assert VIXAnalyzer._period_to_start_date(period, end) == end - timedelta(days=days)


# --- Fallback order ----------------------------------------------------------------------


def test_fallback_order(monkeypatch):
    calls: list[str] = []

    def make(name, result):
        def fetch(self, period):
            calls.append(name)
            if isinstance(result, Exception):
                raise result
            return result

        return fetch

    frame = _made_up_frame()

    # yfinance fails -> Stooq used
    monkeypatch.setattr(VIXAnalyzer, "_fetch_from_yahoo", make("yahoo", RuntimeError("down")))
    monkeypatch.setattr(VIXAnalyzer, "_fetch_from_stooq", make("stooq", frame))
    monkeypatch.setattr(VIXAnalyzer, "_fetch_from_yahoo_direct", make("direct", frame))
    VIXAnalyzer().fetch_data()
    assert calls == ["yahoo", "stooq"]

    # yfinance and Stooq fail (Stooq returns empty) -> Yahoo direct used
    calls.clear()
    monkeypatch.setattr(VIXAnalyzer, "_fetch_from_stooq", make("stooq", pd.DataFrame()))
    VIXAnalyzer().fetch_data()
    assert calls == ["yahoo", "stooq", "direct"]

    # all fail -> RuntimeError naming all three sources
    calls.clear()
    monkeypatch.setattr(VIXAnalyzer, "_fetch_from_yahoo_direct", make("direct", ValueError("x")))
    with pytest.raises(RuntimeError) as excinfo:
        VIXAnalyzer().fetch_data()
    message = str(excinfo.value)
    assert message.startswith("Failed to fetch VIX data from all sources:")
    for source in ("Yahoo Finance (yfinance)", "Stooq", "Yahoo Finance (direct)"):
        assert source in message
    assert calls == ["yahoo", "stooq", "direct"]


def test_fetch_sorts_index(monkeypatch):
    frame = _made_up_frame().iloc[::-1]
    monkeypatch.setattr(VIXAnalyzer, "_fetch_from_yahoo", lambda self, period: frame)
    data = VIXAnalyzer().fetch_data()
    assert data.index.is_monotonic_increasing


# --- vix-alert command line --------------------------------------------------------------


def _run_cli(monkeypatch, capsys, *args: str) -> str:
    monkeypatch.setattr(sys, "argv", ["vix-alert", *args])
    vix_cli.main()
    return capsys.readouterr().out


def test_cli_default_output(offline, monkeypatch, capsys):
    _check_snapshot("cli_default.txt", _run_cli(monkeypatch, capsys))


def test_cli_json_output(offline, monkeypatch, capsys):
    _check_snapshot("cli_json.txt", _run_cli(monkeypatch, capsys, "--json"))


def test_cli_passes_period(monkeypatch, capsys):
    seen: list[str] = []

    def fetch(self, period):
        seen.append(period)
        return _made_up_frame()

    monkeypatch.setattr(VIXAnalyzer, "_fetch_from_yahoo", fetch)
    _run_cli(monkeypatch, capsys, "--period", "6mo")
    _run_cli(monkeypatch, capsys)
    assert seen == ["6mo", "1y"]


def test_cli_parser_options():
    parser = vix_cli.build_parser()
    args = parser.parse_args([])
    assert args.period == "1y"
    assert args.json is False
