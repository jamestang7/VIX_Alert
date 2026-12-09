"""One-time watchlist seed from the Wind sheets (FR-022..FR-031, research.md R2).

The result is the owner's local, git-ignored TOML watchlist. Only the owner's settings are
written (FR-029): sheet market data (current multiples, % changes) is used for review notes and
not-meaningful marks only, then discarded.
"""

from __future__ import annotations

import json
import os
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from market_dash.watchlist.model import (
    BAND_MAIN,
    DEFAULT_REVIEW_LEVEL,
    METRICS,
    BandSet,
    Watchlist,
    WatchlistEntry,
    WatchlistSettings,
    parse_watchlist,
)
from market_dash.watchlist.wind_sheet import SheetRow, parse_band_cell, read_sheet, wind_to_ticker


class SeedRefused(Exception):
    """A watchlist already exists and --replace was not given (FR-022)."""


class SeedError(Exception):
    """The seed could not produce a valid file; nothing was written."""


@dataclass
class SeedResult:
    watchlist: Watchlist
    text: str
    from_stock_sheet: int
    from_index_sheet: int
    path: Path
    written: bool
    backup: Path | None = None
    review: list[tuple[str, str]] = field(default_factory=list)  # (ticker, note)

    @property
    def band_sets_by_metric(self) -> dict[str, int]:
        counts = {m: 0 for m in METRICS}
        for entry in self.watchlist.entries:
            for metric in entry.bands:
                counts[metric] += 1
        return counts


def parse_target(spec: str) -> tuple[str, str, tuple[float, ...]]:
    """``TICKER:METRIC=V1[,V2...]`` -> (ticker, metric, values). Raises ValueError."""
    try:
        left, values_text = spec.split("=", 1)
        ticker, metric = left.split(":", 1)
    except ValueError:
        raise ValueError(f"--target {spec!r}: expected TICKER:METRIC=V1[,V2...]") from None
    ticker, metric = ticker.strip(), metric.strip().lower()
    if not ticker or metric not in METRICS:
        raise ValueError(f"--target {spec!r}: metric must be one of {', '.join(METRICS)}")
    try:
        values = tuple(float(v) for v in values_text.split(",") if v.strip())
    except ValueError:
        raise ValueError(f"--target {spec!r}: values must be numbers") from None
    if not values or any(v <= 0 for v in values):
        raise ValueError(f"--target {spec!r}: values must be positive numbers")
    return ticker, metric, values


def build_entries(
    stock_rows: list[SheetRow],
    index_rows: list[SheetRow],
    *,
    review_level: float = DEFAULT_REVIEW_LEVEL,
    targets: dict[str, dict[str, tuple[float, ...]]] | None = None,
) -> tuple[list[WatchlistEntry], int, int]:
    """Build entries: stock-sheet rows in order, then index rows not already present."""
    targets = {t.upper(): v for t, v in (targets or {}).items()}
    entries: list[WatchlistEntry] = []
    seen: set[str] = set()

    for row in stock_rows:
        entry = _entry_from_row(row, review_level, with_bands=True)
        if entry.ticker.upper() in seen:
            raise SeedError(f"stock sheet row {row.line}: duplicate ticker {entry.ticker}")
        seen.add(entry.ticker.upper())
        entries.append(entry)
    from_stock = len(entries)

    for row in index_rows:
        entry = _entry_from_row(row, review_level, with_bands=False)
        if entry.ticker.upper() in seen:
            continue  # the stock sheet's entry (and name) wins (FR-030)
        seen.add(entry.ticker.upper())
        entries.append(entry)
    from_index = len(entries) - from_stock

    unknown = sorted(set(targets) - seen)
    if unknown:
        raise SeedError(f"--target given for ticker(s) not in the sheets: {', '.join(unknown)}")
    if targets:
        entries = [
            _replace(e, target_multiples=targets[e.ticker.upper()]) if e.ticker.upper() in targets else e
            for e in entries
        ]
    return entries, from_stock, from_index


def _replace(entry: WatchlistEntry, **changes) -> WatchlistEntry:
    from dataclasses import replace

    return replace(entry, **changes)


def _entry_from_row(row: SheetRow, review_level: float, *, with_bands: bool) -> WatchlistEntry:
    ticker, entry_type, code_note = wind_to_ticker(row.wind_code)
    review: list[str] = [code_note] if code_note else []
    bands: dict[str, BandSet] = {}

    if with_bands:
        for metric in METRICS:
            values: dict[str, float] = {}
            dual_cells: list[str] = []
            for kind in BAND_MAIN:
                raw = row.bands.get((metric, kind))
                main, alt, note = parse_band_cell(raw)
                if note:
                    review.append(f"{note} in {metric} {kind}")
                if main is not None:
                    values[kind] = main
                if alt is not None:
                    values[f"{kind}_alt"] = alt
                    dual_cells.append(str(raw).strip())
            if not any(k in values for k in BAND_MAIN):
                continue
            bands[metric] = BandSet(**values)
            if dual_cells:
                review.append(f"dual values in {metric} bands: {', '.join(dual_cells)}")
            absent = [k for k in BAND_MAIN if k not in values]
            if absent:
                review.append(f"incomplete {metric} bands (missing {', '.join(absent)})")
            present = [values[k] for k in BAND_MAIN if k in values]
            if any(a >= b for a, b in zip(present, present[1:])):
                review.append(f"{metric} bands out of order (expected opportunity < watch < danger)")
        if not bands:
            review.append("no bands")

    not_meaningful: list[str] = []
    for metric in METRICS:
        value = row.current.get(metric)
        if value is None:
            continue
        if value <= 0:
            not_meaningful.append(metric)
            review.append(f"{metric} not meaningful ({value:.2f})")
        elif value > review_level:
            review.append(f"{metric} above review level {review_level:g} ({value:.2f})")

    return WatchlistEntry(
        ticker=ticker,
        name=row.name,
        type=entry_type,
        wind_code=row.wind_code,
        bands=bands,
        not_meaningful=tuple(not_meaningful),
        review=tuple(review),
    )


# --- TOML writer --------------------------------------------------------------------------


def _toml_str(text: str) -> str:
    # JSON string escapes are valid TOML basic-string escapes; DEL must be escaped too.
    return json.dumps(text, ensure_ascii=False).replace("\x7f", "\\u007f")


def _toml_float(value: float) -> str:
    return repr(float(value))


def to_toml(watchlist: Watchlist, header_lines: list[str]) -> str:
    out: list[str] = [f"# {line}".rstrip() for line in header_lines]
    out += ["", "[settings]", f"review_level = {_toml_float(watchlist.settings.review_level)}"]
    for entry in watchlist.entries:
        out += ["", "[[entry]]", f"ticker = {_toml_str(entry.ticker)}", f"name = {_toml_str(entry.name)}"]
        if entry.wind_code is not None:
            out.append(f"wind_code = {_toml_str(entry.wind_code)}")
        out.append(f"type = {_toml_str(entry.type)}")
        if entry.target_multiples:
            parts = ", ".join(
                f"{m} = [{', '.join(_toml_float(v) for v in vals)}]"
                for m, vals in entry.target_multiples.items()
            )
            out.append(f"target_multiples = {{ {parts} }}")
        if entry.ceilings:
            parts = ", ".join(f"{m} = {_toml_float(v)}" for m, v in entry.ceilings.items())
            out.append(f"ceilings = {{ {parts} }}")
        if entry.not_meaningful:
            out.append(f"not_meaningful = [{', '.join(_toml_str(m) for m in entry.not_meaningful)}]")
        if entry.review:
            out.append(f"review = [{', '.join(_toml_str(r) for r in entry.review)}]")
        if entry.notes is not None:
            out.append(f"notes = {_toml_str(entry.notes)}")
        for metric, band in entry.bands.items():
            out += ["", f"[entry.bands.{metric}]"]
            for name in ("opportunity", "opportunity_alt", "watch", "watch_alt", "danger", "danger_alt"):
                value = getattr(band, name)
                if value is not None:
                    out.append(f"{name} = {_toml_float(value)}")
    return "\n".join(out) + "\n"


def verify_round_trip(text: str, intended: Watchlist) -> None:
    try:
        reread = parse_watchlist(tomllib.loads(text))
    except Exception as exc:  # TOMLDecodeError or WatchlistError
        raise SeedError(f"generated watchlist does not read back: {exc}") from exc
    if reread != intended:
        raise SeedError("generated watchlist does not read back identically; nothing was written")


# --- command flow -------------------------------------------------------------------------


def seed_watchlist(
    stocks: Path,
    indices: Path | None,
    out: Path,
    *,
    replace: bool = False,
    dry_run: bool = False,
    targets: list[str] | None = None,
    review_level: float = DEFAULT_REVIEW_LEVEL,
    now: datetime | None = None,
) -> SeedResult:
    now = now or datetime.now(timezone.utc)
    out = Path(out)
    if out.exists() and not replace and not dry_run:
        raise SeedRefused(
            f"Watchlist already exists at {out}; the seed is a one-time import. "
            "Use --replace to overwrite (a backup is kept)."
        )

    target_map: dict[str, dict[str, tuple[float, ...]]] = {}
    for spec in targets or []:
        ticker, metric, values = parse_target(spec)
        target_map.setdefault(ticker.upper(), {})[metric] = values

    stock_rows = read_sheet(stocks, "stocks")
    index_rows = read_sheet(indices, "indices") if indices else []
    entries, from_stock, from_index = build_entries(
        stock_rows, index_rows, review_level=review_level, targets=target_map
    )
    watchlist = Watchlist(WatchlistSettings(review_level), tuple(entries))

    sources = Path(stocks).name + (f" and {Path(indices).name}" if indices else "")
    header = [
        "Market dashboard watchlist. This is the source of truth; edit by hand.",
        f"Seeded {now.strftime('%Y-%m-%d')} from {sources}.",
        "Review notes are in each entry's `review` list; delete them once handled.",
        "Private: this file is git-ignored. Do not commit it (the repository is public).",
    ]
    text = to_toml(watchlist, header)
    verify_round_trip(text, watchlist)

    result = SeedResult(
        watchlist=watchlist,
        text=text,
        from_stock_sheet=from_stock,
        from_index_sheet=from_index,
        path=out,
        written=False,
        review=[(e.ticker, note) for e in entries for note in e.review],
    )
    if dry_run:
        return result

    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        backup = out.with_name(f"{out.name}.bak-{now.strftime('%Y%m%dT%H%M%SZ')}")
        out.replace(backup)
        result.backup = backup
    temp = out.with_name(out.name + ".tmp")
    temp.write_bytes(text.encode("utf-8"))
    os.replace(temp, out)
    result.written = True
    return result
