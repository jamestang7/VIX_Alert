import sqlite3
from datetime import date

import pandas as pd
import pytest

from market_dash.store import (
    SCHEMA_VERSION,
    ExportIn,
    ObservationIn,
    StoreError,
    open_store,
)


def export(rows, *, export_date=date(2026, 11, 30), columns=("close", "pe"), ticker="ZZZ"):
    return ExportIn(
        ticker=ticker,
        frequency="daily",
        export_date=export_date,
        provided_columns=frozenset(columns),
        rows=[
            ObservationIn(period_key=d.isoformat(), obs_date=d, values=v) for d, v in rows
        ],
    )


LOG = {"run_id": "r1", "logged_at": "2026-12-07T00:00:00Z", "file_name": "f.csv", "outcome": "accepted"}


def test_schema_created_and_reopened(tmp_path):
    path = tmp_path / "sub" / "market.db"
    with open_store(path) as store:
        assert store.observation_count() == 0
    with open_store(path) as store:  # reopening an existing store works
        assert store.series() == []
    conn = sqlite3.connect(path)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"meta", "observation", "series", "ingest_log"} <= tables
    assert conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == SCHEMA_VERSION
    conn.close()


def test_unknown_schema_version_refused(tmp_path):
    path = tmp_path / "market.db"
    open_store(path).close()
    conn = sqlite3.connect(path)
    conn.execute("UPDATE meta SET value='99' WHERE key='schema_version'")
    conn.commit()
    conn.close()
    with pytest.raises(StoreError, match="schema version 99"):
        open_store(path)


def test_constraints(tmp_path):
    with open_store(tmp_path / "m.db") as store:
        with pytest.raises(sqlite3.IntegrityError):
            store.log_file({**LOG, "outcome": "maybe"})
        with pytest.raises(sqlite3.IntegrityError):
            store._conn.execute(
                "INSERT INTO observation (ticker, frequency, period_key, obs_date, close, export_date, ingest_id)"
                " VALUES ('A', 'monthly', 'k', '2026-01-01', 1.0, '2026-01-01', 1)"
            )
        with pytest.raises(sqlite3.IntegrityError):  # close is NOT NULL
            store._conn.execute(
                "INSERT INTO observation (ticker, frequency, period_key, obs_date, close, export_date, ingest_id)"
                " VALUES ('A', 'daily', 'k', '2026-01-01', NULL, '2026-01-01', 1)"
            )


def test_write_and_load_series_dtypes(tmp_path):
    rows = [
        (date(2026, 11, 26), {"close": 10.0, "pe": 20.5, "volume": 1200}),
        (date(2026, 11, 27), {"close": 11.0, "pe": None, "volume": None}),
    ]
    with open_store(tmp_path / "m.db") as store:
        counts = store.write_export(export(rows, columns=("close", "pe", "volume")), LOG)
        assert (counts.added, counts.changed, counts.unchanged) == (2, 0, 0)
        df = store.load_series("ZZZ", "daily")
        assert list(df.columns) == ["close", "open", "high", "low", "volume", "pe", "pb", "ps"]
        assert str(df.index.dtype) == "datetime64[ns]"
        assert df.index.name == "obs_date"
        assert str(df["close"].dtype) == "float64"
        assert str(df["volume"].dtype) == "Int64"
        assert df["volume"].iloc[0] == 1200 and pd.isna(df["volume"].iloc[1])
        assert pd.isna(df["pe"].iloc[1]) and pd.isna(df["pb"].iloc[0])
        assert df.index.is_monotonic_increasing
        part = store.load_series("ZZZ", "daily", start=date(2026, 11, 27))
        assert len(part) == 1
        info = store.series_info("ZZZ", "daily")
        assert info.row_count == 2 and info.metrics_seen == ("pe",)
        assert info.first_date == date(2026, 11, 26) and info.last_date == date(2026, 11, 27)
        log = store.ingest_log()
        assert log[0].rows_added == 2 and log[0].outcome == "accepted"


def test_empty_series_frame(tmp_path):
    with open_store(tmp_path / "m.db") as store:
        df = store.load_series("NONE", "daily")
        assert df.empty and list(df.columns)[0] == "close"


def test_failed_write_rolls_back(tmp_path):
    rows = [(date(2026, 11, 26), {"close": 10.0, "pe": 1.0})]
    with open_store(tmp_path / "m.db") as store:
        with pytest.raises(ValueError):
            store.write_export(export(rows), {**LOG, "bogus": 1})
        assert store.observation_count() == 0
        assert store.ingest_log() == []
