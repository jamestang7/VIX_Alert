# VIX Alert

Installable Python package for fetching VIX data and calculating mean and ±1/±2 standard-deviation thresholds.

No notification sending is included.

## Install

```bash
uv venv
.venv\Scripts\Activate.ps1
uv pip install -e .
```

Or with pip:

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

## CLI

Run the default 1-year analysis:

```bash
vix-alert
```

Choose another period:

```bash
vix-alert --period 6mo
vix-alert --period 30d
```

Output JSON:

```bash
vix-alert --json
```

## Python usage

```python
from vix_alert import VIXAnalyzer

analyzer = VIXAnalyzer()
analyzer.fetch_data(period="1y")
stats = analyzer.calculate_statistics()
print(stats)
print(analyzer.get_summary())
```

## Output

The package calculates:

- Current VIX
- Mean
- Standard deviation
- Mean ±1 standard deviation
- Mean ±2 standard deviations
- Current level relative to thresholds

## market-dash (Capital IQ ingest and watchlist)

`market-dash` is a separate command for the local valuation dashboard. It does not change
`vix-alert`. Everything it stores stays on this PC.

```bash
uv sync --group dev
uv run market-dash ingest                 # ingest every .csv in data/inbox
uv run market-dash log --rejected         # why files were rejected (also --last N, --ticker T, --run ID, --json)
uv run market-dash seed-watchlist --stocks <美股核心资产.xlsx> --indices <美国宽基指数.xlsx>
uv run market-dash check-watchlist        # validate config/watchlist.toml
```

**Ingest.** Export a chart from Capital IQ Pro as CSV (daily or weekly; one ticker per file;
price plus any of P/E, P/B, P/S) and drop it into `data/inbox/`. Each file is checked in full,
then either stored and moved to `data/processed/`, or moved to `data/rejected/` with a reason that
names the row and column. Re-dropping a file changes nothing. A newer export (by the
`_Chart_MM_DD_YYYY` date in its name) updates the values it provides. An older one only adds dates
the store does not have yet.

**Watchlist.** `config/watchlist.toml` holds your tickers, bands, ceilings and notes. It is the
source of truth and you edit it by hand. Create it once, either with `seed-watchlist` from the Wind
sheets (use `--dry-run` first; add target multiples with `--target DIS:pb=2.0,3.0`) or by copying
`config/watchlist.example.toml`, which documents the format with made-up values.

**Locations** (relative paths resolve against `MARKET_DASH_HOME`, which defaults to the current
directory):

| Variable | Default |
|---|---|
| `MARKET_DASH_HOME` | current directory |
| `MARKET_DASH_INBOX` / `_PROCESSED` / `_REJECTED` | `data/inbox`, `data/processed`, `data/rejected` |
| `MARKET_DASH_STORE` | `data/store/market.db` |
| `MARKET_DASH_WATCHLIST` | `config/watchlist.toml` |

**Private data.** This repository is public. `data/`, `sample_data/`, `config/watchlist.toml` and
its backups are git-ignored and must never be committed. Test fixtures use made-up tickers and
values only. Tests that need real exports read them from `sample_data/` (or
`MARKET_DASH_SAMPLE_DATA`) and skip when they are absent.
