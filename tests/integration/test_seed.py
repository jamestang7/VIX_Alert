"""Watchlist seed from made-up Wind sheets (US4). Real-sheet checks live in test_real_samples.py."""

import tomllib
from datetime import datetime, timezone

import pytest

from market_dash.watchlist.model import load_watchlist
from market_dash.watchlist.seed import (
    SeedError,
    SeedRefused,
    parse_target,
    seed_watchlist,
)
from market_dash.watchlist.wind_sheet import SheetFormatError
from wind_fixtures import make_index_sheet, make_stock_sheet

NOW = datetime(2026, 12, 7, 23, 0, 5, tzinfo=timezone.utc)


@pytest.fixture
def sheets(tmp_path):
    return make_stock_sheet(tmp_path / "stocks.xlsx"), make_index_sheet(tmp_path / "indices.xlsx")


# --- build + write -----------------------------------------------------------------------


def test_seed_entries_and_review(sheets, tmp_path):
    stocks, indices = sheets
    out = tmp_path / "config" / "watchlist.toml"
    r = seed_watchlist(stocks, indices, out, now=NOW)
    assert r.written and r.backup is None
    assert (r.from_stock_sheet, r.from_index_sheet) == (7, 2)

    wl = load_watchlist(out)
    assert wl == r.watchlist
    tickers = [e.ticker for e in wl.entries]
    assert tickers == ["AAAA", "BBBB", "CCCC", "DDDD", "EEEE", "BRK.B", "IDXA", "IDXB", "IDXC"]

    a = wl.get("AAAA")
    assert set(a.bands) == {"pb"}
    assert (a.bands["pb"].opportunity, a.bands["pb"].watch, a.bands["pb"].danger) == (2.0, 3.0, 4.0)
    assert a.review == ()

    assert wl.get("BBBB").review == ("pe above review level 200 (512.00)",)
    c = wl.get("CCCC")
    assert c.not_meaningful == ("pb",) and c.review == ("pb not meaningful (-50.00)",)
    d = wl.get("DDDD").bands["pe"]
    assert (d.opportunity, d.opportunity_alt, d.watch_alt, d.danger_alt) == (30.0, 45.0, 55.0, 65.0)
    assert wl.get("DDDD").review == ("dual values in pe bands: 30(45), 40（55）, 50（65）",)
    assert wl.get("EEEE").review == ("no bands",)
    assert wl.get("BRK.B").wind_code == "BRK_B.N"

    idxa = wl.get("IDXA")
    assert idxa.type == "index" and idxa.name == "示例指数"  # stock sheet wins
    assert "pe" in idxa.bands
    assert wl.get("IDXB").bands == {} and wl.get("IDXB").review == ()

    text = out.read_text(encoding="utf-8")
    assert "示例甲(EXAMPLE A)" in text  # written as UTF-8, not escaped
    assert "Do not commit it" in text
    assert "30.1" not in text and "512" not in text.split("review")[0]  # market data dropped


def test_market_data_not_written(sheets, tmp_path):
    stocks, indices = sheets
    out = tmp_path / "w.toml"
    seed_watchlist(stocks, indices, out, now=NOW)
    data = tomllib.loads(out.read_text(encoding="utf-8"))
    allowed = {"ticker", "name", "wind_code", "type", "bands", "review", "not_meaningful",
               "target_multiples", "ceilings", "notes"}
    assert all(set(e) <= allowed for e in data["entry"])


def test_incomplete_and_out_of_order_bands(tmp_path):
    rows = [
        ("AAAA.N", "A", 10.0, 1.0, 1.0, (None, 5.0, 20.0), (None,) * 3, (None,) * 3),
        ("BBBB.N", "B", 10.0, 1.0, 1.0, (10.0, 12.0, 15.0), (None,) * 3, (None,) * 3),
        ("CCCC.N", "C", 10.0, 1.0, 1.0, ("x", 5.0, 15.0), (None,) * 3, (None,) * 3),
    ]
    stocks = make_stock_sheet(tmp_path / "s.xlsx", rows=rows)
    r = seed_watchlist(stocks, None, tmp_path / "w.toml", now=NOW)
    review = dict(r.review)
    assert review["AAAA"] == "incomplete pe bands (missing watch)"
    assert review["BBBB"] == "pe bands out of order (expected opportunity < watch < danger)"
    assert [n for t, n in r.review if t == "CCCC"] == [
        'unreadable band cell "x" in pe watch',
        "incomplete pe bands (missing watch)",
    ]


def test_duplicate_ticker_rejected(tmp_path):
    row = ("AAAA.N", "A", 10.0, 1.0, 1.0, (None,) * 3, (1.0, 0.5, 2.0), (None,) * 3)
    stocks = make_stock_sheet(tmp_path / "s.xlsx", rows=[row, row])
    with pytest.raises(SeedError, match="row 3: duplicate ticker AAAA"):
        seed_watchlist(stocks, None, tmp_path / "w.toml", now=NOW)


def test_targets(sheets, tmp_path):
    stocks, _ = sheets
    r = seed_watchlist(stocks, None, tmp_path / "w.toml", targets=["aaaa:PB=4.0,4.5", "AAAA:pe=30"], now=NOW)
    assert load_watchlist(tmp_path / "w.toml").get("AAAA").target_multiples == {"pb": (4.0, 4.5), "pe": (30.0,)}
    assert r.written


@pytest.mark.parametrize("spec", ["AAAA", "AAAA:pb", "AAAA:ev=1", "AAAA:pb=x", "AAAA:pb=-1", ":pb=1"])
def test_parse_target_errors(spec):
    with pytest.raises(ValueError):
        parse_target(spec)


def test_refuse_replace_and_dry_run(sheets, tmp_path):
    stocks, indices = sheets
    out = tmp_path / "w.toml"
    out.write_text("# owner's hand edits\n", encoding="utf-8")

    with pytest.raises(SeedRefused):
        seed_watchlist(stocks, indices, out, now=NOW)
    assert out.read_text(encoding="utf-8") == "# owner's hand edits\n"

    dry = seed_watchlist(stocks, indices, out, dry_run=True, now=NOW)
    assert not dry.written and out.read_text(encoding="utf-8") == "# owner's hand edits\n"

    r = seed_watchlist(stocks, indices, out, replace=True, now=NOW)
    assert r.backup == tmp_path / "w.toml.bak-20261207T230005Z"
    assert r.backup.read_text(encoding="utf-8") == "# owner's hand edits\n"
    assert load_watchlist(out) == r.watchlist


def test_bad_sheet_writes_nothing(tmp_path):
    bad = make_stock_sheet(tmp_path / "bad.xlsx", drop_headers=["危险值（PS）"])
    out = tmp_path / "w.toml"
    with pytest.raises(SheetFormatError):
        seed_watchlist(bad, None, out, now=NOW)
    assert not out.exists()


def test_round_trip_mismatch_saves_nothing(sheets, tmp_path, monkeypatch):
    from market_dash.watchlist import seed as seed_mod

    real = seed_mod.to_toml
    monkeypatch.setattr(seed_mod, "to_toml", lambda wl, header: real(wl, header).replace("2.0", "2.5", 1))
    out = tmp_path / "w.toml"
    with pytest.raises(SeedError, match="does not read back identically"):
        seed_watchlist(*sheets, out, now=NOW)
    assert not out.exists() and list(tmp_path.glob("w.toml*")) == []
