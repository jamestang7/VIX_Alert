from pathlib import Path

import pytest

from market_dash.config import load_settings


def test_defaults_relative_to_home(project_home):
    s = load_settings()
    assert s.home == project_home.absolute()
    assert s.inbox == project_home / "data" / "inbox"
    assert s.processed == project_home / "data" / "processed"
    assert s.rejected == project_home / "data" / "rejected"
    assert s.store == project_home / "data" / "store" / "market.db"
    assert s.watchlist == project_home / "config" / "watchlist.toml"
    assert s.sample_data == project_home / "sample_data"


def test_env_overrides_default(project_home, monkeypatch):
    monkeypatch.setenv("MARKET_DASH_INBOX", "drop")
    assert load_settings().inbox == project_home / "drop"


def test_absolute_env_path_kept(project_home, monkeypatch, tmp_path):
    target = tmp_path / "elsewhere" / "db.sqlite"
    monkeypatch.setenv("MARKET_DASH_STORE", str(target))
    assert load_settings().store == target


def test_explicit_override_beats_env(project_home, monkeypatch):
    monkeypatch.setenv("MARKET_DASH_WATCHLIST", "a.toml")
    assert load_settings({"watchlist": "b.toml"}).watchlist == project_home / "b.toml"


def test_none_override_ignored(project_home):
    assert load_settings({"inbox": None}).inbox == project_home / "data" / "inbox"


def test_home_override(tmp_path, project_home):
    other = tmp_path / "other"
    assert load_settings({"home": other}).inbox == other / "data" / "inbox"


def test_unknown_override_rejected(project_home):
    with pytest.raises(ValueError, match="unknown setting"):
        load_settings({"inboxx": "x"})


def test_no_disk_access(project_home):
    s = load_settings()
    assert not Path(s.inbox).exists()
