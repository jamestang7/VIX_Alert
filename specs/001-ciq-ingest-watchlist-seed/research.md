# Research: Capital IQ CSV Ingest and Watchlist Seed

**Feature**: 001-ciq-ingest-watchlist-seed | **Date**: 2026-12-07

Each section records a decision, why it was made, and what else was considered. Facts about the
input files come from reading the real samples in `sample_data/` (see the spec's "Sources read").

## R1. Storage engine

- **Decision**: SQLite through Python's built-in `sqlite3`, one database file at
  `data/store/market.db`.
- **Rationale**:
  - No new dependency (Principle VI).
  - Transactions give the all-or-nothing rule per file (FR-003) for free.
  - `INSERT … ON CONFLICT … DO UPDATE` and unique keys give idempotent upserts (FR-016, FR-017).
  - The ingest log (FR-019) and series metadata (FR-018) fit as tables in the same file.
  - Size is trivial: about 40 tickers × 1,300 daily rows × 2 frequencies ≈ 100k rows.
  - Later features read it with `pandas.read_sql_query` with no extra tooling.
- **Alternatives considered**:
  - *Parquet files*: need `pyarrow` (large dependency), no transactions, and upsert means
    rewriting whole files.
  - *CSV per ticker*: no transactions and no types; easy to corrupt halfway through a write.
  - *DuckDB*: capable, but a new dependency with no need SQLite does not already meet.

## R2. Watchlist file format and how to write it

- **Decision**: TOML. Read with the standard library's `tomllib` (Python 3.11+). The seed writes
  the file with a small purpose-built writer: every string is emitted with
  `json.dumps(..., ensure_ascii=False)`, whose escaping is valid TOML basic-string syntax. The seed
  then re-reads its own output with `tomllib` and compares it with what it meant to write, and
  refuses to save on any mismatch.
- **Rationale**:
  - Zero new dependencies for reading or writing.
  - TOML supports comments, so the seed can write the review list as comments at the top of the
    file, where the owner will see it while editing.
  - The file's shape is fixed and small, so a general-purpose TOML writer is not needed.
  - Chinese names are stored as UTF-8 text without escaping, so the file stays readable.
- **Alternatives considered**:
  - *YAML (PyYAML)*: a new dependency; loading untrusted YAML needs care; round-tripping loses
    comments.
  - *`tomli-w`*: small and fine, but not needed given the self-check above. Revisit if the format
    grows.
  - *JSON*: no comments, poor for hand editing.

## R3. Reading the Wind `.xlsx` sheets

- **Decision**: Add `openpyxl` as a runtime dependency, opened in read-only, values-only mode.
- **Rationale**:
  - It's the standard pure-Python `.xlsx` reader, and pandas' own `read_excel` uses it.
  - It handles shared strings, inline strings, rich text and number formats correctly. A
    hand-written ZIP/XML reader would have to reimplement all of that.
  - It's only imported by the seed command, so ingest does not pay its import cost.
  - Principle VI justification: the current stack (pandas, numpy, stdlib) cannot read `.xlsx`
    without it.
- **Alternatives considered**:
  - *Stdlib `zipfile` + XML parsing*: proven to work on both sample sheets during research, but
    fragile against Wind format changes (rich-text cells, number styles). Not worth maintaining.
  - *`pandas.read_excel`*: still needs `openpyxl`, and hides cell-level errors the review list
    needs.
  - *Ask the owner to save as CSV*: an extra manual step every seed, and loses nothing important,
    but the brief names the `.xlsx` as the input.

## R4. Parsing the Capital IQ CSV

- **Decision**: Use the standard `csv` module with `encoding="utf-8-sig"` (drops the byte-order
  mark), not `pandas.read_csv`. Process row by row, then build typed records.
- **Header handling**:
  - Strip whitespace, then strip literal surrounding `"` characters. The triple-quoted header
    cells (`"""NFLX | Price/ Book (LTM)(x)"""`) arrive from `csv` as `"NFLX | Price/ Book (LTM)(x)"`.
  - Match each label with one regular expression (tested against every header in the four
    samples in `sample_data/`):
    `^(?P<ticker>[^|]+?) \| (?P<field>.+?)(?: \((?P<freq>Daily|Weekly)\))?(?:\((?P<unit>[^)]*)\))?$`,
    then map `field` through a fixed table:

    | field text | stored as |
    |---|---|
    | `Share Price - Close` or `Share Price` | `close` |
    | `Share Price - Open` / `- High` / `- Low` | `open` / `high` / `low` |
    | `Volume` (label has no unit bracket) | `volume` |
    | `Price/ EPS (LTM)` | `pe` |
    | `Price/ Book (LTM)` | `pb` |
    | `Price/ Sales (LTM)` | `ps` |

    Volume labels have no `($)`/`(x)` suffix (`NFLX | Volume (Daily)`), so the unit is optional.
    Multiples carry no frequency (`Price/ Book (LTM)(x)`): frequency comes only from the price and
    volume labels, which must all agree (FR-007). The exact pattern is pinned by fixture tests,
    not by this document.
  - Labels that match the ticker pattern but not the table are listed as ignored columns. Labels
    with no ` | ` (other than `Pricing Date`) are also ignored and listed.
- **Rationale**:
  - The spec requires row and column numbers in every error message (FR-009, FR-010). `csv`
    gives exact positions; `read_csv` coerces silently and loses them.
  - Files are small (≤ ~1,300 rows), so speed is not a concern.
  - It avoids pandas 3.0's changed defaults (copy-on-write, new string dtype) in the validation
    path entirely.
- **Alternatives considered**: `pandas.read_csv(thousands=",", na_values=[...])`. Shorter, but
  it would turn a stray text cell into NaN without saying where, which breaks Principle II.

## R5. Dates and weekly periods

- **Decision**:
  - Parse dates strictly with `datetime.strptime(value, "%m/%d/%Y")`. Zero-padded and unpadded
    months and days both parse.
  - Each observation gets a `period_key`: the ISO date for daily rows, and the ISO week
    (`2026-W48`, Monday to Sunday, from `date.isocalendar()`) for weekly rows.
  - The unique key is (ticker, frequency, period_key).
  - In one weekly file, two rows in the same ISO week mean rejection ("rows N and M fall in the
    same week").
- **Rationale**: this makes the partial-week rule (FR-015) an ordinary upsert. A newer export's
  full-week row (2026-12-04) and an older partial row (2026-11-30) share the key `2026-W49`, so the
  newer one replaces the older one, including its date.
- **Checked against the samples**: MSFT 2026-11-30 (Monday) is week W49 and 2026-11-27 is W48.
  NVDA 2026-11-17 (Tuesday) is W47 and 2026-11-13 is W46. No sample has two rows in one week.
- **Alternatives considered**: storing by date and cleaning up partial weeks afterwards. More
  moving parts and a window where duplicates exist.

## R6. Which export wins on overlap

- **Decision**:
  - Every file gets an export date: from the file name pattern
    `^(?P<name>.+)_Chart_(?P<mm>\d{2})_(?P<dd>\d{2})_(?P<yyyy>\d{4})(?: \(\d+\))?\.csv$`, or the
    ingest timestamp if the name does not match.
  - Each stored observation keeps the export date and ingest-log id of the file that last set it.
  - On conflict:

    | Incoming export date vs stored | Result |
    |---|---|
    | Later or equal | Update the columns the incoming file provides |
    | Earlier | Leave the row unchanged; only new period keys are added |

  - Columns the incoming file does not have are never touched. An NVDA P/E-only export never
    erases P/B stored from a fuller export.
  - A `NM`/blank cell in a newer file does set the value to missing; that counts as a change.
  - The counts (added, changed, unchanged) compare old and new values with exact equality on
    the stored decimal.
- **Rationale**: Capital IQ restates LTM multiples after earnings revisions, so the newest export
  is the best source (spec Assumptions). Column-wise updates keep partial exports from destroying
  data.
- **Alternatives considered**: always last-ingested wins (an accidental re-drop of an old file
  would roll data back); first wins (restatements never land).

## R7. Number storage and comparison

- **Decision**: Store prices and multiples as SQLite `REAL` parsed from the text after removing
  thousands separators. Store volume as `INTEGER`.
- **Rationale**: Capital IQ prints at most 2 decimals for prices and multiples. Parsing the same
  text twice always gives the same float, so "unchanged" detection is exact for re-drops (FR-016).
  Statistics in feature 002 work in floats anyway.
- **Alternatives considered**: storing decimal text. Exact, but every later read would need
  conversion; no benefit for this data.

## R8. "Not meaningful" values

- **Decision**:
  - Storage keeps raw values only.
  - "Not meaningful" is worked out when data is read, by one function, `classify(value, metric,
    ceilings, marks)`:
    - zero or negative → not meaningful;
    - above the owner's ceiling for that ticker and metric → not meaningful;
    - metric marked not meaningful for that ticker in the watchlist → not meaningful;
    - otherwise → normal.
  - Ingest uses the same function only to count values for the log, including values above the
    review level.
- **Rationale**: FR-012 requires that changing a ceiling or mark applies to stored history
  without re-ingesting. Storing flags would make them stale the moment the owner edits the
  watchlist.
- **Alternatives considered**: storing a flag column and rewriting it when the watchlist changes.
  That's two sources of truth.

## R9. Missing versus not provided

- **Decision**: a missing value is SQL `NULL` in the observation row. Whether a metric was
  *provided* by a file is recorded in that file's ingest-log record (`metrics_found`). Per
  series, `series.metrics_seen` lists every metric any accepted file has provided.
- **Rationale**: Story 1 scenario 3 asks that NVDA's absent P/B is reported as "not provided"
  rather than "missing". That is a fact about the file, so it belongs in the log and series
  metadata, not repeated on every row.

## R10. Run order, atomicity and moving files

- **Decision**: for each file, in name order:
  1. Read and validate it fully in memory.
  2. If rejected: write the log record, then move the file to `rejected/`.
  3. If accepted: in **one transaction**, upsert the observations, update the series row and
     write the log record. Commit, then move the file to `processed/`.
  - Move collisions append ` (2)`, ` (3)` and so on before the extension (FR-004).
  - Non-`.csv` files, including `.crdownload` and `.tmp`, are skipped and never moved.
- **Failure between commit and move**: the file stays in the inbox. The next run re-ingests it as
  a no-op (0 changes) and moves it. This is safe because of FR-016.
- **Rationale**: matches FR-003 and FR-004 and keeps every failure recoverable by re-running.

## R11. Configuration

- **Decision**:
  - Settings come from environment variables, then command-line flags, with defaults relative to
    a project home directory. The home is `MARKET_DASH_HOME`, defaulting to the current working
    directory.
  - Variables: `MARKET_DASH_INBOX`, `MARKET_DASH_PROCESSED`, `MARKET_DASH_REJECTED`,
    `MARKET_DASH_STORE`, `MARKET_DASH_WATCHLIST` (default `config/watchlist.toml`) and
    `MARKET_DASH_SAMPLE_DATA` (default `sample_data`, used by tests).
  - Relative paths resolve against the home directory, using `pathlib` only. There are no
    Windows-specific paths.
  - No `.env` loading in this feature. `python-dotenv` arrives with the secrets in feature 004,
    and this feature has no secrets.
- **Rationale**: Principle IV (configuration from the environment, ready for a later cloud move)
  with no new dependency.

## R12. Command-line interface

- **Decision**:
  - A new console script, `market-dash`, built with `argparse`. Subcommands: `ingest`,
    `seed-watchlist`, `log` and `check-watchlist`.
  - `vix-alert` is untouched.
  - Exit codes: 0 when everything succeeded or there was nothing to do; 1 when at least one file
    was rejected or the watchlist has errors; 2 for usage or configuration errors.
- **Rationale**: the spec requires a single on-demand command (FR-002) and a readable summary
  (FR-020). argparse is already the pattern in `vix_alert/cli.py`.
- **Alternatives considered**: `click` or `typer` (new dependencies for four subcommands); adding
  subcommands to `vix-alert` (forbidden by Principle III).

## R13. Python version pin and packaging

- **Decision**:
  - Set `requires-python = ">=3.12"` and add a `.python-version` file containing `3.12`.
  - Add `src/market_dash` to the hatch wheel package list.
  - Add `openpyxl` to the runtime dependencies, and `pytest` to the `dev` dependency group.
  - Run all of it through `uv`.
- **Principle III check**: raising `requires-python` changes install metadata, not `vix_alert`
  behaviour. Nothing in `vix_alert` uses 3.10/3.11-only behaviour. The `vix-alert` command's
  output and the `VIXAnalyzer` API stay identical; regression tests confirm this before and
  after.
- **Note**: the environment already has pandas 3.0.2 and Python 3.12.13.

## R14. Regression tests for `vix_alert`

- **Decision**:
  - Write the tests first, before any other change (Principle III).
  - Patch `VIXAnalyzer.fetch_data`'s sources so the tests run offline: monkeypatch
    `_fetch_from_yahoo` to return a fixed, made-up close-price series. Also patch the other two
    sources so they fail loudly if reached.
  - Snapshot the outputs: `get_summary()` text, `to_dict()` keys and values,
    `get_current_level()` for each of the six bands, and the `vix-alert` / `vix-alert --json`
    output captured from `main()`.
  - Also test that the fallback order (yfinance → Stooq → Yahoo direct) is unchanged, by making
    each source fail in turn.
- **Rationale**: pins every behaviour Principle III protects with data that is safe to commit.

## R15. Test data strategy

- **Decision**:
  - Committed hand-made fixtures in `tests/fixtures/ciq/` copy each real layout with made-up
    tickers and values (`ZZZ`, `QQQX`):
    - daily with open/high/low/close/volume and all three multiples;
    - weekly with volume before the multiples;
    - P/E-only with the `Share Price (Weekly)` label;
    - a partial-week variant.
    - Each keeps the byte-order mark, triple-quoted labels and the missing final newline.
  - Broken variants cover each rejection in SC-003: bad date, future date, duplicate date, same
    week twice, mixed tickers, mixed frequencies, missing close, no multiples, non-numeric cell,
    empty file and header only.
  - Variants for accepted-with-warnings cases: `NM`/`NA`/blank/`-` cells, a negative P/E, and a
    value above the review level.
  - A small hand-made `.xlsx` for the seed is generated inside the tests with `openpyxl`, rather
    than committed as a binary. It copies the Wind headers, a dual-value cell, two-metric bands,
    no bands, a negative value and a footer row.
  - Real-data tests read `sample_data/` (location from `MARKET_DASH_SAMPLE_DATA`) and skip with
    the missing file's name when absent. They check SC-001's row counts and latest values, and
    SC-005's 39 entries and 37 band sets.
- **Rationale**: constitution v2.2.0 test rules; no licensed data in the public repo.

## R16. Ingest performance (SC-004)

- **Estimate**: 40 files × ~1,260 rows ≈ 50k rows. Parsing with `csv` plus one `executemany`
  upsert per file inside a transaction should take seconds, well under the 1-minute target.
- **Validation**: a test generates 40 synthetic five-year daily files and times the ingest
  (marked `slow`, run in the done gate).

## Open items carried forward

None block this feature.

- The two percentile columns in the index sheet have unlabelled windows. They're not used here;
  revisit in feature 005.
- The NVDA sample is only in Downloads. The real-data test for the P/E-only layout skips until
  the owner copies it into `sample_data/`. The hand-made fixture covers the layout either way.
