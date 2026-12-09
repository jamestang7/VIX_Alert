"""SC-004: a 40-file batch of five-year daily exports ingests in under 60 seconds."""

import time
from datetime import date, datetime, timedelta, timezone

import pytest

from market_dash.config import load_settings
from market_dash.ingest.runner import run_ingest

pytestmark = pytest.mark.slow


def _export(ticker: str, rows: int, end: date) -> str:
    header = [
        "Pricing Date",
        *(f"{ticker} | Share Price - {p} (Daily)($)" for p in ("Open", "High", "Low", "Close")),
        f'"""{ticker} | Price/ Book (LTM)(x)"""',
        f'"""{ticker} | Price/ EPS (LTM)(x)"""',
        f'"""{ticker} | Price/ Sales (LTM)(x)"""',
        f'"""{ticker} | Volume (Daily)"""',
    ]
    lines = [",".join(header)]
    d, n = end, 0
    while n < rows:
        if d.weekday() < 5:
            c = 100 + (n % 50)
            lines.append(
                f"{d.month:02d}/{d.day:02d}/{d.year},{c - 0.5},{c + 1},{c - 1},{c},"
                f"{2 + n % 7 / 10},{20 + n % 9},{3 + n % 5 / 10},\"{1_000_000 + n:,}\""
            )
            n += 1
        d -= timedelta(days=1)
    return "﻿" + "\r\n".join(lines)


def test_forty_five_year_daily_exports_under_60s(project_home, no_network):
    settings = load_settings()
    settings.inbox.mkdir(parents=True)
    for i in range(40):
        ticker = f"P{i:02d}X"
        (settings.inbox / f"Perf {i:02d}_Chart_11_30_2026.csv").write_text(
            _export(ticker, 1260, date(2026, 11, 27)), encoding="utf-8", newline=""
        )

    start = time.perf_counter()
    result = run_ingest(settings, now=datetime(2026, 12, 7, tzinfo=timezone.utc), today=date(2026, 12, 7))
    elapsed = time.perf_counter() - start

    assert result.accepted == 40 and result.rejected == 0
    assert all(f.rows_added == 1260 for f in result.files)
    assert elapsed < 60, f"ingest took {elapsed:.1f}s"
