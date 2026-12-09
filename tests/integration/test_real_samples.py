"""Checks against the owner's real exports in the git-ignored sample_data/ folder.

Each test skips (naming the missing file) when the sample is absent, e.g. on a fresh clone.
Only counts and ticker symbols appear here; every band value is read from the sheet at test time,
so no licensed or private value is written into the repository (constitution IV, FR-036).
"""

import shutil
from datetime import date

import pytest
from openpyxl import load_workbook

from market_dash.config import load_settings
from market_dash.ingest.runner import run_ingest
from market_dash.store import open_store
from market_dash.watchlist.model import load_watchlist
from market_dash.watchlist.seed import seed_watchlist
from market_dash.watchlist.wind_sheet import (
    BAND_KINDS,
    CODE,
    METRIC_LABEL,
    normalise_header,
    parse_band_cell,
    wind_to_ticker,
)

EXPORTS = {
    "The Walt Disney Company_Chart_11_30_2026.csv": ("DIS", "weekly", 260),
    "The Walt Disney Company_Chart_11_30_2026 (1).csv": ("DIS", "daily", 1254),
    "Netflix, Inc._Chart_11_30_2026.csv": ("NFLX", "daily", 1248),
    "Microsoft Corporation_Chart_11_30_2026.csv": ("MSFT", "weekly", 261),
}
STOCK_SHEET = "20251122——美股核心资产的具体情况.xlsx"
INDEX_SHEET = "20251122——美国宽基指数情况.xlsx"


@pytest.fixture
def settings(project_home, no_network):
    return load_settings()


def test_real_exports_ingest(settings, require_sample):
    paths = {name: require_sample(name) for name in EXPORTS}
    settings.inbox.mkdir(parents=True)
    for name, path in paths.items():
        shutil.copy(path, settings.inbox / name)

    result = run_ingest(settings, today=date.today())
    assert result.rejected == 0 and result.accepted == 4, [f.reason for f in result.files]

    with open_store(settings.store) as store:
        counts = {(s.ticker, s.frequency): s.row_count for s in store.series()}
        for ticker, frequency, rows in EXPORTS.values():
            assert counts[(ticker, frequency)] == rows
            df = store.load_series(ticker, frequency)
            assert df.index.is_monotonic_increasing
            assert df["close"].notna().all()

    # a second drop of the same files changes nothing (SC-003)
    for name, path in paths.items():
        shutil.copy(path, settings.inbox / name)
    again = run_ingest(settings, today=date.today())
    assert all((f.rows_added, f.rows_changed) == (0, 0) for f in again.files)


@pytest.fixture
def seeded(tmp_path, require_sample):
    stocks, indices = require_sample(STOCK_SHEET), require_sample(INDEX_SHEET)
    result = seed_watchlist(stocks, indices, tmp_path / "watchlist.toml")
    return result, stocks


def test_real_seed_counts_and_review(seeded):
    result, _ = seeded
    wl = load_watchlist(result.path)
    assert wl == result.watchlist
    assert len(wl.entries) == 39
    assert (result.from_stock_sheet, result.from_index_sheet) == (36, 3)
    assert wl.band_set_count == 37
    assert result.band_sets_by_metric == {"pe": 21, "pb": 8, "ps": 8}
    assert {ticker for ticker, _ in result.review} == {"CEG", "INTC", "MCD", "RACE", "TSLA"}
    marked = {e.ticker: e.not_meaningful for e in wl.entries if e.not_meaningful}
    assert marked == {"MCD": ("pb",)}


def test_real_seed_band_values_match_sheet(seeded):
    result, stocks = seeded
    wl = result.watchlist
    workbook = load_workbook(stocks, read_only=True, data_only=True)
    try:
        rows = list(workbook.worksheets[0].iter_rows(values_only=True))
    finally:
        workbook.close()
    header = {normalise_header(h): i for i, h in enumerate(rows[0]) if h is not None}

    def cell(row, key):
        i = header[key]
        return row[i] if i < len(row) else None  # read-only mode trims trailing empty cells

    checked = 0
    for row in rows[1:]:
        code = cell(row, CODE)
        if not code:
            continue
        entry = wl.get(wind_to_ticker(str(code))[0])
        assert entry is not None, code
        for metric, label in METRIC_LABEL.items():
            for kind, kind_label in BAND_KINDS.items():
                main, alt, _ = parse_band_cell(cell(row, f"{kind_label}({label})"))
                band = entry.bands.get(metric)
                if main is None:
                    assert band is None or getattr(band, kind) is None
                    continue
                assert getattr(band, kind) == main
                assert getattr(band, f"{kind}_alt") == alt
                checked += 1
    assert checked > 0
