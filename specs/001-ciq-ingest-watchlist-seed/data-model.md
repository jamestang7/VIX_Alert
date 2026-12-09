# Data Model: Capital IQ CSV Ingest and Watchlist Seed

**Feature**: 001-ciq-ingest-watchlist-seed | **Date**: 2026-12-07

There are two stores:

- **Market store**: the SQLite file `data/store/market.db`. Git-ignored. Written only by ingest.
- **Watchlist**: the TOML file `config/watchlist.toml`. Git-ignored. Written once by the seed,
  then edited by the owner. Its format is in [contracts/watchlist-format.md](contracts/watchlist-format.md).

Enumerations used throughout:

- `frequency`: `daily` | `weekly`
- `metric`: `pe` | `pb` | `ps`
- `outcome`: `accepted` | `rejected` | `skipped`

## Market store

### `observation`

One row per ticker, frequency and period. Holds raw values exactly as exported; "not meaningful"
is never stored here (research R8).

| Field | Type | Rules |
|---|---|---|
| `ticker` | TEXT, not null | From column labels (FR-006). Uppercase as exported (`DIS`, `BRK.B`). |
| `frequency` | TEXT, not null | `daily` or `weekly` (FR-007). |
| `period_key` | TEXT, not null | Daily: ISO date `2026-11-27`. Weekly: ISO week `2026-W48` (R5). |
| `obs_date` | TEXT, not null | ISO date of the row as exported. For weekly rows, the latest-export row's date. |
| `close` | REAL, not null | Close price. Required in every accepted file (FR-008). |
| `open`, `high`, `low` | REAL, null | Null if the file has no such column or the cell is missing. |
| `volume` | INTEGER, null | Thousands separators removed. |
| `pe`, `pb`, `ps` | REAL, null | Null = missing (`NM`, `NA`, blank, `-`) or never provided. Zero and negative values are stored as given. |
| `export_date` | TEXT, not null | ISO date of the export that last set this row (R6). |
| `ingest_id` | INTEGER, not null | `ingest_log.id` of that export. |

- **Key**: unique (`ticker`, `frequency`, `period_key`).
- **Upsert rule** (FR-016, FR-017, R6): when the key exists and the incoming `export_date` is on or
  after the stored one, update only the columns the incoming file provides, then `obs_date`,
  `export_date` and `ingest_id`. When the incoming export is older, leave the row unchanged.
- **Counting**: a row is *added* when the key is new, *changed* when any value or `obs_date`
  differs, and *unchanged* otherwise. Unchanged rows keep their old `export_date` and `ingest_id`,
  so a re-drop changes nothing at all.

### `series`

One row per ticker and frequency, kept up to date in the same transaction as the observations.

| Field | Type | Rules |
|---|---|---|
| `ticker`, `frequency` | TEXT | Key. |
| `first_date`, `last_date` | TEXT | Earliest and latest `obs_date` stored (FR-018). |
| `row_count` | INTEGER | Rows stored. |
| `metrics_seen` | TEXT | Comma list of metrics any accepted file has provided, e.g. `pe` for NVDA (R9). |
| `last_ingested_at` | TEXT | UTC timestamp of the last accepted file for this series (FR-018). |
| `last_export_date` | TEXT | Latest export date seen. |

### `ingest_log`

One row per file per run, including rejected and skipped files (FR-019). Append-only. Written
outside the observation transaction for rejected and skipped files, inside it for accepted ones.

| Field | Type | Rules |
|---|---|---|
| `id` | INTEGER | Primary key. |
| `run_id` | TEXT | Same value for all files in one run (UTC timestamp plus a random suffix). |
| `logged_at` | TEXT | UTC timestamp. |
| `file_name` | TEXT | Name as found in the inbox. |
| `moved_to` | TEXT, null | Final file name after the move, which may carry a ` (2)` suffix. Null if skipped or the move failed. |
| `outcome` | TEXT | `accepted`, `rejected` or `skipped`. |
| `reason` | TEXT, null | Rejection or skip reason, with row and column (FR-009, FR-010). |
| `ticker`, `frequency` | TEXT, null | Null when the file was rejected before they were known. |
| `export_date` | TEXT, null | From the file name, or the ingest date (R6). |
| `export_date_source` | TEXT, null | `filename` or `ingest_time`. |
| `metrics_found` | TEXT, null | Comma list (`pb,pe,ps`). |
| `first_date`, `last_date` | TEXT, null | Date range in the file. |
| `rows_in_file`, `rows_added`, `rows_changed`, `rows_unchanged` | INTEGER, null | Counts. |
| `missing_counts` | TEXT, null | JSON object per metric, e.g. `{"pe": 3}`. |
| `nonpositive_counts` | TEXT, null | JSON per metric: zero or negative values (FR-012). |
| `above_review_counts` | TEXT, null | JSON per metric: values above the review level. |
| `ignored_columns` | TEXT, null | JSON list of labels not recognised (FR-008). |
| `on_watchlist` | INTEGER, null | 1, 0, or null when the watchlist was unavailable (FR-021). |

### `meta`

A key/value table. Holds `schema_version` (starting at `1`) so later features can migrate the
store safely.

## Watchlist (TOML)

The full file format and an example are in
[contracts/watchlist-format.md](contracts/watchlist-format.md). In memory it becomes:

### `Watchlist`

| Field | Type | Rules |
|---|---|---|
| `settings.review_level` | float | Default 200. Must be positive (FR-012). |
| `entries` | list of `WatchlistEntry` | Tickers must be unique, compared case-insensitively. |

### `WatchlistEntry`

| Field | Type | Rules |
|---|---|---|
| `ticker` | str | Plain ticker (`BRK.B`, `SPX`). Required. |
| `name` | str | As in the sheet (`苹果(APPLE)`). Required. |
| `wind_code` | str, optional | Original code (`AAPL.O`). |
| `type` | `stock` \| `index` | Required. |
| `bands` | map metric → `BandSet` | Zero or more (FR-025). |
| `target_multiples` | map metric → list of float | Optional, each positive (FR-031). The seed adds the targets listed in brief §12. |
| `ceilings` | map metric → float | Optional, each positive (FR-012). |
| `not_meaningful` | list of metric | Metrics the owner treats as not meaningful (FR-012, FR-027). |
| `review` | list of str | Review notes left by the seed. The owner deletes them once handled. |
| `notes` | str, optional | Free text. |

### `BandSet`

| Field | Type | Rules |
|---|---|---|
| `opportunity` | float, optional | 机会值, the cheap line. |
| `watch` | float, optional | 关注值, the middle line. |
| `danger` | float, optional | 危险值, the expensive line. |
| `opportunity_alt`, `watch_alt`, `danger_alt` | float, optional | Bracketed second values (FR-026, RACE). |

At least one of the three main values must be present. If any is absent, the seed adds an
"incomplete bands" review note. If the present values are not in increasing order, the seed adds
an "out of order" review note (FR-028); loading the file does not reject either case.

### Validation on load (FR-032)

Each error names the entry ticker and the field. Errors:

- duplicate ticker;
- unknown `type`;
- unknown metric key in `bands`, `target_multiples`, `ceilings` or `not_meaningful`;
- a non-numeric value;
- a non-positive ceiling or target multiple;
- a non-positive `review_level`;
- missing `ticker`, `name` or `type`.

Review notes are informational and never errors.

## Seed-time records (not stored)

### `SheetRow`

The parsed form of one Wind row: `wind_code`, `name`, current values `pe`, `pb`, `ps` (each may
be missing or non-numeric text), and nine band cells as raw text. Current values are used only to
create review notes and `not_meaningful` marks (FR-027) and are then discarded (FR-029).

### Wind code conversion (FR-024)

| Wind code | Ticker | Type |
|---|---|---|
| `XXX.O`, `XXX.N` | `XXX` | stock |
| `BRK_B.N` | `BRK.B` (any `_` becomes `.`) | stock |
| `XXX.GI` (for example `SPX.GI`, `NDX.GI`, `DJI.GI`, `RUI.GI`, `SOX.GI`) | `XXX` | index |
| anything else | unchanged, plus review note "unknown Wind suffix" | stock |

### Band cell parsing (FR-026)

A cell is read as one of the following. Both ASCII `()` and full-width `（）` brackets are accepted.

| Cell | Result |
|---|---|
| A number | the value |
| `"<number>（<number>）"` | the value plus an alternate, and a review note |
| Blank | absent |
| Anything else | absent, plus a review note quoting the cell |

### Merging the two sheets (FR-030)

- Stock-sheet rows come first.
- Index-sheet rows add entries only for tickers not already present (DJI, RUI, SOX).
- For SPX and NDX the stock-sheet entry is kept. If the index sheet's name differs, the stock
  sheet's name wins.
- Expected result for today's sheets: 39 entries and 37 band sets (SC-005).

## State transitions

```text
Export file:   inbox ──(validated OK, committed)──▶ processed
                     ──(validation failed)────────▶ rejected
                     ──(not .csv)─────────────────▶ stays in inbox (skipped)
                     ──(committed, move failed)───▶ stays in inbox; next run is a no-op and moves it

Watchlist:     absent ──seed──▶ present
               present ──seed (no --replace)──▶ unchanged; the owner is told
               present ──seed --replace──▶ old file kept as watchlist.toml.bak-<timestamp>, new file written
```
