"""Wind sheet reader (US4, T044). Sheets are built in tmp with made-up values; none committed."""

import pytest
from openpyxl import Workbook

from market_dash.watchlist.wind_sheet import (
    SheetFormatError,
    normalise_header,
    parse_band_cell,
    read_sheet,
    wind_to_ticker,
)
from wind_fixtures import STOCK_HEADERS, make_index_sheet, make_stock_sheet


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("AAPL.O", ("AAPL", "stock", None)),
        ("KO.N", ("KO", "stock", None)),
        ("BRK_B.N", ("BRK.B", "stock", None)),
        ("SPX.GI", ("SPX", "index", None)),
        ("IDXA.GI", ("IDXA", "index", None)),
        ("0700.HK", ("0700.HK", "stock", "unknown Wind suffix in 0700.HK")),
        ("NOSUFFIX", ("NOSUFFIX", "stock", "unknown Wind suffix in NOSUFFIX")),
    ],
)
def test_wind_to_ticker(code, expected):
    assert wind_to_ticker(code) == expected


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        (None, (None, None, None)),
        ("", (None, None, None)),
        ("   ", (None, None, None)),
        (12, (12.0, None, None)),
        (" 3.5 ", (3.5, None, None)),
        ("40（55）", (40.0, 55.0, None)),
        ("40(55)", (40.0, 55.0, None)),
        ("abc", (None, None, 'unreadable band cell "abc"')),
        (float("nan"), (None, None, 'unreadable band cell "nan"')),
    ],
)
def test_parse_band_cell(cell, expected):
    assert parse_band_cell(cell) == expected


def test_normalise_header():
    assert normalise_header("市盈率PE(TTM)\n[交易日期] 最新收盘日\n[单位] 倍") == "市盈率PE(TTM)"
    assert normalise_header("关注值（PE）") == "关注值(PE)"
    assert normalise_header("关注值(PE)") == "关注值(PE)"
    assert normalise_header(None) == ""


def test_multiline_and_fullwidth_headers(tmp_path):
    rows = read_sheet(make_stock_sheet(tmp_path / "s.xlsx"), "stocks")
    assert len(rows) == 7 and rows[0].line == 2
    assert rows[0].current == {"pe": 30.1, "pb": 3.3, "ps": 4.4}
    assert rows[2].current["pb"] == -50.0
    assert rows[3].bands[("pe", "watch")] == "40（55）"
    assert rows[0].bands[("pb", "opportunity")] == 2.0


def test_ascii_bracket_headers(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append([h.replace("（", "(").replace("）", ")") for h in STOCK_HEADERS])
    ws.append(["AAAA.N", "A", 0, 0, 10, 1, 1, None, None, None, 3, 2, 4, None, None, None, None, None])
    path = tmp_path / "ascii.xlsx"
    wb.save(path)
    rows = read_sheet(path, "stocks")
    assert rows[0].bands[("pb", "danger")] == 4


def test_footer_and_blank_rows_ignored(tmp_path):
    rows = read_sheet(make_index_sheet(tmp_path / "i.xlsx"), "indices")
    assert [r.wind_code for r in rows] == ["IDXA.GI", "IDXB.GI", "IDXC.GI"]


def test_missing_headers_named(tmp_path):
    bad = make_stock_sheet(tmp_path / "bad.xlsx", drop_headers=["机会值（PB）", "证券简称"])
    with pytest.raises(SheetFormatError) as err:
        read_sheet(bad, "stocks")
    assert err.value.missing == ["证券简称", "机会值(PB)"]
    assert "missing column(s): 证券简称, 机会值(PB)" in str(err.value)
