# Quickstart: validating feature 001

These steps check, end to end, that feature 001 works on the owner's Windows PC. Commands are for
PowerShell from the repository root. Expected outputs refer to [contracts/cli.md](contracts/cli.md).

## Prerequisites

- uv installed. Python 3.12 is selected by `.python-version`.
- The real samples are in `sample_data/` (git-ignored):
  - the four Capital IQ exports;
  - both Wind sheets;
  - optionally the NVDA export copied from Downloads.
- No `config/watchlist.toml` yet (or rename the existing one before step 3).

```powershell
uv sync --group dev
```

## 1. Existing behaviour is untouched (Principle III)

```powershell
uv run pytest tests/regression -q
uv run vix-alert --period 30d          # needs internet; output format unchanged
```

**Expected**: the regression tests pass. `vix-alert` prints the same `VIX ANALYSIS SUMMARY` block as
before this feature.

## 2. Full test suite

```powershell
uv run pytest -q
```

**Expected**: everything passes.

- Real-data tests run because `sample_data/` exists. Temporarily renaming that folder must turn
  them into skips that name the missing files, with no failures.
- The `slow` performance test (SC-004) finishes the 40-file ingest in under 60 s.

## 3. Seed the watchlist (Story 4)

```powershell
uv run market-dash seed-watchlist --dry-run `
  --stocks  "sample_data/20251122——美股核心资产的具体情况.xlsx" `
  --indices "sample_data/20251122——美国宽基指数情况.xlsx"
uv run market-dash seed-watchlist `
  --stocks  "sample_data/20251122——美股核心资产的具体情况.xlsx" `
  --indices "sample_data/20251122——美国宽基指数情况.xlsx"
uv run market-dash check-watchlist
```

**Expected**:

- 39 entries and 37 band sets (P/E 21, P/B 8, P/S 8).
- A review list of exactly CEG, INTC, MCD, RACE and TSLA.
- `check-watchlist` prints `OK: 39 entries, 37 band sets, 5 review notes`.
- `git status` does not list `config/watchlist.toml` (SC-008).
- Running the seed again without `--replace` refuses, with exit code 1.

## 4. First ingest (Stories 1 and 2)

```powershell
New-Item -ItemType Directory -Force data/inbox | Out-Null
Copy-Item sample_data/*_Chart_*.csv data/inbox/
uv run market-dash ingest
```

**Expected**: every file is `ACCEPTED`, with these row counts:

| Series | Rows |
|---|---|
| DIS weekly | 260 |
| DIS daily | 1,254 |
| NFLX daily | 1,248 |
| MSFT weekly | 261 |
| NVDA weekly, if present | 261 (P/E only, with "pb, ps not provided") |

- No file is flagged "not on watchlist".
- `data/inbox` is empty, and the files are in `data/processed`.

## 5. Re-drop is harmless (Story 3)

```powershell
Copy-Item "sample_data/Netflix, Inc._Chart_11_30_2026.csv" data/inbox/
uv run market-dash ingest
```

**Expected**: `1248 rows: 0 added, 0 changed, 1248 unchanged`. The processed folder now also holds
`Netflix, Inc._Chart_11_30_2026 (2).csv`, and the first copy is untouched.

## 6. A broken file is rejected cleanly (Story 2)

```powershell
Copy-Item tests/fixtures/ciq/broken/broken_bad_date.csv data/inbox/
uv run market-dash ingest; $LASTEXITCODE
uv run market-dash log --rejected --last 1
```

**Expected**:

- `REJECTED` with a reason naming the row and the `Pricing Date` column.
- Exit code `1`.
- The file is in `data/rejected`.
- The log shows the same reason (SC-006).

## 7. Stored values spot-check (SC-001)

```powershell
uv run python -c "from market_dash.config import load_settings; from market_dash.store import open_store; s=open_store(load_settings().store); print(s.load_series('DIS','weekly').tail(1))"
```

**Expected**: the last row is dated 2026-11-27, and its close, pb, pe and ps equal the newest row of
`sample_data/The Walt Disney Company_Chart_11_30_2026.csv` (the top data row: exports are newest
first). Real values are deliberately not written here, because the repository is public.

## 8. Nothing private was staged (SC-008)

```powershell
git status --short
```

**Expected**: only source, tests, committed fixtures, `config/watchlist.example.toml`, docs and
project files appear. Nothing appears from `data/`, `sample_data/` or `config/watchlist.toml*`.

## Reset

```powershell
Remove-Item -Recurse -Force data
Remove-Item config/watchlist.toml, config/watchlist.toml.bak-*
```

This deletes the local store and watchlist. Use it only on test data.
