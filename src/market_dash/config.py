"""Settings from environment variables and overrides (research.md R11).

Relative paths resolve against the project home. Nothing here touches the disk.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

# setting name -> (environment variable, default relative to home)
_PATH_SETTINGS: dict[str, tuple[str, str]] = {
    "inbox": ("MARKET_DASH_INBOX", "data/inbox"),
    "processed": ("MARKET_DASH_PROCESSED", "data/processed"),
    "rejected": ("MARKET_DASH_REJECTED", "data/rejected"),
    "store": ("MARKET_DASH_STORE", "data/store/market.db"),
    "watchlist": ("MARKET_DASH_WATCHLIST", "config/watchlist.toml"),
    "sample_data": ("MARKET_DASH_SAMPLE_DATA", "sample_data"),
}


@dataclass(frozen=True)
class Settings:
    home: Path
    inbox: Path
    processed: Path
    rejected: Path
    store: Path
    watchlist: Path
    sample_data: Path


def load_settings(overrides: Mapping[str, str | Path | None] | None = None) -> Settings:
    """Build settings: defaults, then environment variables, then non-None overrides."""
    overrides = {k: v for k, v in (overrides or {}).items() if v is not None}
    unknown = set(overrides) - set(_PATH_SETTINGS) - {"home"}
    if unknown:
        raise ValueError(f"unknown setting(s): {', '.join(sorted(unknown))}")

    home_raw = overrides.get("home") or os.environ.get("MARKET_DASH_HOME") or os.getcwd()
    home = Path(home_raw).expanduser().absolute()

    values: dict[str, Path] = {}
    for name, (env_var, default) in _PATH_SETTINGS.items():
        raw = overrides.get(name) or os.environ.get(env_var) or default
        path = Path(raw).expanduser()
        values[name] = path if path.is_absolute() else home / path

    return Settings(home=home, **values)
