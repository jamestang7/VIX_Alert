"""Watchlist model and validation (data-model.md "Watchlist (TOML)", FR-032).

The owner's watchlist is a local, git-ignored TOML file. Its shape is documented in
specs/001-ciq-ingest-watchlist-seed/contracts/watchlist-format.md and in the committed
config/watchlist.example.toml.
"""

from __future__ import annotations

import math
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

METRICS: tuple[str, ...] = ("pe", "pb", "ps")
ENTRY_TYPES: tuple[str, ...] = ("stock", "index")
DEFAULT_REVIEW_LEVEL = 200.0

BAND_MAIN = ("opportunity", "watch", "danger")
BAND_FIELDS = BAND_MAIN + tuple(f"{name}_alt" for name in BAND_MAIN)
ENTRY_FIELDS = (
    "ticker",
    "name",
    "wind_code",
    "type",
    "bands",
    "target_multiples",
    "ceilings",
    "not_meaningful",
    "review",
    "notes",
)


@dataclass(frozen=True)
class BandSet:
    opportunity: float | None = None
    watch: float | None = None
    danger: float | None = None
    opportunity_alt: float | None = None
    watch_alt: float | None = None
    danger_alt: float | None = None

    def main_values(self) -> tuple[float | None, float | None, float | None]:
        return (self.opportunity, self.watch, self.danger)


@dataclass(frozen=True)
class WatchlistEntry:
    ticker: str
    name: str
    type: str
    wind_code: str | None = None
    bands: Mapping[str, BandSet] = field(default_factory=dict)
    target_multiples: Mapping[str, tuple[float, ...]] = field(default_factory=dict)
    ceilings: Mapping[str, float] = field(default_factory=dict)
    not_meaningful: tuple[str, ...] = ()
    review: tuple[str, ...] = ()
    notes: str | None = None


@dataclass(frozen=True)
class WatchlistSettings:
    review_level: float = DEFAULT_REVIEW_LEVEL


@dataclass(frozen=True)
class Watchlist:
    settings: WatchlistSettings
    entries: tuple[WatchlistEntry, ...]

    def get(self, ticker: str) -> WatchlistEntry | None:
        wanted = ticker.strip().upper()
        for entry in self.entries:
            if entry.ticker.upper() == wanted:
                return entry
        return None

    def __contains__(self, ticker: object) -> bool:
        return isinstance(ticker, str) and self.get(ticker) is not None

    @property
    def band_set_count(self) -> int:
        return sum(len(entry.bands) for entry in self.entries)

    @property
    def review_note_count(self) -> int:
        return sum(len(entry.review) for entry in self.entries)


class WatchlistError(Exception):
    """The watchlist could not be loaded; ``problems`` lists every issue found."""

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


def load_watchlist(path: Path) -> Watchlist:
    """Read and validate a watchlist file. Raises FileNotFoundError or WatchlistError."""
    text = Path(path).read_text(encoding="utf-8-sig")
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise WatchlistError([f"not valid TOML: {exc}"]) from exc
    return parse_watchlist(data)


def parse_watchlist(data: Mapping[str, Any]) -> Watchlist:
    """Validate parsed TOML data and build a Watchlist (collects all problems first)."""
    problems: list[str] = []

    for key in data:
        if key not in ("settings", "entry"):
            problems.append(f"top level: unknown key {key!r}")

    review_level = DEFAULT_REVIEW_LEVEL
    settings = data.get("settings", {})
    if not isinstance(settings, Mapping):
        problems.append("settings: must be a table")
    else:
        for key in settings:
            if key != "review_level":
                problems.append(f"settings: unknown key {key!r}")
        if "review_level" in settings:
            value = settings["review_level"]
            if not _is_number(value) or value <= 0:
                problems.append(f"settings.review_level: must be a positive number, got {value!r}")
            else:
                review_level = float(value)

    raw_entries = data.get("entry", [])
    if not isinstance(raw_entries, list):
        problems.append("entry: must be an array of tables ([[entry]])")
        raw_entries = []

    entries: list[WatchlistEntry] = []
    seen: dict[str, int] = {}
    for index, raw in enumerate(raw_entries, start=1):
        entry, entry_problems = _parse_entry(raw, index)
        problems.extend(entry_problems)
        if entry is None:
            continue
        key = entry.ticker.upper()
        if key in seen:
            problems.append(
                f'entry "{entry.ticker}": ticker: duplicate of entry #{seen[key]}'
            )
            continue
        seen[key] = index
        entries.append(entry)

    if problems:
        raise WatchlistError(problems)
    return Watchlist(WatchlistSettings(review_level), tuple(entries))


def _parse_entry(raw: Any, index: int) -> tuple[WatchlistEntry | None, list[str]]:
    if not isinstance(raw, Mapping):
        return None, [f"entry #{index}: must be a table"]

    ticker = raw.get("ticker")
    label = f'entry "{ticker}"' if isinstance(ticker, str) and ticker.strip() else f"entry #{index}"
    problems: list[str] = []

    def problem(field_name: str, text: str) -> None:
        problems.append(f"{label}: {field_name}: {text}")

    for key in raw:
        if key not in ENTRY_FIELDS:
            problem(key, "unknown field")

    for required in ("ticker", "name", "type"):
        value = raw.get(required)
        if not isinstance(value, str) or not value.strip():
            problem(required, "required text is missing")

    entry_type = raw.get("type")
    if isinstance(entry_type, str) and entry_type.strip() and entry_type not in ENTRY_TYPES:
        problem("type", f"must be one of {', '.join(ENTRY_TYPES)}, got {entry_type!r}")

    for optional_text in ("wind_code", "notes"):
        if optional_text in raw and not isinstance(raw[optional_text], str):
            problem(optional_text, "must be text")

    bands: dict[str, BandSet] = {}
    raw_bands = raw.get("bands", {})
    if not isinstance(raw_bands, Mapping):
        problem("bands", "must be a table")
    else:
        for metric, raw_set in raw_bands.items():
            if metric not in METRICS:
                problem(f"bands.{metric}", f"unknown metric (use {', '.join(METRICS)})")
                continue
            if not isinstance(raw_set, Mapping):
                problem(f"bands.{metric}", "must be a table")
                continue
            values: dict[str, float] = {}
            for key, value in raw_set.items():
                if key not in BAND_FIELDS:
                    problem(f"bands.{metric}.{key}", "unknown field")
                elif not _is_number(value):
                    problem(f"bands.{metric}.{key}", f"must be a number, got {value!r}")
                else:
                    values[key] = float(value)
            if not any(name in values for name in BAND_MAIN):
                problem(f"bands.{metric}", "needs at least one of opportunity, watch, danger")
            bands[metric] = BandSet(**values)

    targets: dict[str, tuple[float, ...]] = {}
    raw_targets = raw.get("target_multiples", {})
    if not isinstance(raw_targets, Mapping):
        problem("target_multiples", "must be a table")
    else:
        for metric, value in raw_targets.items():
            where = f"target_multiples.{metric}"
            if metric not in METRICS:
                problem(where, f"unknown metric (use {', '.join(METRICS)})")
                continue
            items = value if isinstance(value, list) else [value]
            if not items or not all(_is_number(v) and v > 0 for v in items):
                problem(where, f"must be positive numbers, got {value!r}")
                continue
            targets[metric] = tuple(float(v) for v in items)

    ceilings: dict[str, float] = {}
    raw_ceilings = raw.get("ceilings", {})
    if not isinstance(raw_ceilings, Mapping):
        problem("ceilings", "must be a table")
    else:
        for metric, value in raw_ceilings.items():
            where = f"ceilings.{metric}"
            if metric not in METRICS:
                problem(where, f"unknown metric (use {', '.join(METRICS)})")
            elif not _is_number(value) or value <= 0:
                problem(where, f"must be a positive number, got {value!r}")
            else:
                ceilings[metric] = float(value)

    not_meaningful: list[str] = []
    raw_nm = raw.get("not_meaningful", [])
    if not isinstance(raw_nm, list):
        problem("not_meaningful", "must be a list of metrics")
    else:
        for metric in raw_nm:
            if metric not in METRICS:
                problem("not_meaningful", f"unknown metric {metric!r} (use {', '.join(METRICS)})")
            elif metric not in not_meaningful:
                not_meaningful.append(metric)

    review: list[str] = []
    raw_review = raw.get("review", [])
    if not isinstance(raw_review, list) or not all(isinstance(r, str) for r in raw_review):
        problem("review", "must be a list of text")
    else:
        review = list(raw_review)

    if problems:
        return None, problems

    return (
        WatchlistEntry(
            ticker=raw["ticker"].strip(),
            name=raw["name"].strip(),
            type=raw["type"],
            wind_code=raw.get("wind_code"),
            bands=bands,
            target_multiples=targets,
            ceilings=ceilings,
            not_meaningful=tuple(not_meaningful),
            review=tuple(review),
            notes=raw.get("notes"),
        ),
        [],
    )


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )
