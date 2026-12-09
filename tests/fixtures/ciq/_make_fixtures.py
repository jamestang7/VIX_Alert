"""Generate the hand-made Capital IQ export fixtures (FR-036: no real data in the repo).

Every ticker and number here is made up. The files copy the real export layout:
UTF-8 byte-order mark, CRLF line endings, no final newline, unquoted price labels,
triple-quoted multiple/volume labels, quoted volumes with thousands separators,
newest-first rows, and "_Chart_MM_DD_YYYY" file names.

Run from the repository root:  uv run python tests/fixtures/ciq/_make_fixtures.py
The generated files are committed together with this script.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).parent
BOM = "﻿"

OPEN, HIGH, LOW, CLOSE = "Open", "High", "Low", "Close"


# --- layout helpers ----------------------------------------------------------------------


def price(t: str, part: str, freq: str) -> str:
    return f"{t} | Share Price - {part} ({freq})($)"


def close_only(t: str, freq: str) -> str:
    return f"{t} | Share Price ({freq})($)"


def quoted(label: str) -> str:
    # The real exports write these cells as """label""" (a quoted cell containing quotes).
    return f'"""{label}"""'


def pb(t: str) -> str:
    return quoted(f"{t} | Price/ Book (LTM)(x)")


def pe(t: str) -> str:
    return quoted(f"{t} | Price/ EPS (LTM)(x)")


def ps(t: str) -> str:
    return quoted(f"{t} | Price/ Sales (LTM)(x)")


def vol(t: str, freq: str) -> str:
    return quoted(f"{t} | Volume ({freq})")


def num(x: float) -> str:
    text = f"{x:.2f}"
    return text[:-3] if text.endswith(".00") else text  # CIQ writes 300, not 300.00


def volume(n: int) -> str:
    return f'"{n:,}"'


def mdy(d: date) -> str:
    return f"{d.month:02d}/{d.day:02d}/{d.year}"


def write(sub: str, name: str, header: list[str], rows: list[list[str]]) -> None:
    folder = HERE / sub
    folder.mkdir(parents=True, exist_ok=True)
    lines = [",".join(header)] + [",".join(r) for r in rows]
    (folder / name).write_bytes((BOM + "\r\n".join(lines)).encode("utf-8"))


def business_days(end: date, count: int) -> list[date]:
    days: list[date] = []
    d = end
    while len(days) < count:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    return sorted(days)


def fridays(end: date, count: int) -> list[date]:
    return sorted(end - timedelta(weeks=i) for i in range(count))


# --- ZZZ daily, the main series ----------------------------------------------------------

ZZZ_DAILY_DAYS = business_days(date(2026, 11, 27), 30)  # 2026-10-19 .. 2026-11-27


def zzz_values(i: int) -> dict[str, float]:
    c = 100 + i * 0.5
    return {
        "open": c - 0.25,
        "high": c + 1.1,
        "low": c - 1.3,
        "close": c,
        "pb": 2.0 + i * 0.01,
        "pe": 20.0 + i * 0.1,
        "ps": 3.0 + i * 0.02,
        "volume": 1_000_000 + i * 12_345,
    }


def zzz_daily_header(t: str = "ZZZ") -> list[str]:
    # DIS-style order: OHLC, multiples, then volume
    return [
        "Pricing Date",
        price(t, OPEN, "Daily"),
        price(t, HIGH, "Daily"),
        price(t, LOW, "Daily"),
        price(t, CLOSE, "Daily"),
        pb(t),
        pe(t),
        ps(t),
        vol(t, "Daily"),
    ]


def zzz_daily_row(d: date, v: dict[str, float], *, pe_cell: str | None = None) -> list[str]:
    return [
        mdy(d),
        num(v["open"]),
        num(v["high"]),
        num(v["low"]),
        num(v["close"]),
        num(v["pb"]),
        pe_cell if pe_cell is not None else num(v["pe"]),
        num(v["ps"]),
        volume(int(v["volume"])),
    ]


def zzz_daily_rows(days=ZZZ_DAILY_DAYS, tweak=None) -> list[list[str]]:
    rows = []
    for i, d in enumerate(days):
        v = zzz_values(i)
        if tweak:
            v = tweak(i, d, dict(v))
        rows.append(zzz_daily_row(d, v))
    return rows[::-1]  # newest first, as exported


def make_good() -> None:
    write("good", "Zeta Corp_Chart_11_30_2026.csv", zzz_daily_header(), zzz_daily_rows())

    # ZZZ weekly, same export day: the browser adds " (1)" to the second download.
    weeks = fridays(date(2026, 11, 27), 12)
    rows = []
    for i, d in enumerate(weeks):
        v = zzz_values(i * 5)
        rows.append(
            [mdy(d), num(v["open"]), num(v["high"]), num(v["low"]), num(v["close"]),
             num(v["pb"]), num(v["pe"]), num(v["ps"]), volume(int(v["volume"]) * 5)]
        )
    header = ["Pricing Date"] + [price("ZZZ", p, "Weekly") for p in (OPEN, HIGH, LOW, CLOSE)] + [
        pb("ZZZ"), pe("ZZZ"), ps("ZZZ"), vol("ZZZ", "Weekly")
    ]
    write("good", "Zeta Corp_Chart_11_30_2026 (1).csv", header, rows[::-1])

    # QQQX weekly, NFLX-style order: OHLC, volume, then multiples.
    weeks = fridays(date(2026, 11, 27), 10)
    header = ["Pricing Date"] + [price("QQQX", p, "Weekly") for p in (OPEN, HIGH, LOW, CLOSE)] + [
        vol("QQQX", "Weekly"), pb("QQQX"), pe("QQQX"), ps("QQQX")
    ]
    rows = []
    for i, d in enumerate(weeks):
        c = 300 + i  # whole numbers are written without decimals
        rows.append([mdy(d), num(c), num(c + 2.5), num(c - 3.25), num(c - 0.75), volume(12_345_678 + i),
                     num(6.5 + i / 100), num(31.2 + i / 10), num(8.8 + i / 50)])
    write("good", "Quux Inc_Chart_11_27_2026.csv", header, rows[::-1])

    # PEO weekly, NVDA-style: close labelled "Share Price (Weekly)", volume, P/E only.
    # The newest row (Tuesday 2026-11-17) is a partial week.
    weeks = fridays(date(2026, 11, 13), 9) + [date(2026, 11, 17)]
    header = ["Pricing Date", close_only("PEO", "Weekly"), vol("PEO", "Weekly"), pe("PEO")]
    rows = [[mdy(d), num(150 + i * 1.5), volume(987_654_321 - i * 1000), num(18.5 + i)]
            for i, d in enumerate(weeks)]
    write("good", "Pe Only Co_Chart_11_17_2026.csv", header, rows[::-1])


# --- broken files (contracts/ciq-export-format.md E1-E13) ---------------------------------


def make_broken() -> None:
    header = zzz_daily_header()
    base = zzz_daily_rows(ZZZ_DAILY_DAYS[-5:])  # 5 rows, newest first

    def with_row(i: int, row: list[str]) -> list[list[str]]:
        rows = [list(r) for r in base]
        rows[i] = row
        return rows

    write("broken", "broken_e01_empty.csv", [], [])
    write("broken", "broken_e01_header_only.csv", header, [])
    write("broken", "broken_e02_no_pricing_date.csv", ["Date"] + header[1:], base)

    no_close = [h for h in header if "Close" not in h]
    write("broken", "broken_e03_no_close.csv", no_close,
          [[c for j, c in enumerate(r) if j != 4] for r in base])

    no_multiples = header[:5] + [header[8]]
    write("broken", "broken_e04_no_multiples.csv", no_multiples, [r[:5] + [r[8]] for r in base])

    mixed_t = list(header)
    mixed_t[6] = pe("OTHR")
    write("broken", "broken_e05_two_tickers.csv", mixed_t, base)

    mixed_f = list(header)
    mixed_f[8] = vol("ZZZ", "Weekly")
    write("broken", "broken_e06_mixed_frequency.csv", mixed_f, base)

    bad_date = with_row(2, ["13/45/2026"] + base[2][1:])  # file row 4
    write("broken", "broken_e07_bad_date.csv", header, bad_date)
    write("broken", "broken_bad_date.csv", header, bad_date)  # used by quickstart step 6

    future = with_row(0, ["01/04/2099"] + base[0][1:])
    write("broken", "broken_e08_future_date.csv", header, future)

    dup = with_row(1, [base[0][0]] + base[1][1:])  # rows 2 and 3 share a date
    write("broken", "broken_e09_duplicate_date.csv", header, dup)

    wk_header = ["Pricing Date", close_only("ZZZ", "Weekly"), pe("ZZZ")]
    wk_rows = [["12/01/2026", "10", "20"], ["11/30/2026", "10", "20"], ["11/27/2026", "10", "20"]]
    write("broken", "broken_e10_same_week.csv", wk_header, wk_rows)

    bad_cell = with_row(3, base[3][:5] + ["abc"] + base[3][6:])  # file row 5, P/B column
    write("broken", "broken_e11_not_a_number.csv", header, bad_cell)

    no_close_cell = with_row(1, base[1][:4] + ["NM"] + base[1][5:])  # file row 3
    write("broken", "broken_e12_close_missing.csv", header, no_close_cell)

    short = with_row(4, base[4][:-1])  # file row 6
    write("broken", "broken_e13_cell_count.csv", header, short)

    nan_cell = with_row(0, base[0][:6] + ["nan"] + base[0][7:])
    write("broken", "broken_e11_nan_text.csv", header, nan_cell)


# --- accepted with warnings ---------------------------------------------------------------


def make_warn() -> None:
    header = zzz_daily_header("WRN")
    days = ZZZ_DAILY_DAYS[-6:]

    def rows_with(cells: dict[int, dict[int, str]]) -> list[list[str]]:
        rows = []
        for i, d in enumerate(days):
            row = zzz_daily_row(d, zzz_values(i))
            for col, text in cells.get(i, {}).items():
                row[col] = text
            rows.append(row)
        return rows[::-1]

    # columns: 5 = P/B, 6 = P/E, 7 = P/S, 1 = open, 8 = volume
    write("warn", "warn_missing_tokens.csv", header, rows_with({
        0: {6: ""}, 1: {6: "NM"}, 2: {6: "NA"}, 3: {5: "-"}, 4: {7: "nm"}, 5: {1: " NA "},
    }))
    write("warn", "warn_nonpositive.csv", header, rows_with({1: {6: "0"}, 2: {6: "-15.2"}}))
    write("warn", "warn_above_review.csv", header, rows_with({3: {6: "250"}, 4: {6: "900"}}))

    extra = header + [quoted("WRN | EV/ EBITDA (LTM)(x)"), "Analyst Notes"]
    rows = [r + ["12.5", "n/a"] for r in rows_with({})]
    write("warn", "warn_ignored_columns.csv", extra, rows)

    # a file whose name has no export date (falls back to the ingest time)
    write("warn", "renamed export.csv", header, rows_with({}))


# --- refresh variants for US3 ------------------------------------------------------------


def make_refresh() -> None:
    header = zzz_daily_header()
    extra_days = [date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2)]
    newer_days = ZZZ_DAILY_DAYS + extra_days

    def newer_tweak(i, d, v):
        if d in (date(2026, 11, 24), date(2026, 11, 25)):  # two restated P/B values
            v["pb"] += 0.5
        return v

    write("refresh", "Zeta Corp_Chart_12_04_2026.csv", header, zzz_daily_rows(newer_days, newer_tweak))

    # older export: two dates before the stored history, plus overlapping dates with other values
    before = [date(2026, 10, 15), date(2026, 10, 16)]
    older_days = before + ZZZ_DAILY_DAYS[:10]
    write("refresh", "Zeta Corp_Chart_11_20_2026.csv", header,
          zzz_daily_rows(older_days, lambda i, d, v: {**v, "pe": v["pe"] + 5}))

    # newer P/E-only export over the same dates, P/E values unchanged
    pe_header = ["Pricing Date", close_only("ZZZ", "Daily"), pe("ZZZ")]
    rows = [[mdy(d), num(zzz_values(i)["close"]), num(zzz_values(i)["pe"])]
            for i, d in enumerate(ZZZ_DAILY_DAYS)]
    write("refresh", "Zeta Pe_Chart_12_05_2026.csv", pe_header, rows[::-1])

    # newer export where the last P/E is now NM
    rows = []
    for i, d in enumerate(ZZZ_DAILY_DAYS):
        cell = "NM" if d == ZZZ_DAILY_DAYS[-1] else None
        rows.append(zzz_daily_row(d, zzz_values(i), pe_cell=cell))
    write("refresh", "Zeta Corp_Chart_12_06_2026.csv", header, rows[::-1])

    # weekly pair: older file ends with a Monday partial week; newer has that week's Friday
    wk_header = ["Pricing Date", close_only("WKC", "Weekly"), pe("WKC")]
    old_weeks = [date(2026, 11, 13), date(2026, 11, 20), date(2026, 11, 27), date(2026, 11, 30)]
    write("refresh", "Week Co_Chart_11_30_2026.csv", wk_header,
          [[mdy(d), num(50 + i), num(30 + i)] for i, d in enumerate(old_weeks)][::-1])
    same_weeks = [[mdy(d), num(50 + i), num(30 + i)] for i, d in enumerate(old_weeks[:3])]
    full_week = [mdy(date(2026, 12, 4)), "55.5", "33.5"]  # Friday of the partial week
    write("refresh", "Week Co_Chart_12_04_2026.csv", wk_header, [full_week] + same_weeks[::-1])


def make_skip() -> None:
    folder = HERE / "skip"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "notes.crdownload").write_bytes(b"partial download")
    (folder / "sheet.xlsx").write_bytes(b"not really a workbook")


if __name__ == "__main__":
    make_good()
    make_broken()
    make_warn()
    make_refresh()
    make_skip()
    print(f"fixtures written under {HERE}")
