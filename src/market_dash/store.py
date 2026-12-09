"""Local SQLite market store (data-model.md "Market store", research.md R1, R6, R7, R10).

Raw values only: "not meaningful" is decided when data is read (valuation.quality.classify).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

SCHEMA_VERSION = "1"
PRICE_COLUMNS: tuple[str, ...] = ("close", "open", "high", "low", "volume")
METRIC_COLUMNS: tuple[str, ...] = ("pe", "pb", "ps")
VALUE_COLUMNS: tuple[str, ...] = PRICE_COLUMNS + METRIC_COLUMNS

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ingest_log (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id              TEXT NOT NULL,
    logged_at           TEXT NOT NULL,
    file_name           TEXT NOT NULL,
    moved_to            TEXT,
    outcome             TEXT NOT NULL CHECK (outcome IN ('accepted', 'rejected', 'skipped')),
    reason              TEXT,
    ticker              TEXT,
    frequency           TEXT CHECK (frequency IS NULL OR frequency IN ('daily', 'weekly')),
    export_date         TEXT,
    export_date_source  TEXT CHECK (export_date_source IS NULL
                                    OR export_date_source IN ('filename', 'ingest_time')),
    metrics_found       TEXT,
    first_date          TEXT,
    last_date           TEXT,
    rows_in_file        INTEGER,
    rows_added          INTEGER,
    rows_changed        INTEGER,
    rows_unchanged      INTEGER,
    missing_counts      TEXT,
    nonpositive_counts  TEXT,
    above_review_counts TEXT,
    ignored_columns     TEXT,
    on_watchlist        INTEGER CHECK (on_watchlist IS NULL OR on_watchlist IN (0, 1))
);

CREATE TABLE IF NOT EXISTS observation (
    ticker      TEXT NOT NULL,
    frequency   TEXT NOT NULL CHECK (frequency IN ('daily', 'weekly')),
    period_key  TEXT NOT NULL,
    obs_date    TEXT NOT NULL,
    close       REAL NOT NULL,
    open        REAL,
    high        REAL,
    low         REAL,
    volume      INTEGER,
    pe          REAL,
    pb          REAL,
    ps          REAL,
    export_date TEXT NOT NULL,
    ingest_id   INTEGER NOT NULL REFERENCES ingest_log (id),
    PRIMARY KEY (ticker, frequency, period_key)
);

CREATE TABLE IF NOT EXISTS series (
    ticker           TEXT NOT NULL,
    frequency        TEXT NOT NULL CHECK (frequency IN ('daily', 'weekly')),
    first_date       TEXT NOT NULL,
    last_date        TEXT NOT NULL,
    row_count        INTEGER NOT NULL,
    metrics_seen     TEXT NOT NULL,
    last_ingested_at TEXT NOT NULL,
    last_export_date TEXT NOT NULL,
    PRIMARY KEY (ticker, frequency)
);
"""

_LOG_COLUMNS: tuple[str, ...] = (
    "run_id",
    "logged_at",
    "file_name",
    "moved_to",
    "outcome",
    "reason",
    "ticker",
    "frequency",
    "export_date",
    "export_date_source",
    "metrics_found",
    "first_date",
    "last_date",
    "rows_in_file",
    "rows_added",
    "rows_changed",
    "rows_unchanged",
    "missing_counts",
    "nonpositive_counts",
    "above_review_counts",
    "ignored_columns",
    "on_watchlist",
)
_JSON_LOG_COLUMNS = ("missing_counts", "nonpositive_counts", "above_review_counts", "ignored_columns")


class StoreError(Exception):
    """The store cannot be used (for example an unknown schema version)."""


@dataclass(frozen=True)
class ObservationIn:
    """One parsed row ready to store. ``values`` holds only the columns the file provides."""

    period_key: str
    obs_date: date
    values: Mapping[str, float | int | None]


@dataclass(frozen=True)
class ExportIn:
    """Everything ``write_export`` needs from one accepted file."""

    ticker: str
    frequency: str
    export_date: date
    provided_columns: frozenset[str]
    rows: Sequence[ObservationIn]


@dataclass(frozen=True)
class IngestCounts:
    log_id: int
    added: int
    changed: int
    unchanged: int


@dataclass(frozen=True)
class SeriesInfo:
    ticker: str
    frequency: str
    first_date: date
    last_date: date
    row_count: int
    metrics_seen: tuple[str, ...]
    last_ingested_at: str
    last_export_date: date


@dataclass(frozen=True)
class IngestRecord:
    id: int
    run_id: str
    logged_at: str
    file_name: str
    moved_to: str | None
    outcome: str
    reason: str | None
    ticker: str | None
    frequency: str | None
    export_date: str | None
    export_date_source: str | None
    metrics_found: tuple[str, ...]
    first_date: str | None
    last_date: str | None
    rows_in_file: int | None
    rows_added: int | None
    rows_changed: int | None
    rows_unchanged: int | None
    missing_counts: dict[str, int] = field(default_factory=dict)
    nonpositive_counts: dict[str, int] = field(default_factory=dict)
    above_review_counts: dict[str, int] = field(default_factory=dict)
    ignored_columns: list[str] = field(default_factory=list)
    on_watchlist: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        data = {name: getattr(self, name) for name in self.__dataclass_fields__}
        data["metrics_found"] = list(self.metrics_found)
        return data


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def open_store(path: Path) -> Store:
    """Open (creating if needed) the store at ``path``."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None)  # explicit transactions only
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        conn.executescript(_SCHEMA)
        row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        if row is None:
            conn.execute("INSERT INTO meta (key, value) VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
        elif row["value"] != SCHEMA_VERSION:
            raise StoreError(
                f"store {path} has schema version {row['value']}; this program expects {SCHEMA_VERSION}"
            )
    except Exception:
        conn.close()
        raise
    return Store(conn, path)


class Store:
    def __init__(self, conn: sqlite3.Connection, path: Path):
        self._conn = conn
        self.path = path

    # -- lifecycle ---------------------------------------------------------------------------

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- writing -----------------------------------------------------------------------------

    def log_file(self, record: Mapping[str, Any]) -> int:
        """Append an ingest-log row outside any data transaction (rejected/skipped files)."""
        return self._insert_log(record)

    def set_moved_to(self, log_id: int, moved_to: str | None) -> None:
        self._conn.execute("UPDATE ingest_log SET moved_to = ? WHERE id = ?", (moved_to, log_id))

    def write_export(self, export: ExportIn, log_record: Mapping[str, Any]) -> IngestCounts:
        """Store one accepted file and its log row in a single transaction (FR-003).

        Conflict rules (data-model.md ``observation``; research.md R6):
        - new period_key -> insert (added)
        - stored, incoming export date on or after the stored one -> update only the columns
          the file provides plus obs_date/export_date/ingest_id, if anything differs (changed)
        - otherwise, including an older export -> untouched (unchanged)
        """
        conn = self._conn
        provided = [c for c in VALUE_COLUMNS if c in export.provided_columns]
        if "close" not in provided:
            raise ValueError("an export must provide the close price")
        incoming_export = export.export_date.isoformat()

        conn.execute("BEGIN IMMEDIATE")
        try:
            log_id = self._insert_log(log_record)
            existing = {
                row["period_key"]: row
                for row in conn.execute(
                    "SELECT * FROM observation WHERE ticker = ? AND frequency = ?",
                    (export.ticker, export.frequency),
                )
            }
            added = changed = unchanged = 0
            inserts: list[tuple[Any, ...]] = []
            updates: list[tuple[Any, ...]] = []
            for obs in export.rows:
                obs_date = obs.obs_date.isoformat()
                stored = existing.get(obs.period_key)
                if stored is None:
                    full = {c: obs.values.get(c) for c in VALUE_COLUMNS}
                    inserts.append(
                        (export.ticker, export.frequency, obs.period_key, obs_date)
                        + tuple(full[c] for c in VALUE_COLUMNS)
                        + (incoming_export, log_id)
                    )
                    added += 1
                    continue
                if incoming_export < stored["export_date"]:
                    unchanged += 1
                    continue
                differs = stored["obs_date"] != obs_date or any(
                    stored[c] != obs.values.get(c) for c in provided
                )
                if not differs:
                    unchanged += 1
                    continue
                updates.append(
                    (obs_date,)
                    + tuple(obs.values.get(c) for c in provided)
                    + (incoming_export, log_id, export.ticker, export.frequency, obs.period_key)
                )
                changed += 1

            if inserts:
                placeholders = ", ".join("?" * (6 + len(VALUE_COLUMNS)))
                conn.executemany(
                    "INSERT INTO observation (ticker, frequency, period_key, obs_date, "
                    + ", ".join(VALUE_COLUMNS)
                    + f", export_date, ingest_id) VALUES ({placeholders})",
                    inserts,
                )
            if updates:
                assignments = ", ".join(f"{c} = ?" for c in ("obs_date", *provided))
                conn.executemany(
                    f"UPDATE observation SET {assignments}, export_date = ?, ingest_id = ? "
                    "WHERE ticker = ? AND frequency = ? AND period_key = ?",
                    updates,
                )
            conn.execute(
                "UPDATE ingest_log SET rows_added = ?, rows_changed = ?, rows_unchanged = ? WHERE id = ?",
                (added, changed, unchanged, log_id),
            )
            self._refresh_series(export, log_record.get("logged_at") or utc_now())
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        return IngestCounts(log_id, added, changed, unchanged)

    def _refresh_series(self, export: ExportIn, ingested_at: str) -> None:
        conn = self._conn
        stats = conn.execute(
            "SELECT MIN(obs_date) AS first_date, MAX(obs_date) AS last_date, COUNT(*) AS n, "
            "MAX(export_date) AS last_export FROM observation WHERE ticker = ? AND frequency = ?",
            (export.ticker, export.frequency),
        ).fetchone()
        previous = conn.execute(
            "SELECT metrics_seen FROM series WHERE ticker = ? AND frequency = ?",
            (export.ticker, export.frequency),
        ).fetchone()
        seen = set(previous["metrics_seen"].split(",")) if previous and previous["metrics_seen"] else set()
        seen |= {m for m in METRIC_COLUMNS if m in export.provided_columns}
        metrics_seen = ",".join(sorted(seen))
        conn.execute(
            "INSERT INTO series (ticker, frequency, first_date, last_date, row_count, metrics_seen, "
            "last_ingested_at, last_export_date) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (ticker, frequency) DO UPDATE SET first_date = excluded.first_date, "
            "last_date = excluded.last_date, row_count = excluded.row_count, "
            "metrics_seen = excluded.metrics_seen, last_ingested_at = excluded.last_ingested_at, "
            "last_export_date = excluded.last_export_date",
            (
                export.ticker,
                export.frequency,
                stats["first_date"],
                stats["last_date"],
                stats["n"],
                metrics_seen,
                ingested_at,
                stats["last_export"],
            ),
        )

    def _insert_log(self, record: Mapping[str, Any]) -> int:
        unknown = set(record) - set(_LOG_COLUMNS)
        if unknown:
            raise ValueError(f"unknown ingest_log field(s): {sorted(unknown)}")
        values = []
        for column in _LOG_COLUMNS:
            value = record.get(column)
            if column in _JSON_LOG_COLUMNS and value is not None:
                value = json.dumps(value, ensure_ascii=False, sort_keys=isinstance(value, Mapping))
            elif column == "metrics_found" and value is not None and not isinstance(value, str):
                value = ",".join(value)
            elif column == "on_watchlist" and value is not None:
                value = int(bool(value))
            values.append(value)
        cursor = self._conn.execute(
            f"INSERT INTO ingest_log ({', '.join(_LOG_COLUMNS)}) "
            f"VALUES ({', '.join('?' * len(_LOG_COLUMNS))})",
            values,
        )
        return int(cursor.lastrowid)

    # -- reading -----------------------------------------------------------------------------

    def series(self) -> list[SeriesInfo]:
        rows = self._conn.execute("SELECT * FROM series ORDER BY ticker, frequency").fetchall()
        return [_series_info(row) for row in rows]

    def series_info(self, ticker: str, frequency: str) -> SeriesInfo | None:
        row = self._conn.execute(
            "SELECT * FROM series WHERE ticker = ? AND frequency = ?", (ticker, frequency)
        ).fetchone()
        return _series_info(row) if row else None

    def load_series(
        self,
        ticker: str,
        frequency: str,
        start: date | None = None,
        end: date | None = None,
    ) -> pd.DataFrame:
        """All stored observations for one series, ascending by date (contracts/store-api.md)."""
        sql = "SELECT obs_date, " + ", ".join(VALUE_COLUMNS) + " FROM observation WHERE ticker = ? AND frequency = ?"
        params: list[Any] = [ticker, frequency]
        if start is not None:
            sql += " AND obs_date >= ?"
            params.append(start.isoformat())
        if end is not None:
            sql += " AND obs_date <= ?"
            params.append(end.isoformat())
        sql += " ORDER BY obs_date"
        rows = self._conn.execute(sql, params).fetchall()

        index = pd.DatetimeIndex(
            pd.to_datetime([row["obs_date"] for row in rows], format="%Y-%m-%d"), name="obs_date"
        ).astype("datetime64[ns]")
        data: dict[str, Any] = {}
        for column in VALUE_COLUMNS:
            values = [row[column] for row in rows]
            if column == "volume":
                data[column] = pd.array(values, dtype="Int64")
            else:
                data[column] = pd.array(
                    [float("nan") if v is None else float(v) for v in values], dtype="float64"
                )
        return pd.DataFrame(data, index=index)

    def ingest_log(
        self,
        last: int = 20,
        *,
        rejected_only: bool = False,
        ticker: str | None = None,
        run_id: str | None = None,
    ) -> list[IngestRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if rejected_only:
            clauses.append("outcome = 'rejected'")
        if ticker:
            clauses.append("UPPER(ticker) = UPPER(?)")
            params.append(ticker)
        if run_id:
            clauses.append("run_id = ?")
            params.append(run_id)
        sql = "SELECT * FROM ingest_log"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(int(last))
        return [_ingest_record(row) for row in self._conn.execute(sql, params)]

    def observation_count(self) -> int:
        return int(self._conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0])

    def raw_observations(self, ticker: str, frequency: str) -> list[dict[str, Any]]:
        """Every stored column, for tests and diagnostics."""
        return [
            dict(row)
            for row in self._conn.execute(
                "SELECT * FROM observation WHERE ticker = ? AND frequency = ? ORDER BY period_key",
                (ticker, frequency),
            )
        ]


def _series_info(row: sqlite3.Row) -> SeriesInfo:
    return SeriesInfo(
        ticker=row["ticker"],
        frequency=row["frequency"],
        first_date=date.fromisoformat(row["first_date"]),
        last_date=date.fromisoformat(row["last_date"]),
        row_count=row["row_count"],
        metrics_seen=tuple(m for m in row["metrics_seen"].split(",") if m),
        last_ingested_at=row["last_ingested_at"],
        last_export_date=date.fromisoformat(row["last_export_date"]),
    )


def _ingest_record(row: sqlite3.Row) -> IngestRecord:
    data = dict(row)
    for column in _JSON_LOG_COLUMNS:
        default: Any = [] if column == "ignored_columns" else {}
        data[column] = json.loads(data[column]) if data[column] else default
    data["metrics_found"] = tuple(m for m in (data["metrics_found"] or "").split(",") if m)
    if data["on_watchlist"] is not None:
        data["on_watchlist"] = bool(data["on_watchlist"])
    return IngestRecord(**data)


def iter_value_columns(columns: Iterable[str]) -> list[str]:
    """Order a set of column names the way the store lists them."""
    wanted = set(columns)
    return [c for c in VALUE_COLUMNS if c in wanted]
