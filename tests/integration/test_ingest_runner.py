"""Runner integration tests: inbox -> store -> moves -> log (US1, US2, US3)."""

import shutil
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from market_dash.config import load_settings
from market_dash.ingest import runner as runner_mod
from market_dash.ingest.runner import run_ingest
from market_dash.store import open_store

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "ciq"
TODAY = date(2026, 12, 7)
NOW = datetime(2026, 12, 7, 23, 10, 4, tzinfo=timezone.utc)

GOOD = [
    "Zeta Corp_Chart_11_30_2026.csv",
    "Zeta Corp_Chart_11_30_2026 (1).csv",
    "Quux Inc_Chart_11_27_2026.csv",
    "Pe Only Co_Chart_11_17_2026.csv",
]


@pytest.fixture
def settings(project_home, no_network):
    return load_settings()


def drop(settings, sub: str, *names: str) -> None:
    settings.inbox.mkdir(parents=True, exist_ok=True)
    for name in names:
        shutil.copy(FIX / sub / name, settings.inbox / name)


def ingest(settings, **kw):
    return run_ingest(settings, now=kw.pop("now", NOW), today=kw.pop("today", TODAY), **kw)


def by_name(result):
    return {f.file_name: f for f in result.files}


# --- US1: happy path ------------------------------------------------------------------------


def test_first_ingest_stores_moves_and_logs(settings):
    drop(settings, "good", *GOOD)
    result = ingest(settings)

    assert result.accepted == 4 and result.rejected == 0 and result.skipped == 0
    assert list(settings.inbox.iterdir()) == []
    assert sorted(p.name for p in settings.processed.iterdir()) == sorted(GOOD)

    with open_store(settings.store) as store:
        series = {(s.ticker, s.frequency): s for s in store.series()}
        assert set(series) == {("ZZZ", "daily"), ("ZZZ", "weekly"), ("QQQX", "weekly"), ("PEO", "weekly")}
        assert series[("ZZZ", "daily")].row_count == 30
        assert series[("ZZZ", "weekly")].row_count == 12
        assert series[("QQQX", "weekly")].row_count == 10
        assert series[("PEO", "weekly")].metrics_seen == ("pe",)
        assert series[("ZZZ", "daily")].last_date == date(2026, 11, 27)
        assert series[("ZZZ", "daily")].last_export_date == date(2026, 11, 30)

        df = store.load_series("ZZZ", "daily")
        last = df.iloc[-1]
        assert df.index[-1] == datetime(2026, 11, 27)
        assert (last["close"], last["pb"], last["pe"], last["ps"]) == (114.5, 2.29, 22.9, 3.58)

        log = store.ingest_log()
        assert len(log) == 4 and {r.outcome for r in log} == {"accepted"}
        assert {r.run_id for r in log} == {result.run_id}
        rec = next(r for r in log if r.file_name == GOOD[0])
        assert rec.moved_to == GOOD[0]
        assert rec.metrics_found == ("pb", "pe", "ps")
        assert rec.rows_added == 30 and rec.export_date_source == "filename"


def test_pe_only_file_reports_not_provided(settings):
    drop(settings, "good", "Pe Only Co_Chart_11_17_2026.csv")
    f = ingest(settings).files[0]
    assert f.metrics_found == ("pe",) and f.metrics_not_provided == ("pb", "ps")


def test_on_watchlist_flag_and_unavailable_warning(settings):
    drop(settings, "good", GOOD[0], GOOD[2])
    result = ingest(settings)
    assert result.watchlist_warning and "not found" in result.watchlist_warning
    assert all(f.on_watchlist is None for f in result.files)

    settings.watchlist.parent.mkdir(parents=True, exist_ok=True)
    settings.watchlist.write_text(
        '[settings]\nreview_level = 50.0\n[[entry]]\nticker = "zzz"\nname = "Z"\ntype = "stock"\n',
        encoding="utf-8",
    )
    drop(settings, "good", GOOD[0], GOOD[2])
    result = ingest(settings)
    assert result.watchlist_warning is None and result.review_level == 50.0
    flags = {f.ticker: f.on_watchlist for f in result.files}
    assert flags == {"ZZZ": True, "QQQX": False}


def test_invalid_watchlist_warns_but_ingests(settings):
    settings.watchlist.parent.mkdir(parents=True, exist_ok=True)
    settings.watchlist.write_text('[[entry]]\nticker = "A"\n', encoding="utf-8")
    drop(settings, "good", GOOD[0])
    result = ingest(settings)
    assert "error(s)" in result.watchlist_warning
    assert result.accepted == 1


# --- US2: rejections, warnings, skips --------------------------------------------------------


def test_rejected_file_moved_logged_and_not_stored(settings):
    drop(settings, "broken", "broken_e07_bad_date.csv", "broken_e05_two_tickers.csv")
    result = ingest(settings)
    assert result.rejected == 2
    assert sorted(p.name for p in settings.rejected.iterdir()) == [
        "broken_e05_two_tickers.csv",
        "broken_e07_bad_date.csv",
    ]
    with open_store(settings.store) as store:
        assert store.observation_count() == 0
        rejected = store.ingest_log(rejected_only=True)
        reasons = {r.file_name: r.reason for r in rejected}
        assert reasons["broken_e07_bad_date.csv"] == 'row 4, column "Pricing Date": invalid date "13/45/2026"'
        assert {r.file_name: r.ticker for r in rejected}["broken_e05_two_tickers.csv"] is None
        assert all(r.moved_to for r in rejected)


def test_every_broken_fixture_rejected_with_no_rows(settings):
    names = sorted(p.name for p in (FIX / "broken").iterdir())
    drop(settings, "broken", *names)
    result = ingest(settings)
    assert result.rejected == len(names) and result.accepted == 0
    with open_store(settings.store) as store:
        assert store.observation_count() == 0


def test_all_or_nothing_when_store_fails(settings, monkeypatch):
    drop(settings, "good", GOOD[0])
    from market_dash import store as store_mod

    original = store_mod.Store.write_export

    def failing(self, export, log_record):
        rows = list(export.rows)
        broken = type(export)(export.ticker, export.frequency, export.export_date,
                              export.provided_columns, rows[:10] + [None])  # fails mid-way
        return original(self, broken, log_record)

    monkeypatch.setattr(store_mod.Store, "write_export", failing)
    with pytest.raises(AttributeError):
        ingest(settings)
    with open_store(settings.store) as store:
        assert store.observation_count() == 0
        assert store.ingest_log() == []
    assert (settings.inbox / GOOD[0]).exists()  # not moved


def test_warning_files_accepted_with_counts(settings):
    drop(settings, "warn", "warn_missing_tokens.csv", "warn_nonpositive.csv",
         "warn_above_review.csv", "warn_ignored_columns.csv")
    result = ingest(settings)
    assert result.accepted == 4
    with open_store(settings.store) as store:
        log = {r.file_name: r for r in store.ingest_log()}
        assert log["warn_missing_tokens.csv"].missing_counts == {"pb": 1, "pe": 3, "ps": 1}
        assert log["warn_nonpositive.csv"].nonpositive_counts == {"pe": 2}
        assert log["warn_above_review.csv"].above_review_counts == {"pe": 2}
        assert log["warn_ignored_columns.csv"].ignored_columns == [
            "WRN | EV/ EBITDA (LTM)(x)", "Analyst Notes"
        ]
        # all four files are WRN daily with the same dates and the same (ingest-time) export
        # date, so the last file in name order (warn_nonpositive) holds the stored values
        pes = [r["pe"] for r in store.raw_observations("WRN", "daily")]
        assert -15.2 in pes and 0.0 in pes  # zero/negative stored as given


def test_missing_tokens_stored_as_null(settings):
    drop(settings, "warn", "warn_missing_tokens.csv")
    ingest(settings)
    with open_store(settings.store) as store:
        pes = [r["pe"] for r in store.raw_observations("WRN", "daily")]
    assert pes.count(None) == 3  # blank, NM, NA -> missing, never zero


def test_non_csv_skipped_and_left_in_place(settings):
    drop(settings, "skip", "notes.crdownload", "sheet.xlsx")
    result = ingest(settings)
    assert result.skipped == 2
    assert sorted(p.name for p in settings.inbox.iterdir()) == ["notes.crdownload", "sheet.xlsx"]
    with open_store(settings.store) as store:
        assert {r.outcome for r in store.ingest_log()} == {"skipped"}


def test_uppercase_csv_extension_processed(settings):
    settings.inbox.mkdir(parents=True)
    shutil.copy(FIX / "good" / GOOD[2], settings.inbox / "QUUX_Chart_11_27_2026.CSV")
    assert ingest(settings).accepted == 1


# --- US3: re-drops, overlaps, partial weeks, collisions ----------------------------------------


def counts(f):
    return (f.rows_added, f.rows_changed, f.rows_unchanged)


def test_redrop_changes_nothing(settings):
    drop(settings, "good", GOOD[0])
    ingest(settings)
    with open_store(settings.store) as store:
        before = store.raw_observations("ZZZ", "daily")

    drop(settings, "good", GOOD[0])
    f = ingest(settings).files[0]
    assert counts(f) == (0, 0, 30)
    with open_store(settings.store) as store:
        assert store.raw_observations("ZZZ", "daily") == before  # incl. export_date, ingest_id
    assert sorted(p.name for p in settings.processed.iterdir()) == [
        "Zeta Corp_Chart_11_30_2026 (2).csv",
        "Zeta Corp_Chart_11_30_2026.csv",
    ]


def test_newer_export_adds_and_restates(settings):
    drop(settings, "good", GOOD[0])
    ingest(settings)
    drop(settings, "refresh", "Zeta Corp_Chart_12_04_2026.csv")
    f = ingest(settings).files[0]
    assert counts(f) == (3, 2, 28)
    with open_store(settings.store) as store:
        df = store.load_series("ZZZ", "daily")
        assert len(df) == 33
        assert df.loc["2026-11-24", "pb"] == pytest.approx(2.26 + 0.5)
        info = store.series_info("ZZZ", "daily")
        assert info.last_date == date(2026, 12, 2) and info.last_export_date == date(2026, 12, 4)


def test_older_export_never_overwrites(settings):
    drop(settings, "good", GOOD[0])
    ingest(settings)
    with open_store(settings.store) as store:
        before = {r["period_key"]: r for r in store.raw_observations("ZZZ", "daily")}

    drop(settings, "refresh", "Zeta Corp_Chart_11_20_2026.csv")
    f = ingest(settings).files[0]
    assert counts(f) == (2, 0, 10)
    with open_store(settings.store) as store:
        after = {r["period_key"]: r for r in store.raw_observations("ZZZ", "daily")}
    assert set(after) - set(before) == {"2026-10-15", "2026-10-16"}
    assert all(after[k] == before[k] for k in before)


def test_partial_export_leaves_other_columns(settings):
    drop(settings, "good", GOOD[0])
    ingest(settings)
    drop(settings, "refresh", "Zeta Pe_Chart_12_05_2026.csv")
    f = ingest(settings).files[0]
    assert counts(f) == (0, 0, 30)
    with open_store(settings.store) as store:
        df = store.load_series("ZZZ", "daily")
        assert df["pb"].notna().all() and df["ps"].notna().all() and df["open"].notna().all()


def test_nm_in_newer_export_sets_missing(settings):
    drop(settings, "good", GOOD[0])
    ingest(settings)
    drop(settings, "refresh", "Zeta Corp_Chart_12_06_2026.csv")
    f = ingest(settings).files[0]
    assert counts(f) == (0, 1, 29)
    with open_store(settings.store) as store:
        df = store.load_series("ZZZ", "daily")
        assert df["pe"].isna().sum() == 1 and df["pb"].notna().all()


def test_partial_week_replaced_by_full_week(settings):
    drop(settings, "refresh", "Week Co_Chart_11_30_2026.csv")
    ingest(settings)
    drop(settings, "refresh", "Week Co_Chart_12_04_2026.csv")
    f = ingest(settings).files[0]
    assert counts(f) == (0, 1, 3)
    with open_store(settings.store) as store:
        rows = {r["period_key"]: r for r in store.raw_observations("WKC", "weekly")}
        assert len(rows) == 4
        assert rows["2026-W49"]["obs_date"] == "2026-12-04"
        assert rows["2026-W49"]["close"] == 55.5


def test_older_partial_week_does_not_replace_newer(settings):
    drop(settings, "refresh", "Week Co_Chart_12_04_2026.csv")
    ingest(settings)
    drop(settings, "refresh", "Week Co_Chart_11_30_2026.csv")
    ingest(settings)
    with open_store(settings.store) as store:
        rows = {r["period_key"]: r for r in store.raw_observations("WKC", "weekly")}
        assert rows["2026-W49"]["obs_date"] == "2026-12-04"


def test_failed_move_recovers_on_next_run(settings, monkeypatch):
    drop(settings, "good", GOOD[0])
    real_move = runner_mod.move_file
    calls = {"n": 0}

    def flaky(source, folder):
        calls["n"] += 1
        if calls["n"] == 1:
            raise PermissionError("file is open in another program")
        return real_move(source, folder)

    monkeypatch.setattr(runner_mod, "move_file", flaky)
    first = ingest(settings).files[0]
    assert first.move_error and first.moved_to is None
    assert (settings.inbox / GOOD[0]).exists()

    second = ingest(settings).files[0]
    assert counts(second) == (0, 0, 30)
    assert second.moved_to == GOOD[0]
    assert list(settings.inbox.iterdir()) == []
