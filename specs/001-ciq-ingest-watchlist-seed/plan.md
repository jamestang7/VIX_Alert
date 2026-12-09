# Implementation Plan: Capital IQ CSV Ingest and Watchlist Seed

**Branch**: `001-ciq-ingest-watchlist-seed` (not yet created; work is on `master`) | **Date**: 2026-12-07 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-ciq-ingest-watchlist-seed/spec.md`

## Summary

Add a `market_dash` package beside the untouched `vix_alert` package, with three parts:

1. **Ingest.** A `market-dash ingest` command reads Capital IQ chart CSVs from a drop folder and
   validates each file all-or-nothing. Accepted rows are upserted into a local SQLite store, keyed
   by ticker, frequency and period, with weekly rows keyed by ISO week. Files move to
   `processed/` or `rejected/`, and every file is recorded in an ingest log.
2. **Watchlist seed.** A one-time `market-dash seed-watchlist` command reads the two Wind sheets
   and writes the owner's local, git-ignored TOML watchlist: 39 entries and 37 band sets, with a
   review list.
3. **Shared quality rule.** A single `classify` function applies the "not meaningful" rule when
   data is read, so owner-set ceilings take effect without re-ingesting.

Supporting work:

- Regression tests pin `vix_alert` before anything else changes.
- Python 3.12 is pinned.
- One runtime dependency is added: `openpyxl`, for reading `.xlsx`.

## Technical Context

**Language/Version**: Python 3.12 (`.python-version`; `requires-python = ">=3.12"`). The
environment has 3.12.13.

**Primary Dependencies**:

- Existing: pandas (3.0.2 installed) and the standard library (`csv`, `sqlite3`, `tomllib`,
  `argparse`, `pathlib`).
- New runtime: `openpyxl`.
- New dev: `pytest`.

**Storage**: SQLite file `data/store/market.db` (git-ignored) and the TOML watchlist
`config/watchlist.toml` (git-ignored). See [research.md](research.md) R1 and R2.

**Testing**: pytest through `uv run pytest`.

- Hand-made fixtures in `tests/fixtures/` always run.
- Real-data tests use `sample_data/` and skip when it is absent.
- Offline regression tests cover `vix_alert`.

**Target Platform**: Windows 11 on the owner's PC, local only. Paths come from configuration with
no Windows-specific code, so a later Linux or cloud host works unchanged.

**Project Type**: Python library plus command-line tool (single project, `src/` layout).

**Performance Goals**: 40 five-year daily files ingested in under 60 s (SC-004). The estimate is a
few seconds (research R16).

**Constraints**:

- Offline; no network calls (FR-034).
- All-or-nothing per file (FR-003).
- Idempotent re-ingest (FR-016).
- No licensed data or owner settings in git (FR-036, FR-037).
- `vix_alert` behaviour frozen (FR-033).

**Scale/Scope**: about 40 tickers × 2 frequencies × about 1,300 rows ≈ 100k observations; one
user; 4 subcommands.

No NEEDS CLARIFICATION items remain; all were settled in [research.md](research.md).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Checked against constitution v2.2.0.

| Principle | How this plan complies | Status |
|---|---|---|
| I. Correct Numbers First | No statistics are computed in this feature. Stored values are checked against the samples exactly (SC-001). The `classify` rule (FR-012) has unit tests at its boundaries (0, negative, at ceiling, above ceiling, NaN). Feature 002's numbers are not attempted here. | Pass |
| II. No Silent Data Problems | Each file is all-or-nothing. Every rejection is logged with row and column. Missing values stay null and are counted per metric. Zero/negative values and values above the review level are counted in the log and listed by the seed. Unrecognised columns are listed. Skipped files are reported. Re-ingest is idempotent (data-model, contracts/ciq-export-format.md E1–E13). | Pass |
| III. Never Change vix_alert (non-negotiable) | No edits to `src/vix_alert/`. Offline regression tests are written first and cover the summary text, the `to_dict` output, the six levels, the CLI text and JSON output, and the fallback order (research R14). Raising `requires-python` to 3.12 is install metadata only; the regression tests run before and after. | Pass |
| IV. Local-First and Private | Data folders, `sample_data/`, `config/watchlist.toml` and its backups are git-ignored. No network calls and no secrets. Paths come from environment variables and flags. The committed example watchlist and all spec documents use made-up values (contracts/watchlist-format.md). | Pass, with a note (see below) |
| V. Small, Reviewable Steps | One feature. Stories P1 to P2 can ship independently. Tests pass before the done gate. | Pass |
| VI. Simple Over Clever | Standard library for CSV, SQLite, TOML and the command line. One new runtime dependency, `openpyxl`, justified in research R3. No frameworks or plugin layers. | Pass |
| VII. Inform, Never Trade | No trading or brokerage code; output describes data only. | Pass |
| Tech & data constraints | Python 3.12 via uv; pytest only; TOML watchlist kept local with a committed example; the ingest contract follows the real files (contracts/ciq-export-format.md, which supersedes brief §5 where they differ). | Pass |
| Workflow gates | Done gate: `uv run pytest` passes on 3.12, `vix-alert` output is unchanged, and `git status` shows no data or watchlist files (quickstart steps 1, 2 and 8). | Pass |

**Note on Principle IV.** Documents under `specs/` use only counts or made-up band values. `spec.md`
was scrubbed on 2026-12-07. The already committed `doc/PROJECT_BRIEF.md` still holds a few of the
owner's real settings (RACE's dual-value cells, two P/B target multiples), and they remain in git
history whether or not the brief is edited. That is for the owner to decide, and is not a gate
failure, because no code in this plan publishes the values.

**Post-design re-check (after Phase 1)**: all rows still pass.

- The design adds no dependency beyond `openpyxl`.
- The Python API in contracts/store-api.md keeps `classify` as the only quality rule.
- The seed never rewrites an existing watchlist without `--replace` and a backup.

## Project Structure

### Documentation (this feature)

```text
specs/001-ciq-ingest-watchlist-seed/
├── spec.md
├── plan.md                        # this file
├── research.md                    # Phase 0: decisions R1–R16
├── data-model.md                  # Phase 1: store tables, watchlist model, conversions
├── quickstart.md                  # Phase 1: end-to-end validation steps
├── contracts/
│   ├── cli.md                     # market-dash commands, output, exit codes
│   ├── ciq-export-format.md       # accepted CSV layout and rejection rules E1–E13
│   ├── watchlist-format.md        # TOML shape (made-up example)
│   └── store-api.md               # Python API for features 002–005
├── checklists/requirements.md
└── tasks.md                       # Phase 2 (/speckit-tasks), not created here
```

### Source Code (repository root)

```text
src/
├── vix_alert/                     # UNCHANGED (Principle III)
└── market_dash/
    ├── __init__.py
    ├── config.py                  # Settings, load_settings (env vars + overrides)
    ├── cli.py                     # market-dash: ingest | log | seed-watchlist | check-watchlist
    ├── store.py                   # SQLite schema, upsert, series, ingest log, load_series
    ├── ingest/
    │   ├── __init__.py
    │   ├── ciq_csv.py             # parse + validate one export → ParsedExport or Rejection
    │   └── runner.py              # inbox scan, per-file transaction, moves, summary
    ├── watchlist/
    │   ├── __init__.py
    │   ├── model.py               # Watchlist, WatchlistEntry, BandSet, load_watchlist, validation
    │   ├── wind_sheet.py          # read Wind .xlsx (openpyxl), Wind code + band-cell parsing
    │   └── seed.py                # merge sheets, review notes, TOML writer + round-trip check
    └── valuation/
        ├── __init__.py
        └── quality.py             # classify(), above_review_level()

config/
└── watchlist.example.toml         # committed; made-up values

tests/
├── conftest.py                    # tmp project home, sample_data skip helper
├── regression/
│   └── test_vix_alert.py          # written FIRST; offline snapshots of vix_alert
├── fixtures/
│   └── ciq/                       # hand-made CSVs: good layouts + broken variants (E1–E13)
├── unit/
│   ├── test_ciq_csv.py
│   ├── test_store.py
│   ├── test_quality.py
│   ├── test_wind_sheet.py         # builds small .xlsx files in tmp with openpyxl
│   ├── test_watchlist_model.py
│   └── test_config.py
└── integration/
    ├── test_ingest_runner.py      # inbox → store → moves → log; re-drop; overlap; partial week
    ├── test_seed.py               # seed, refuse, --replace backup, example file loads
    ├── test_cli.py                # output format + exit codes
    ├── test_real_samples.py       # sample_data/ (skips if absent): SC-001, SC-005
    └── test_performance.py        # @slow: 40 files < 60 s (SC-004)
```

Project files touched:

- `pyproject.toml`: `requires-python`, the `openpyxl` dependency, the `pytest` dev dependency, the
  `market-dash` script, the hatch package list, and pytest settings (the `slow` marker,
  `testpaths`).
- `uv.lock`, committed together with `pyproject.toml`.
- `.python-version`.
- `.gitignore`: add `data/`, `config/watchlist.toml` and `config/watchlist.toml.bak-*`.

**Structure Decision**: a single project with an `src/` layout. `market_dash` is a second package
beside `vix_alert` in the same distribution, as brief §4 proposed. That keeps one `pyproject.toml`
and one lock file, and leaves `vix_alert` untouched. Sub-packages (`ingest`, `watchlist`,
`valuation`) match the brief's layout so features 002–004 slot in beside them.

## Implementation Order

1. **Safety net**: write the `vix_alert` regression tests on the unchanged code and see them pass.
2. **Project setup**: Python pin, dependencies, `.gitignore`, package skeleton, `market-dash`
   entry point. Re-run the regression tests.
3. **Story 1 + Story 2 (P1)**: `config`, `ciq_csv` parser with fixtures, `store`, `runner`,
   `ingest` and `log` commands, `quality.classify`.
4. **Story 3 (P2)**: overlap, older-export and partial-week rules; move collisions.
5. **Story 4 (P2)**: watchlist model and validation, Wind sheet reader, seed and TOML writer,
   example file, `seed-watchlist` and `check-watchlist` commands, ingest's "not on watchlist" flag.
6. **Done gate**: real-sample tests, the performance test, quickstart steps 1–8.

## Complexity Tracking

No constitution violations to justify. The one new runtime dependency, `openpyxl`, is justified
in research R3, as Principle VI requires.
