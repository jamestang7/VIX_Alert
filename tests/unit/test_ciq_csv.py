from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from market_dash.ingest.ciq_csv import (
    LABEL_PATTERN,
    ParsedExport,
    Rejection,
    clean_label,
    export_date_from_name,
    parse_export,
    period_key,
)

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "ciq"
TODAY = date(2026, 12, 7)
NOW = datetime(2026, 12, 7, 23, 0, tzinfo=timezone.utc)


def parse(sub: str, name: str, review_level: float = 200.0):
    return parse_export(FIX / sub / name, today=TODAY, ingest_time=NOW, review_level=review_level)


def ok(sub: str, name: str, **kw) -> ParsedExport:
    result = parse(sub, name, **kw)
    assert isinstance(result, ParsedExport), result
    return result


# --- happy path (US1) ---------------------------------------------------------------------


def test_daily_full_layout():
    p = ok("good", "Zeta Corp_Chart_11_30_2026.csv")
    assert (p.ticker, p.frequency) == ("ZZZ", "daily")
    assert p.metrics_found == ("pb", "pe", "ps")
    assert p.columns == {"close", "open", "high", "low", "volume", "pb", "pe", "ps"}
    assert len(p.rows) == 30
    assert p.first_date == date(2026, 10, 19) and p.last_date == date(2026, 11, 27)
    last = p.rows[-1]
    assert last.period_key == "2026-11-27"
    assert last.values["close"] == 114.5
    assert last.values["pb"] == 2.29 and last.values["pe"] == 22.9 and last.values["ps"] == 3.58
    assert last.values["volume"] == 1_000_000 + 29 * 12_345  # thousands separators removed
    assert p.export_date == date(2026, 11, 30) and p.export_date_source == "filename"
    assert p.ignored_columns == ()


def test_ascending_order_from_newest_first_file():
    p = ok("good", "Zeta Corp_Chart_11_30_2026.csv")
    dates = [r.obs_date for r in p.rows]
    assert dates == sorted(dates)


def test_weekly_with_suffix_and_iso_week_keys():
    p = ok("good", "Zeta Corp_Chart_11_30_2026 (1).csv")
    assert (p.ticker, p.frequency) == ("ZZZ", "weekly")
    assert p.export_date == date(2026, 11, 30)
    assert p.rows[-1].period_key == "2026-W48"


def test_volume_before_multiples_and_whole_numbers():
    p = ok("good", "Quux Inc_Chart_11_27_2026.csv")
    assert p.ticker == "QQQX"
    first = p.rows[0]
    assert first.values["open"] == 300.0  # written as "300"
    assert first.values["volume"] == 12_345_678


def test_pe_only_share_price_label():
    p = ok("good", "Pe Only Co_Chart_11_17_2026.csv")
    assert p.metrics_found == ("pe",)
    assert p.metrics_not_provided == ("pb", "ps")
    assert p.columns == {"close", "volume", "pe"}
    assert p.rows[-1].obs_date == date(2026, 11, 17)  # partial week kept as exported
    assert p.rows[-1].period_key == "2026-W47"


def test_ticker_from_labels_not_file_name(tmp_path):
    src = FIX / "good" / "Quux Inc_Chart_11_27_2026.csv"
    renamed = tmp_path / "Totally Different_Chart_11_27_2026.csv"
    renamed.write_bytes(src.read_bytes())
    p = parse_export(renamed, today=TODAY, ingest_time=NOW, review_level=200)
    assert p.ticker == "QQQX"


def test_export_date_falls_back_to_ingest_time():
    p = ok("warn", "renamed export.csv")
    assert p.export_date == NOW.date() and p.export_date_source == "ingest_time"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Netflix, Inc._Chart_11_30_2026.csv", date(2026, 11, 30)),
        ("The Walt Disney Company_Chart_11_30_2026 (1).csv", date(2026, 11, 30)),
        ("X_Chart_13_45_2026.csv", None),
        ("X_Chart_11_30_2026.txt", None),
        ("export.csv", None),
    ],
)
def test_export_date_from_name(name, expected):
    assert export_date_from_name(name) == expected


@pytest.mark.parametrize(
    ("label", "field", "freq", "unit"),
    [
        ("MSFT | Share Price - Close (Weekly)($)", "Share Price - Close", "Weekly", "$"),
        ("NVDA | Share Price (Weekly)($)", "Share Price", "Weekly", "$"),
        ("NFLX | Volume (Daily)", "Volume", "Daily", None),
        ("DIS | Price/ Book (LTM)(x)", "Price/ Book (LTM)", None, "x"),
        ("BRK.B | Price/ EPS (LTM)(x)", "Price/ EPS (LTM)", None, "x"),
    ],
)
def test_label_pattern(label, field, freq, unit):
    m = LABEL_PATTERN.match(label)
    assert m and (m["field"], m["freq"], m["unit"]) == (field, freq, unit)


def test_clean_label_strips_literal_quotes():
    assert clean_label(' "NFLX | Price/ Book (LTM)(x)" ') == "NFLX | Price/ Book (LTM)(x)"


def test_period_key():
    assert period_key(date(2026, 11, 30), "weekly") == "2026-W49"
    assert period_key(date(2026, 12, 4), "weekly") == "2026-W49"
    assert period_key(date(2026, 11, 30), "daily") == "2026-11-30"


# --- rejections (US2): contracts/ciq-export-format.md E1-E13 --------------------------------

HEADER_PB = '"ZZZ | Price/ Book (LTM)(x)"'


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("broken_e01_empty.csv", "file has no data rows"),
        ("broken_e01_header_only.csv", "file has no data rows"),
        ("broken_e02_no_pricing_date.csv", 'missing column "Pricing Date"'),
        ("broken_e03_no_close.csv", "missing close price column"),
        ("broken_e04_no_multiples.csv", "no valuation multiple columns (P/E, P/B, P/S)"),
        ("broken_e05_two_tickers.csv", "columns name more than one ticker: OTHR, ZZZ"),
        ("broken_e06_mixed_frequency.csv", "mixed frequencies: Daily, Weekly"),
        ("broken_e07_bad_date.csv", 'row 4, column "Pricing Date": invalid date "13/45/2026"'),
        ("broken_e08_future_date.csv", "row 2: date 2099-01-04 is in the future"),
        ("broken_e09_duplicate_date.csv", "rows 2 and 3: duplicate date 2026-11-27"),
        (
            "broken_e10_same_week.csv",
            "rows 2 and 3: 2026-11-30 and 2026-12-01 fall in the same week (2026-W49)",
        ),
        (
            "broken_e11_not_a_number.csv",
            'row 5, column "ZZZ | Price/ Book (LTM)(x)": not a number "abc"',
        ),
        ("broken_e11_nan_text.csv", 'row 2, column "ZZZ | Price/ EPS (LTM)(x)": not a number "nan"'),
        ("broken_e12_close_missing.csv", "row 3: close price is missing"),
        ("broken_e13_cell_count.csv", "row 6: expected 9 cells, found 8"),
    ],
)
def test_rejections(name, reason):
    result = parse("broken", name)
    assert isinstance(result, Rejection), result
    assert result.reason == reason
    assert result.file_name == name


def test_rejection_keeps_known_ticker():
    result = parse("broken", "broken_e07_bad_date.csv")
    assert (result.ticker, result.frequency) == ("ZZZ", "daily")


def test_not_utf8(tmp_path):
    path = tmp_path / "x.csv"
    path.write_bytes(b"Pricing Date,\xff\xfe\n")
    result = parse_export(path, today=TODAY, ingest_time=NOW, review_level=200)
    assert result.reason == "file is not UTF-8 text"


# --- accepted with warnings (US2) -----------------------------------------------------------


def test_missing_tokens_stored_as_none():
    p = ok("warn", "warn_missing_tokens.csv")
    assert p.missing_counts == {"pb": 1, "pe": 3, "ps": 1}
    assert p.rows[0].values["pe"] is None
    assert p.rows[5].values["open"] is None  # " NA " trimmed
    assert p.nonpositive_counts == {} and p.above_review_counts == {}


def test_nonpositive_counted_and_kept():
    p = ok("warn", "warn_nonpositive.csv")
    assert p.nonpositive_counts == {"pe": 2}
    assert p.rows[1].values["pe"] == 0.0 and p.rows[2].values["pe"] == -15.2


def test_above_review_counted_with_configured_level():
    assert ok("warn", "warn_above_review.csv").above_review_counts == {"pe": 2}
    assert ok("warn", "warn_above_review.csv", review_level=500).above_review_counts == {"pe": 1}


def test_ignored_columns_listed():
    p = ok("warn", "warn_ignored_columns.csv")
    assert p.ignored_columns == ("WRN | EV/ EBITDA (LTM)(x)", "Analyst Notes")
