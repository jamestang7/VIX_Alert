# Contract: `market-dash` command line

A new console script, `market-dash`. The existing `vix-alert` command is not changed
(Principle III).

## Common behaviour

- **Configuration**: environment variables, overridden by flags (research R11). Relative paths
  resolve against `MARKET_DASH_HOME`, which defaults to the current directory.

  | Variable | Flag | Default |
  |---|---|---|
  | `MARKET_DASH_INBOX` | `--inbox` | `data/inbox` |
  | `MARKET_DASH_PROCESSED` | `--processed` | `data/processed` |
  | `MARKET_DASH_REJECTED` | `--rejected` | `data/rejected` |
  | `MARKET_DASH_STORE` | `--store` | `data/store/market.db` |
  | `MARKET_DASH_WATCHLIST` | `--watchlist` | `config/watchlist.toml` |

- **Folders**: missing data folders are created on first use. The watchlist file is never
  created implicitly; only `seed-watchlist` writes it.
- **Output**: human-readable text goes to stdout, errors to stderr. `--json` on `ingest` and
  `log` prints the same information as JSON instead.
- **Exit codes**:

  | Code | Meaning |
  |---|---|
  | 0 | Success, including "nothing to do" |
  | 1 | Finished, but something needs attention (rejected files, watchlist errors) |
  | 2 | Usage or configuration error; nothing was done |

- **Network**: none. No command makes network calls (FR-034).

## `market-dash ingest`

Processes every `.csv` file in the inbox (FR-002), in file-name order.

```text
market-dash ingest [--inbox DIR] [--processed DIR] [--rejected DIR] [--store FILE]
                   [--watchlist FILE] [--json]
```

**Text output** (FR-020). The format is fixed apart from the values:

```text
Ingest run 2026-12-07T23:10:04Z  inbox: data/inbox
  ACCEPTED  The Walt Disney Company_Chart_11_30_2026.csv
            DIS weekly  pb,pe,ps  2021-12-10..2026-11-27  260 rows: 260 added, 0 changed, 0 unchanged
  ACCEPTED  NVIDIA Corporation_Chart_11_17_2026.csv
            NVDA weekly  pe (pb, ps not provided)  2021-11-26..2026-11-17  261 rows: 261 added
            note: NVDA not on watchlist
  REJECTED  broken.csv
            row 37, column "Pricing Date": invalid date "13/45/2026"  -> data/rejected/broken.csv
  SKIPPED   Netflix_Chart.crdownload  (not a .csv file)
Summary: 2 accepted, 1 rejected, 1 skipped.  Log: market-dash log
```

Rules for the text output:

- One block per file. Rejection reasons always name the row and/or column (FR-009, FR-010).
- Data-quality notes appear only when their count is non-zero:
  - `missing: pe 3`
  - `zero/negative: pe 2`
  - `above review level 200: pe 14`
  - `ignored columns: …`
  - `not on watchlist`
- Missing or invalid watchlist: ingest still runs. A warning line is printed first, and every file
  shows `watchlist unavailable`.

**Exit code**: 1 if any file was rejected, otherwise 0.

## `market-dash log`

Shows ingest-log records (FR-019), newest first.

```text
market-dash log [--last N] [--rejected] [--ticker T] [--run RUN_ID] [--json]
```

- `--last` defaults to 20 records.
- `--rejected` shows rejected files only, with full reasons (SC-006).
- `--json` gives one object per record, using the `ingest_log` fields from
  [../data-model.md](../data-model.md).

## `market-dash seed-watchlist`

One-time seed from the Wind sheets (FR-022 to FR-031).

```text
market-dash seed-watchlist --stocks STOCK_XLSX [--indices INDEX_XLSX]
                           [--watchlist FILE] [--replace] [--dry-run]
                           [--target TICKER:METRIC=V1[,V2...]]...
```

- `--stocks` takes the `美股核心资产` sheet and is required. `--indices` takes the `美国宽基指数`
  sheet and is optional; without it, DJI, RUI and SOX are not added.
- If the watchlist exists and `--replace` is not given: nothing is written, and the command prints
  `Watchlist already exists at <path>; the seed is a one-time import. Use --replace to overwrite
  (a backup is kept).` Exit code 1.
- With `--replace`: the old file is renamed to `<file>.bak-<YYYYMMDDTHHMMSSZ>` before the new one
  is written.
- `--dry-run`: prints the summary and review list and writes nothing.
- `--target TICKER:METRIC=V1[,V2...]` (repeatable; FR-031) sets `target_multiples` for an entry,
  e.g. `--target DIS:pb=2.0,3.0`. The metric is `pe`, `pb` or `ps`; values must be positive. The
  values are typed on the command line so they are never stored in the repository. An unknown
  ticker or a bad value is a usage error (exit 2) and nothing is written.
- Missing headers (FR-023): nothing is written; the missing headers are listed. Exit code 2.
- Output:

```text
Seeded 39 entries (36 from stock sheet, 3 from index sheet) -> config/watchlist.toml
Band sets: 37 (pe 21, pb 8, ps 8)
Review list (5):
  CEG    no bands
  INTC   pe above review level 200 (<current P/E>)
  MCD    pb not meaningful (<current P/B>)
  RACE   dual values in pe bands: <the three cells as written>
  TSLA   pe above review level 200 (<current P/E>)
```

Values in `<...>` come from the sheet and are not reproduced here (public repository). MCD is also
marked `not_meaningful = ["pb"]` in the written file.

These five are the complete review list for today's sheets. No other row has an unknown suffix,
an incomplete or out-of-order band set, or a current value at or below zero or above 200.

The band-set counts in this sample were counted from today's sheet, and the real-data tests check
them:

| Metric | Band sets |
|---|---|
| P/E | 21 |
| P/B | 8 |
| P/S | 8 |
| Total | 37 (two tickers have two band sets; one has none) |

The real-data tests work out per-ticker expectations from the sheet itself, so no band values are
written into the repository (FR-037).

**Exit code**: 0 when written or on `--dry-run` (review items do not change it), 1 when refused
because the watchlist exists, 2 for a missing sheet file, missing headers or a bad `--target`.

## `market-dash check-watchlist`

Loads and validates the watchlist (FR-032). Prints `OK: 39 entries, 37 band sets, 5 review notes`
or one line per error (`entry "INTC": ceilings.pe: must be a positive number, got "abc"`).

```text
market-dash check-watchlist [--watchlist FILE]
```

**Exit code**: 0 when valid, 1 when there are errors, 2 when the file is missing. A missing
file also prints how to create it: copy `config/watchlist.example.toml` or run `seed-watchlist`
(FR-037).
