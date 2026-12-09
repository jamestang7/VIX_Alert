---

description: "Task list for feature 001: Capital IQ CSV ingest and watchlist seed"
---

# Tasks: Capital IQ CSV Ingest and Watchlist Seed

**Input**: Design documents from `specs/001-ciq-ingest-watchlist-seed/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/ (cli.md,
ciq-export-format.md, watchlist-format.md, store-api.md), quickstart.md

**Tests**: Included. The constitution (v2.2.0) requires them: Principle I, Principle III's
regression tests, and the test gate. Within each story, write the tests first and confirm they
fail before implementing.

**Organization**: Tasks are grouped by user story so each story can be implemented and tested on
its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an incomplete task)
- **[Story]**: The user story the task belongs to (US1–US4 from spec.md)
- Field rules are cited as `data-model.md` + `table.field` or `Entity.field`; the data model is
  the canonical source.

## Path Conventions

Single project, `src/` layout (plan.md "Project Structure"): `src/market_dash/`, `tests/`,
`config/`. `src/vix_alert/` MUST NOT be edited by any task (Principle III, FR-033).

## Ground rules for every task

- **Privacy**: never copy anything from `sample_data/` into a tracked path. Committed fixtures
  and examples use made-up tickers (`ZZZ`, `QQQX`, `AAAA`…) and made-up values (FR-036, FR-037).
- **Commands**: run everything through `uv` (`uv run pytest`, `uv add`).
- **Network**: no task adds network calls (FR-034).

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Pin the current `vix_alert` behaviour first, then prepare the project.

- [X] T001 Add pytest to the dev dependency group with `uv add --dev pytest`. This updates `pyproject.toml` and `uv.lock`. Change nothing else yet.
- [X] T002 Write the offline regression tests for `vix_alert` in `tests/regression/test_vix_alert.py`, following research.md R14:
  - Monkeypatch `VIXAnalyzer._fetch_from_yahoo` to return a fixed, made-up close series. Make `_fetch_from_stooq` and `_fetch_from_yahoo_direct` raise if reached.
  - Snapshot `calculate_statistics()`/`to_dict()` keys and values, the `get_summary()` text, and `get_current_level()` for all six levels (build series that land in each).
  - Snapshot `vix_alert.cli.main()` output for the default call and `--json` via `capsys`/`monkeypatch` of `sys.argv`.
  - Test the fallback order: yfinance fails → Stooq used; both fail → Yahoo direct used; all fail → `RuntimeError` listing all three.
- [X] T003 Run `uv run pytest tests/regression -q` against the unchanged code and confirm everything passes. Record in the PR or commit message that this was green before any other change.
- [X] T004 Pin Python 3.12 (research.md R13): set `requires-python = ">=3.12"` in `pyproject.toml` and create `.python-version` containing `3.12`.
- [X] T005 Update `pyproject.toml` (research.md R3, R12, R13):
  - add `openpyxl` with `uv add openpyxl`;
  - add the script `market-dash = "market_dash.cli:main"`;
  - set `[tool.hatch.build.targets.wheel] packages = ["src/vix_alert", "src/market_dash"]`;
  - add `[tool.pytest.ini_options]` with `testpaths = ["tests"]`, `pythonpath = ["src"]`, and a `slow` marker.

  Commit `uv.lock` with it.
- [X] T006 [P] Append to `.gitignore`: `data/`, `config/watchlist.toml` and `config/watchlist.toml.bak-*` (constitution IV, FR-035, FR-037). `sample_data/` is already there; leave it.
- [X] T007 [P] Create the package skeleton with empty modules and docstrings: `src/market_dash/__init__.py`, `src/market_dash/ingest/__init__.py`, `src/market_dash/watchlist/__init__.py` and `src/market_dash/valuation/__init__.py`.
- [X] T008 [P] Create `tests/conftest.py` with:
  - a `project_home` fixture: a tmp dir with `MARKET_DASH_HOME` set and inbox, processed, rejected and store paths beneath it;
  - a `sample_data_dir` fixture that reads `MARKET_DASH_SAMPLE_DATA` (default `<repo>/sample_data`);
  - a `require_sample(name)` helper that calls `pytest.skip` with the missing file's name when it is absent (FR-036).
- [X] T009 Re-run `uv run pytest tests/regression -q` after T004–T008 and confirm it is still green (Principle III).

**Checkpoint**: tooling is ready and `vix_alert` behaviour is pinned.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: configuration, the store schema, the quality rule, watchlist loading and the CLI
shell. Every story needs these.

**⚠️ CRITICAL**: no user-story work starts until this phase is complete.

- [X] T010 [P] Implement `Settings` and `load_settings()` in `src/market_dash/config.py`, per contracts/store-api.md and research.md R11: environment variables `MARKET_DASH_HOME/INBOX/PROCESSED/REJECTED/STORE/WATCHLIST/SAMPLE_DATA`, then overrides, then relative paths resolved against home with `pathlib` only. No disk access. Unit tests in `tests/unit/test_config.py`: defaults, env override, explicit override, relative and absolute paths.
- [X] T011 [P] Implement `Quality`, `classify()` and `above_review_level()` in `src/market_dash/valuation/quality.py`, following the five ordered rules in contracts/store-api.md (FR-012, research.md R8). They read `WatchlistEntry.not_meaningful` and `WatchlistEntry.ceilings` (`data-model.md`). Unit tests in `tests/unit/test_quality.py`: None, NaN, 0, negative, exactly at the ceiling (OK), above the ceiling, metric marked not meaningful, `entry=None`, and the review-level boundary.
- [X] T012 Implement the schema and `open_store()` in `src/market_dash/store.py`. Create the tables `observation`, `series`, `ingest_log` and `meta` with the columns, types and nullability in `data-model.md`:
  - `observation`: `ticker`, `frequency`, `period_key`, `obs_date`, `close` NOT NULL, `open`/`high`/`low`/`volume`/`pe`/`pb`/`ps` nullable, `export_date`, `ingest_id`; UNIQUE(`ticker`, `frequency`, `period_key`);
  - `series`: all fields;
  - `ingest_log`: all fields;
  - `meta.schema_version` = `1`.

  Also: CHECK constraints for `observation.frequency` ∈ {daily, weekly} and `ingest_log.outcome` ∈ {accepted, rejected, skipped}; create parent folders; refuse to open a store with an unknown `meta.schema_version`; and `Store.close()`. Unit tests in `tests/unit/test_store.py` for schema creation, reopening, constraints, and the version check.
- [X] T013 Implement the `Watchlist`, `WatchlistEntry` and `BandSet` frozen dataclasses and `load_watchlist()`/`WatchlistError` in `src/market_dash/watchlist/model.py`. Parse TOML with `tomllib` using the shape in contracts/watchlist-format.md. Apply every rule under "Validation on load (FR-032)" in `data-model.md` to:
  - `Watchlist.settings.review_level` (default 200) and `Watchlist.entries` (case-insensitive unique tickers);
  - `WatchlistEntry.ticker`, `.name`, `.wind_code`, `.type`, `.bands`, `.target_multiples`, `.ceilings`, `.not_meaningful`, `.review`, `.notes`;
  - `BandSet.opportunity`, `.watch`, `.danger`, `.opportunity_alt`, `.watch_alt`, `.danger_alt` (at least one main value present).

  Collect every problem before raising. Messages read `entry "<T>": <field>: <problem>`.
- [X] T014 [P] Write unit tests for T013 in `tests/unit/test_watchlist_model.py`: a valid file; each error type listed in data-model.md; several errors reported together; an incomplete or out-of-order band set loads without error.
- [X] T015 [P] Create `config/watchlist.example.toml` matching the example in contracts/watchlist-format.md exactly (made-up tickers AAAA…EEEE and IDXA, made-up values). Add a test in `tests/unit/test_watchlist_model.py` that it loads with 6 entries and 0 errors (constitution test gate).
- [X] T016 Create the CLI shell in `src/market_dash/cli.py`: `argparse` with subcommands `ingest`, `log`, `seed-watchlist` and `check-watchlist`, each a stub; common path flags mapped onto `load_settings` overrides; text output to stdout and errors to stderr; exit codes 0/1/2 as in contracts/cli.md; `main()` for the console script. Confirm `uv run market-dash --help` works.

**Checkpoint**: the foundation is ready; user stories can begin.

---

## Phase 3: User Story 1 - Ingest Capital IQ exports from the drop folder (Priority: P1) 🎯 MVP

**Goal**: valid exports in the inbox are parsed, stored in ascending date order, moved to
`processed/`, and summarised one line per file.

**Independent Test**: put the sample exports (or the hand-made good fixtures) in an empty inbox
and run `market-dash ingest`. Storage then holds the expected series, row counts and latest
values, and the inbox is empty (spec US1, SC-001).

### Tests for User Story 1 ⚠️ (write first; must fail)

- [X] T017 [P] [US1] Create the good-layout fixtures in `tests/fixtures/ciq/` with the generator script `tests/fixtures/ciq/_make_fixtures.py` (commit both). Use made-up tickers and values and copy every quirk in contracts/ciq-export-format.md: byte-order mark, triple-quoted multiple and volume labels, unquoted price labels, no final newline, quoted volumes with thousands separators, newest-first rows. Files (names follow the `_Chart_MM_DD_YYYY` pattern):
  - `Zeta Corp_Chart_11_30_2026.csv`: ZZZ, daily, OHLC + volume after the multiples, P/B, P/E, P/S, about 30 rows;
  - `Zeta Corp_Chart_11_30_2026 (1).csv`: ZZZ, weekly, same day — this covers the name clash;
  - `Quux Inc_Chart_11_27_2026.csv`: QQQX, weekly, volume before the multiples;
  - `Pe Only Co_Chart_11_17_2026.csv`: PEO, weekly, `Share Price (Weekly)($)` + volume + P/E only.
- [X] T018 [P] [US1] Write parser unit tests in `tests/unit/test_ciq_csv.py` for the good fixtures:
  - ticker from the labels, not the file name;
  - frequency detected;
  - `metrics_found`;
  - the header pattern and field map from research.md R4, including the `Share Price` label variant;
  - the export date and `export_date_source` from the file name, including the ` (1)` suffix (research.md R6);
  - thousands separators removed;
  - ascending output order;
  - `period_key` as an ISO date for daily rows and an ISO week (`2026-W48`) for weekly rows (research.md R5).
- [X] T019 [P] [US1] Write the happy-path integration test in `tests/integration/test_ingest_runner.py`. Ingest the four good fixtures into `project_home`, then assert:
  - stored rows per series;
  - the latest row values;
  - P/E-only series have `series.metrics_seen` == `pe`;
  - ZZZ daily and ZZZ weekly are separate series;
  - all files are in `processed/`;
  - the inbox is empty;
  - one `ingest_log` row per file with outcome `accepted`.
- [X] T020 [P] [US1] Write a CLI test for `market-dash ingest` text output in `tests/integration/test_cli.py`: the block format in contracts/cli.md, the "(pb, ps not provided)" wording for the P/E-only file, the summary line, exit code 0, and `--json` giving the same facts.

### Implementation for User Story 1

- [X] T021 [US1] Implement the happy-path parser in `src/market_dash/ingest/ciq_csv.py`, returning a `ParsedExport`:
  - read with `csv` and `encoding="utf-8-sig"`; clean the labels;
  - apply the R4 header pattern and field map; detect ticker and frequency;
  - parse dates strictly with `%m/%d/%Y`;
  - parse numbers, mapping blank/`NM`/`NA`/`-` to None;
  - compute `period_key`; sort ascending;
  - take the export date from the file name, falling back to ingest time.

  Values fill `observation.ticker`, `observation.frequency`, `observation.period_key`, `observation.obs_date`, `observation.close`, `observation.open`/`high`/`low`, `observation.volume` (int) and `observation.pe`/`pb`/`ps` (`data-model.md`). This task does only enough validation to tell good from bad; the full rejection rules are T033.
- [X] T022 [US1] Implement `Store.write_export(parsed, log_fields) -> IngestCounts` in `src/market_dash/store.py`. In one transaction:
  - insert new `observation` rows, setting `observation.export_date` and `observation.ingest_id` (`data-model.md`);
  - insert or update `series.first_date`, `series.last_date`, `series.row_count`, `series.metrics_seen`, `series.last_ingested_at` and `series.last_export_date`;
  - insert the `ingest_log` row.

  Return added/changed/unchanged counts. In this story only new keys are inserted; conflict rules come in US3 (T042).
- [X] T023 [US1] Implement the runner in `src/market_dash/ingest/runner.py`:
  - create missing folders; list the inbox in name order;
  - skip non-`.csv` files and log them as `skipped`, never moving them;
  - parse each file and call `write_export`; after commit, move the file to `processed/` and set `ingest_log.moved_to`;
  - fill `ingest_log.run_id`, `logged_at`, `file_name`, `outcome`, `ticker`, `frequency`, `export_date`, `export_date_source`, `metrics_found`, `first_date`, `last_date` and `rows_in_file`/`rows_added`/`rows_changed`/`rows_unchanged` (`data-model.md`);
  - return a `RunResult` for the summary.

  Order of steps follows research.md R10.
- [X] T024 [US1] Implement `Store.series()`, `Store.series_info()` and `Store.load_series()` in `src/market_dash/store.py`, per contracts/store-api.md: `obs_date` as a `datetime64[ns]` index, float64 columns, `volume` as nullable `Int64`, ascending order, optional start and end. Check pandas 3.0 behaviour by asserting dtypes in `tests/unit/test_store.py`.
- [X] T025 [US1] Implement the watchlist check in the runner (`src/market_dash/ingest/runner.py`):
  - try `load_watchlist(settings.watchlist)` once per run;
  - set `ingest_log.on_watchlist` to 1/0, or null when the file is missing or invalid (`data-model.md`);
  - print a single warning line when it is unavailable (FR-021, FR-037);
  - pass `Watchlist.settings.review_level` (or the default 200) to the counting in T034.
- [X] T026 [US1] Wire up `market-dash ingest` in `src/market_dash/cli.py`: run the runner and print the text format from contracts/cli.md, including the "not provided" wording from `series.metrics_seen` vs `ingest_log.metrics_found`, or JSON with `--json`. Exit 0 when nothing was rejected.
- [X] T027 [US1] Write real-sample tests in `tests/integration/test_real_samples.py`, using `require_sample` so each skips when its file is absent. Ingest copies of the `sample_data/` exports in a tmp home and assert SC-001:

  | Series | Rows |
  |---|---|
  | DIS weekly | 260 |
  | DIS daily | 1,254 |
  | NFLX daily | 1,248 |
  | MSFT weekly | 261 |
  | NVDA weekly, if present | 261, P/E only |

  For each series, also assert that the latest stored row equals the first data row of the source file. Read the expected values from the file in the test rather than hard-coding them.

**Checkpoint**: US1 works on its own. This is the MVP: real exports can be loaded.

---

## Phase 4: User Story 2 - See and understand problem files and problem values (Priority: P1)

**Goal**: broken files are rejected whole, with row and column reasons, moved to `rejected/`
and logged. Missing, zero/negative and above-review values are stored as given and counted. The
log can be read with `market-dash log`.

**Independent Test**: ingest each broken fixture. Each is rejected with the reason from
contracts/ciq-export-format.md, nothing reaches `observation`, and `market-dash log --rejected`
shows it (SC-003, SC-006).

**Depends on**: US1's parser and runner (T021–T023).

### Tests for User Story 2 ⚠️ (write first; must fail)

- [X] T028 [P] [US2] Extend `tests/fixtures/ciq/_make_fixtures.py` to generate one broken file per rejection rule E1–E13 in contracts/ciq-export-format.md (`broken_e01_empty.csv` … `broken_e13_cell_count.csv`, including `broken_bad_date.csv` for quickstart step 6). Also generate three accepted-with-warnings files:
  - `warn_missing_tokens.csv`: blank, `NM`, `NA`, `-` and lower-case `nm` cells;
  - `warn_nonpositive.csv`: zero and negative P/E;
  - `warn_above_review.csv`: P/E values of 250 and 900.

  Also add `notes.crdownload` and `sheet.xlsx` as skip cases.
- [X] T029 [P] [US2] Write parser rejection tests in `tests/unit/test_ciq_csv.py`, one per rule E1–E13. Assert the exact reason text and the row/column numbering, which counts the header as row 1.
- [X] T030 [P] [US2] Write integration tests in `tests/integration/test_ingest_runner.py`:
  - rejected files land in `rejected/` and add 0 `observation` rows;
  - the `ingest_log` row carries the `reason`;
  - all-or-nothing: monkeypatch the store to fail partway through `write_export` and assert 0 rows from that file;
  - warning files are accepted, with missing values stored as NULL and zero/negative values stored as given;
  - `ingest_log.missing_counts`, `nonpositive_counts`, `above_review_counts` and `ignored_columns` hold the expected JSON;
  - skipped files stay in the inbox.
- [X] T031 [P] [US2] Write CLI tests in `tests/integration/test_cli.py`:
  - a `REJECTED` block with its reason and exit code 1;
  - note lines appear only for non-zero counts;
  - `SKIPPED` lines;
  - `market-dash log` default, `--rejected`, `--ticker`, `--run`, `--last` and `--json`.

### Implementation for User Story 2

- [X] T032 [US2] Add a `Rejection(reason)` result type to `src/market_dash/ingest/ciq_csv.py`, so the parser returns `ParsedExport | Rejection` and never raises for bad input.
- [X] T033 [US2] Implement all rejection rules E1–E13 in `src/market_dash/ingest/ciq_csv.py` with the exact reason formats in contracts/ciq-export-format.md. This covers:
  - E5: single ticker across labels;
  - E6: frequency agreement, using price and volume labels only (research.md R4);
  - E8: no future dates relative to the ingest day;
  - E9 and E10: duplicate dates and same-ISO-week rows;
  - E12: `observation.close` must not be missing in any row (`data-model.md`: `close` NOT NULL).

  Unknown `TICKER |` columns and unprefixed columns are listed as ignored, not rejected (FR-008).
- [X] T034 [US2] Compute per-metric counts during parsing in `src/market_dash/ingest/ciq_csv.py` and store them as JSON in `ingest_log.missing_counts`, `ingest_log.nonpositive_counts`, `ingest_log.above_review_counts` and `ingest_log.ignored_columns` (`data-model.md`):
  - missing: None values;
  - non-positive: `classify` with `entry=None`;
  - above review: `above_review_level` with the run's review level.
- [X] T035 [US2] Handle rejections in `src/market_dash/ingest/runner.py`: write the `ingest_log` row with `outcome` = `rejected` and `reason` outside any observation transaction, then move the file to `rejected/` and set `ingest_log.moved_to` (`data-model.md`). Set `ticker` and `frequency` when known, otherwise null.
- [X] T036 [US2] Implement `Store.ingest_log(last, rejected_only, ticker, run_id)` in `src/market_dash/store.py`, newest first, returning `IngestRecord` objects with every `ingest_log` field (contracts/store-api.md).
- [X] T037 [US2] Wire up `market-dash log` and extend the ingest output in `src/market_dash/cli.py`:
  - REJECTED and SKIPPED blocks;
  - note lines (`missing:`, `zero/negative:`, `above review level N:`, `ignored columns:`, `not on watchlist`, `watchlist unavailable`), shown only when non-zero;
  - exit code 1 if anything was rejected.

  Formats follow contracts/cli.md.

**Checkpoint**: US1 and US2 both work. No silent data problems (Principle II).

---

## Phase 5: User Story 3 - Re-dropping and refreshing exports is safe (Priority: P2)

**Goal**: identical re-drops change nothing; newer overlapping exports update values and add
dates; older exports never overwrite newer values; partial-week rows are replaced; move
collisions keep both files.

**Independent Test**: ingest a fixture, ingest it again, then ingest a newer and an older
overlapping variant. Stored rows and the added/changed/unchanged counts match spec US3 scenarios
1–5 after each step (SC-002).

**Depends on**: US1 (T021–T023).

### Tests for User Story 3 ⚠️ (write first; must fail)

- [X] T038 [P] [US3] Extend `tests/fixtures/ciq/_make_fixtures.py` with refresh variants of ZZZ:
  - a newer daily export (`_Chart_12_04_2026`) that adds 3 dates and changes 2 overlapping P/B values;
  - an older daily export (`_Chart_11_20_2026`) with different values on overlapping dates;
  - a newer P/E-only daily export (no P/B or P/S columns);
  - a newer export where one overlapping P/E cell is `NM`;
  - a weekly pair: an older file whose latest row is a Monday partial week, and a newer file with the Friday row of that same ISO week.
- [X] T039 [P] [US3] Write integration tests in `tests/integration/test_ingest_runner.py` for spec US3 scenarios 1–5:
  - a re-drop gives 0 added and 0 changed, with byte-identical rows, including unchanged `observation.export_date` and `observation.ingest_id`;
  - the newer export reports added=3 and changed=2;
  - the older export adds only missing dates and overwrites nothing;
  - the P/E-only newer export leaves the stored P/B and P/S untouched;
  - an `NM` in a newer file sets the value to NULL and counts as changed;
  - a partial week is replaced, leaving one row for that `period_key` dated on the Friday;
  - a name collision in `processed/` gives the second file a ` (2)` suffix, and the first is untouched.
- [X] T040 [P] [US3] Write a recovery test in `tests/integration/test_ingest_runner.py`: simulate a failed move after commit (monkeypatch the move to raise once). The file stays in the inbox, and the next run reports 0 changed and moves it (research.md R10).

### Implementation for User Story 3

- [X] T041 [US3] Implement collision-safe moves in `src/market_dash/ingest/runner.py`: try `name (2).ext`, `name (3).ext` and so on, never overwriting (FR-004). Record the final name in `ingest_log.moved_to` (`data-model.md`). On a move failure, leave the file in place, set `moved_to` to null and report it.
- [X] T042 [US3] Implement the conflict rules in `Store.write_export` in `src/market_dash/store.py`, following the upsert rule under `observation` in `data-model.md` and research.md R6:
  - Compare the incoming export date with the stored `observation.export_date`.
  - If the incoming one is the same or later: update only the columns the file provides (from `ingest_log.metrics_found` plus price and volume presence), then `observation.obs_date`, `observation.export_date` and `observation.ingest_id`.
  - If it is earlier: insert only keys that are not already stored.
  - Weekly rows conflict on `observation.period_key` (the ISO week), so a partial-week row is replaced including its `obs_date`.
- [X] T043 [US3] Implement exact added/changed/unchanged counting in `src/market_dash/store.py`. Compare old and new values per provided column plus `observation.obs_date`. Leave unchanged rows completely untouched, so a re-drop is byte-identical (FR-016, research.md R7). Recompute `series.first_date`, `series.last_date` and `series.row_count` from the table inside the transaction (`data-model.md`).

**Checkpoint**: US1–US3 work; refreshing data is safe.

---

## Phase 6: User Story 4 - Seed the watchlist and bands from the owner's sheet (Priority: P2)

**Goal**: a one-time `seed-watchlist` reads both Wind sheets and writes the local, git-ignored
`config/watchlist.toml`, with band sets, alternates, marks and review notes. It refuses to
overwrite without `--replace`. `check-watchlist` validates the file.

**Independent Test**: seed from small generated sheets, then compare the TOML with the sheet row
by row. With the real sheets present: 39 entries, 37 band sets (21/8/8) and a review list of
exactly CEG, INTC, MCD, RACE and TSLA (SC-005).

**Depends on**: Foundational (T013 watchlist model) only. It can be built in parallel with US1–US3.

### Tests for User Story 4 ⚠️ (write first; must fail)

- [X] T044 [P] [US4] Write Wind-sheet tests in `tests/unit/test_wind_sheet.py`. Build small `.xlsx` files in tmp with `openpyxl`; never commit binaries (research.md R15). Cover:
  - headers with Wind's multi-line parameter text (`市盈率PE(TTM)\n[交易日期] 最新收盘日\n[单位] 倍`);
  - band headers with full-width and with ASCII brackets;
  - a missing-header sheet (expect a stop listing the missing headers, FR-023);
  - a footer row `数据来源：Wind` and blank rows (ignored);
  - Wind code conversion for `.O`, `.N`, `BRK_B.N`-style underscores, any `.GI` → index, and an unknown suffix → unchanged plus a review note (data-model.md "Wind code conversion");
  - band cells: a number, `40（55）`, `40(55)`, blank, and junk text → absent plus a review note (data-model.md "Band cell parsing").
- [X] T045 [P] [US4] Write seed tests in `tests/integration/test_seed.py`, using generated sheets with made-up tickers that copy the real shapes:
  - one band set; two band sets; no bands; a dual-value row;
  - a row with a negative unbanded P/B → `WatchlistEntry.not_meaningful` == ["pb"] plus a review note;
  - a row with P/E 512 → a review note only, with no mark;
  - an incomplete band set → kept plus a review note;
  - an out-of-order band set → kept plus a review note;
  - index-sheet merge: two overlapping index codes are not duplicated, and the stock sheet's name wins (data-model.md "Merging the two sheets");
  - market-data columns (% change, current multiples, `低于机会值(%)`, `高于危险值(%)`) are absent from the output (FR-029);
  - the output passes `load_watchlist` with 0 errors;
  - refusal when the file exists (exit 1, file unchanged);
  - `--replace` keeps `<file>.bak-<timestamp>`;
  - `--dry-run` writes nothing;
  - a TOML round-trip mismatch (monkeypatched writer) means nothing is saved.
- [X] T046 [P] [US4] Write CLI tests in `tests/integration/test_cli.py` for `seed-watchlist` and `check-watchlist`:
  - the output format in contracts/cli.md;
  - exit codes 0/1/2;
  - the missing-watchlist message pointing to the example file and the seed (FR-037).
- [X] T047 [P] [US4] Add real-sheet tests to `tests/integration/test_real_samples.py` (skip when absent):
  - seed from both `sample_data/` sheets into tmp;
  - 39 entries (36 stock + 3 index) and 37 band sets, split pe 21 / pb 8 / ps 8;
  - the review list's tickers are exactly {CEG, INTC, MCD, RACE, TSLA};
  - only MCD is marked `not_meaningful` (pb);
  - every band value equals the sheet cell, read from the sheet in the test, so no real value is written into the repository.

### Implementation for User Story 4

- [X] T048 [US4] Implement the Wind sheet reader in `src/market_dash/watchlist/wind_sheet.py`:
  - open with `openpyxl.load_workbook(read_only=True, data_only=True)` and use the first sheet;
  - find header columns by prefix or exact label (normalising full-width vs ASCII brackets and dropping parameter lines after the first line), as FR-023 requires;
  - stop with the list of missing headers;
  - return `SheetRow` records (data-model.md "Seed-time records") for rows with a non-empty `证券代码`.

  The index sheet needs only `证券代码`, `证券简称` and `市盈率PE(TTM)`.
- [X] T049 [US4] Implement `wind_to_ticker()` and `parse_band_cell()` in `src/market_dash/watchlist/wind_sheet.py`, exactly as the tables in data-model.md "Wind code conversion" and "Band cell parsing" say. They produce `WatchlistEntry.ticker`, `WatchlistEntry.wind_code` and `WatchlistEntry.type`, and `BandSet.opportunity`/`watch`/`danger` plus `BandSet.opportunity_alt`/`watch_alt`/`danger_alt` (`data-model.md`). Each returns review notes alongside its values.
- [X] T050 [US4] Implement entry building in `src/market_dash/watchlist/seed.py`:
  - one `BandSet` per metric with any filled band cell (FR-025);
  - review notes for no bands, incomplete bands, out of order, dual values and unknown suffix;
  - current values used only for marks and notes, then discarded (FR-027, FR-029): zero/negative → add the metric to `WatchlistEntry.not_meaningful` plus a note; above `Watchlist.settings.review_level` → a note only;
  - merge the index sheet (FR-030), using the order and name-precedence rules in data-model.md;
  - fill `WatchlistEntry.review` (`data-model.md`).
- [X] T051 [US4] Implement the target-multiples input for FR-031 in `src/market_dash/watchlist/seed.py` and `src/market_dash/cli.py`: a repeatable `--target TICKER:METRIC=V1[,V2…]` option on `seed-watchlist` that fills `WatchlistEntry.target_multiples` (`data-model.md`), with values that must be positive. The owner passes the brief §12 targets on the command line, so no owner value is written into source code (FR-037). Add the option to `contracts/cli.md` and to quickstart step 3.
- [X] T052 [US4] Implement the TOML writer in `src/market_dash/watchlist/seed.py` (research.md R2):
  - a header comment naming the source sheets and the seed date;
  - `[settings]`, then one `[[entry]]` per entry in seed order with `[entry.bands.<metric>]` subtables;
  - strings via `json.dumps(ensure_ascii=False)`; floats always with a decimal point;
  - UTF-8 without a byte-order mark.

  Re-read the text with `tomllib`, compare it with the intended data, and refuse to save on any mismatch. The output shape must match contracts/watchlist-format.md.
- [X] T053 [US4] Implement the seed command flow in `src/market_dash/watchlist/seed.py` and wire up `seed-watchlist` in `src/market_dash/cli.py`:
  - existing file without `--replace` → refuse, exit 1;
  - `--replace` → rename the old file to `<file>.bak-<YYYYMMDDTHHMMSSZ>` before writing;
  - `--dry-run` → print only;
  - summary and review list in the contracts/cli.md format (FR-022, FR-028).
- [X] T054 [US4] Wire up `check-watchlist` in `src/market_dash/cli.py`. Print `OK: N entries, M band sets, K review notes`, or one line per `WatchlistError.problems` item. Exit 2 with creation instructions when the file is missing (FR-032, FR-037).

**Checkpoint**: all four stories work on their own.

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T055 [P] Write the performance test in `tests/integration/test_performance.py`, marked `@pytest.mark.slow`. Generate 40 made-up five-year daily exports (about 1,260 rows each) in tmp, run the ingest, and assert it finishes in under 60 s (SC-004, research.md R16).
- [X] T056 [P] Add a `market-dash` section to `README.md`: the four commands, the configuration variables, where data and the watchlist live (local, git-ignored), how to seed, and how to copy `config/watchlist.example.toml`. Leave the existing `vix-alert` sections unchanged.
- [X] T057 Run the full suite `uv run pytest -q` over `tests/`, including `slow`. Then rename `sample_data/` temporarily and confirm the real-data tests in `tests/integration/test_real_samples.py` skip and name the missing files, with no failures. Restore it.
- [X] T058 Run `uv run pytest tests/regression -q` and `uv run vix-alert --period 30d`. Confirm the regression tests pass and the live output keeps the same format (Principle III, SC-007).
- [X] T059 Walk through quickstart.md steps 1–8 on the real `sample_data/` and confirm every expected outcome.
- [X] T060 Privacy check before committing (SC-008, FR-036, FR-037):
  - `git status --short` and `git diff --cached --stat` list nothing from `data/`, `sample_data/` or `config/watchlist.toml*`;
  - search all staged files for real tickers paired with band values, and for any `sample_data` file content;
  - confirm `tests/fixtures/` holds only generated, made-up files.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: T001 → T002 → T003 must be in this order, so `vix_alert` is pinned before anything else changes. T004–T008 follow, then T009 re-checks.
- **Foundational (Phase 2)**: depends on Setup. Blocks all stories.
- **US1 (Phase 3)**: depends on Foundational.
- **US2 (Phase 4)**: depends on US1's parser and runner (T021–T023).
- **US3 (Phase 5)**: depends on US1 (T021–T023). Independent of US2.
- **US4 (Phase 6)**: depends on Foundational only (T013, T016). Can run in parallel with US1–US3.
- **Polish (Phase 7)**: depends on all stories.

### User Story Dependencies

```text
Setup ─▶ Foundational ─┬─▶ US1 ─┬─▶ US2
                       │        └─▶ US3
                       └─▶ US4 (independent of US1–US3)
                                          all ─▶ Polish
```

US1's "not on watchlist" flag (T025) only needs the watchlist loader from Foundational, not the
seed. Tests use a hand-written TOML file or the example file.

### Within Each User Story

- Tests are written first and must fail, then implementation follows.
- Fixture generator tasks come before the tests that use them.
- Parser → store → runner → CLI.
- Shared files are edited one task at a time, never by two [P] tasks:
  - `src/market_dash/store.py`: T012, T022, T024, T036, T042, T043
  - `src/market_dash/ingest/ciq_csv.py`: T021, T032, T033, T034
  - `src/market_dash/ingest/runner.py`: T023, T025, T035, T041
  - `src/market_dash/cli.py`: T016, T026, T037, T051, T053, T054
  - `tests/fixtures/ciq/_make_fixtures.py`: T017, T028, T038

### Parallel Opportunities

| Phase | Tasks that can run together |
|---|---|
| Setup | T006, T007, T008 |
| Foundational | T010, T011, T014, T015; T012 and T013 also touch different files |
| US1 tests | T018, T019, T020 (after T017) |
| US2 tests | T029, T030, T031 (after T028) |
| US3 tests | T039, T040 (after T038) |
| US4 tests | T044, T045, T046, T047 |
| Across stories | All of US4 (T044–T054) alongside US1–US3 once Foundational is done |
| Polish | T055, T056 |

---

## Parallel Example: User Story 1

```text
# After T017 (fixtures) is done, write the three test files together:
Task: "T018 Parser unit tests in tests/unit/test_ciq_csv.py"
Task: "T019 Happy-path runner integration test in tests/integration/test_ingest_runner.py"
Task: "T020 Ingest CLI output test in tests/integration/test_cli.py"
```

## Parallel Example: User Story 4 alongside User Story 1

```text
# Once Foundational is done:
Track A (US1): T017 → T018/T019/T020 → T021 → T022 → T023 → T024 → T025 → T026 → T027
Track B (US4): T044/T045/T046/T047 → T048 → T049 → T050 → T051 → T052 → T053 → T054
# They meet only in cli.py: run T026 and T051/T053/T054 one at a time.
```

---

## Implementation Strategy

### MVP First (User Story 1 only)

1. Phase 1 Setup, with the `vix_alert` regression tests green first.
2. Phase 2 Foundational.
3. Phase 3, US1: real exports can be loaded into the store.
4. **Stop and validate**: T027 on the real `sample_data/`, plus quickstart steps 4 and 7.

### Incremental Delivery

1. MVP (US1): stored history, enough to begin feature 002 design.
2. Add US2: rejections and data-quality reporting (completes the P1 scope; Principle II satisfied).
3. Add US3: safe refreshes (needed before daily use in feature 004).
4. Add US4: the watchlist and bands (needed by features 002–004 for band lines and alerts).
5. Polish: performance, README, quickstart walk-through, privacy check, commit.

---

## Notes

- 60 tasks: Setup 9, Foundational 7, US1 11, US2 10, US3 6, US4 11, Polish 6.
- T051 refines FR-031: target multiples come from a `--target` option, so no owner settings are
  hard-coded in the public repository. Spec FR-031 is satisfied when the owner passes the brief
  §12 targets.
- Commit after each task or logical group. Run the T060 privacy check before every commit that
  touches tests or config.
