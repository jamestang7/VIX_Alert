"""Shared pytest fixtures for market_dash tests.

Real Capital IQ and Wind files are never committed (FR-036). Tests that need them read the
git-ignored sample-data folder and skip, naming the missing file, when it is absent.
"""

from __future__ import annotations

import os
import socket
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"

_ENV_VARS = (
    "MARKET_DASH_HOME",
    "MARKET_DASH_INBOX",
    "MARKET_DASH_PROCESSED",
    "MARKET_DASH_REJECTED",
    "MARKET_DASH_STORE",
    "MARKET_DASH_WATCHLIST",
)


@pytest.fixture
def project_home(tmp_path, monkeypatch) -> Path:
    """An empty project home in tmp, with MARKET_DASH_HOME pointing at it."""
    for name in _ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("MARKET_DASH_HOME", str(home))
    return home


@pytest.fixture
def sample_data_dir() -> Path:
    """The owner's real sample folder (git-ignored)."""
    configured = os.environ.get("MARKET_DASH_SAMPLE_DATA")
    path = Path(configured) if configured else REPO_ROOT / "sample_data"
    if not path.is_absolute():
        path = REPO_ROOT / path
    return path


@pytest.fixture
def require_sample(sample_data_dir):
    """Return a function that gives a sample file's path or skips the test naming it."""

    def _require(name: str) -> Path:
        path = sample_data_dir / name
        if not path.exists():
            pytest.skip(f"real sample not available: {path}")
        return path

    return _require


@pytest.fixture
def no_network(monkeypatch):
    """Fail any attempt to open a network connection (FR-034)."""

    def _blocked(*args, **kwargs):
        raise AssertionError(f"network access attempted: {args!r}")

    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
