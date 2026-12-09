# Feature Specification: Capital IQ CSV Ingest and Watchlist Seed

**Feature Branch**: `001-ciq-ingest-watchlist-seed`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "Feature 001 from docs/PROJECT_BRIEF.md section 10: ingest Capital IQ
CSVs from a drop folder, store them, and seed the watchlist and bands from the sheet described in
section 6. Read the whole brief, the existing src/vix_alert code, and the sample CSVs in
tests/fixtures first."

**Sources read**: `doc/PROJECT_BRIEF.md` (all sections), `src/vix_alert/` (analyzer, CLI),
`.specify/memory/constitution.md` v2.1.0, and the owner's sample data in `sample_data/`
(git-ignored; `tests/fixtures/` does not exist yet). One extra export, NVDA, was found only in the
owner's Downloads folder.

| Sample export | Location | Ticker | Frequency | Rows | Metrics | Date range |
|---|---|---|---|---|---|---|
| The Walt Disney Company_Chart_11_30_2026.csv | sample_data | DIS | Weekly | 260 | PB, PE, PS | 2021-12-10 → 2026-11-27 |
| The Walt Disney Company_Chart_11_30_2026 (1).csv | sample_data | DIS | Daily | 1,254 | PB, PE, PS | 2021-11-30 → 2026-11-27 |
| Netflix, Inc._Chart_11_30_2026.csv | sample_data | NFLX | Daily | 1,248 | PB, PE, PS | 2021-12-08 → 2026-11-27 |
| Microsoft Corporation_Chart_11_30_2026.csv | sample_data | MSFT | Weekly | 261 | PB, PE, PS | 2021-12-10 → 2026-11-30 |
| NVIDIA Corporation_Chart_11_17_2026.csv | Downloads only | NVDA | Weekly | 261 | PE only | 2021-11-26 → 2026-11-17 |

`sample_data/` also holds `20251122——美国宽基指数情况.xlsx` (plus an identical `(1)` copy). This
is a Wind **index** sheet, not the stock sheet from brief §6: 5 rows (SPX.GI, NDX.GI, DJI.GI,
RUI.GI, SOX.GI) with names, 1d/1w/1m/3m % change, P/E (TTM), and two P/E percentile columns whose
history windows are not stated in the headers. It has no 机会/关注/危险 bands.

`sample_data/20251122——美股核心资产的具体情况.xlsx` is the stock sheet from brief §6 (one sheet,
`万得`). Its real content differs from the brief in ways this spec follows:

- One header row and **36** ticker rows (the brief's "37 rows" counted the header). The tickers
  match the brief's list exactly.
- Band headers are `关注值（PE）`, `机会值（PE）`, `危险值（PE）`, then the same for PB and PS, with
  full-width parentheses.
- **Bands are not always on one metric**: INTC has P/B and P/S bands; V has P/E and P/B bands.
  **CEG has no bands.** The other 33 rows have bands on exactly one metric.
- **RACE**: all three P/E band cells hold two values, written like `40（55）`; its P/B
  cell is blank.
- **Not-meaningful values are not always on the band metric**: MCD's P/B is negative but its bands
  are on P/E. INTC's P/E is far above 200 but its bands are on P/B and P/S.
- **TSLA's P/E is above 200 and its bands are on P/E** (all three set), so a high P/E is a real,
  tracked value for TSLA. AMD's P/E is about 100 (bands on P/S).
- Index rows SPX and NDX have P/E only, and a full set of P/E bands each.
- Names are mostly Chinese with English in brackets (`苹果(APPLE)`), some Chinese only
  (`阿斯麦`), one English only (`CONSTELLATION ENERGY`).
- In every band set, opportunity < watch < danger.
- The last two columns (`低于机会值(%)`, `高于危险值(%)`) are values the sheet calculated from
  market data.

**Differences between the real exports and brief §5** (this spec follows the real files):

- Files start with a byte-order mark.
- Some header cells are triple-quoted, so after normal CSV reading the label still carries literal
  quote characters (`"NFLX | Price/ Book (LTM)(x)"`). Others are unquoted.
- Column order varies between files (volume is sometimes before the multiples, sometimes after).
- The close price label varies: `Share Price - Close (Weekly)($)` in most files, but
  `Share Price (Weekly)($)` in the NVDA file, which has no open/high/low columns.
- Not every file has all three multiples (NVDA has P/E only).
- The latest row of a weekly file can be a partial week dated on the export day (MSFT
  2026-11-30 is a Monday; NVDA 2026-11-17 is a Tuesday).
- Two different files can share a base name (DIS daily and weekly on the same export date). The
  browser then adds ` (1)` to the second one.
- The last line has no trailing newline.
- None of the samples contain blank, `NM`, `NA`, zero or negative values. Those rules from the
  brief can only be tested with hand-made files.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ingest Capital IQ exports from the drop folder (Priority: P1)

The owner downloads chart exports from Capital IQ Pro and saves them into the drop folder. They
run the ingest. Each valid file is read, checked, saved to local storage in ascending date order,
and moved out of the drop folder. The owner sees a short summary of what was loaded.

**Why this priority**: Every later feature (valuation stats, dashboard, alerts) reads from this
stored history. Nothing else can start without it.

**Independent Test**: Put the five sample exports in an empty drop folder, run the ingest, and
check that storage holds the expected rows, tickers, frequencies and latest values, and that the
drop folder is empty.

**Acceptance Scenarios**:

1. **Given** the DIS weekly export is in the drop folder, **When** the owner runs the ingest,
   **Then** storage holds 260 weekly DIS rows from 2021-12-10 to 2026-11-27, the row for
   2026-11-27 has the same close, P/B, P/E and P/S as the export's newest row, and the file has moved to the
   processed folder.
2. **Given** the DIS weekly and DIS daily exports are both in the drop folder, **When** the owner
   runs the ingest, **Then** both are stored as separate DIS series (weekly and daily) and neither
   overwrites the other.
3. **Given** the NVDA export, which has only a close price and P/E, **When** it is ingested,
   **Then** the close price and P/E are stored, and P/B and P/S are recorded as not provided for
   that file rather than as missing values.
4. **Given** a file named with a different company name or renamed by the owner, **When** it is
   ingested, **Then** the ticker still comes from the column labels, not the file name.
5. **Given** an ingest run, **When** it finishes, **Then** the owner sees one line per file with
   the ticker, frequency, metrics found, date range, rows added, changed and unchanged, and the
   outcome.

---

### User Story 2 - See and understand problem files and problem values (Priority: P1)

When a file is malformed, or contains missing or unusable values, the owner can see exactly what
was wrong and where. Nothing is silently dropped, guessed or partly saved.

**Why this priority**: Constitution Principle II (no silent data problems). A wrong history is
worse than no history, so this ships with Story 1.

**Independent Test**: Run the ingest on a set of deliberately broken files and check that each
one is rejected with a reason naming the file, row and column, that none of their data reaches
storage, and that the log keeps the record.

**Acceptance Scenarios**:

1. **Given** a file with an unreadable date in row 37, **When** it is ingested, **Then** the
   whole file is rejected, nothing from it is stored, it moves to the rejected folder, and the log
   says "row 37: invalid date".
2. **Given** a file where the same date appears twice, **When** it is ingested, **Then** the file
   is rejected and the log names the duplicated date.
3. **Given** a file with `NM`, `NA` or blank cells in a multiple column, **When** it is ingested,
   **Then** the file is accepted, those cells are stored as missing (not zero, not filled in), and
   the log reports how many missing values each metric has.
4. **Given** a file with a P/E of −15.2 on some dates, **When** it is ingested, **Then** those
   values are stored and marked "not meaningful", and the log counts them.
5. **Given** a file whose metric columns name two different tickers, or mix daily and weekly
   labels, **When** it is ingested, **Then** the file is rejected with that reason.
6. **Given** the owner wants to review past runs, **When** they look at the ingest log, **Then**
   every processed and rejected file is listed with its time, outcome and reason.

---

### User Story 3 - Re-dropping and refreshing exports is safe (Priority: P2)

The owner regularly downloads newer exports that overlap with history already stored, and
sometimes drops the same file twice by mistake. Storage ends up with the newest correct values
and no duplicates.

**Why this priority**: The owner refreshes data often (daily routine in later features). Without
this, storage fills with duplicates or stale values.

**Independent Test**: Ingest a file, ingest it again, then ingest a newer overlapping export, and
compare stored rows and counts after each step.

**Acceptance Scenarios**:

1. **Given** the NFLX export has been ingested, **When** the same file is dropped and ingested
   again, **Then** stored data is identical and the log reports 0 rows added and 0 changed.
2. **Given** NFLX daily history up to 2026-11-27 is stored, **When** a newer NFLX daily export
   covering up to 2026-12-04 is ingested, **Then** the new dates are added, overlapping dates whose
   values differ take the newer export's values, and the log reports how many values changed.
3. **Given** a newer export is stored, **When** an older export of the same ticker and frequency
   is ingested afterwards, **Then** it adds only dates not already stored and does not overwrite
   values that came from the newer export.
4. **Given** the MSFT weekly export with a partial-week row dated 2026-11-30, **When** a later
   weekly export with a full-week row dated 2026-12-04 is ingested, **Then** storage holds a single
   MSFT weekly row for that week, dated 2026-12-04.
5. **Given** a file with the same name as one already in the processed folder, **When** it is
   moved there, **Then** the earlier file is kept and the new one is saved under a distinct name.

---

### User Story 4 - Seed the watchlist and bands from the owner's sheet (Priority: P2)

The owner imports the Wind export sheet `20251122——美股核心资产的具体情况.xlsx` once. The result is
an editable watchlist file: one entry per ticker with its name, plain ticker, and opportunity /
watch / danger values for each metric that has bands (usually one, sometimes two). Anything odd is
listed for the owner to review.

**Why this priority**: Bands drive the dashboard and alerts in later features, but ingest works
without them, so this can follow Story 1.

**Independent Test**: Import the sheet into an empty project and compare the resulting watchlist
with the sheet row by row, and check that the review list contains the known edge cases.

**Acceptance Scenarios**:

1. **Given** the sheet, **When** the owner runs the seed, **Then** each of the 36 rows produces
   exactly one watchlist entry, and the owner sees the count (36) and a review list.
2. **Given** rows with Wind codes `AAPL.O`, `DIS.N`, `BRK_B.N`, `SPX.GI` and `NDX.GI`, **When**
   seeded, **Then** the tickers become `AAPL`, `DIS`, `BRK.B`, `SPX` (S&P 500) and `NDX`
   (Nasdaq-100), with the original Wind code kept for reference.
3. **Given** a row whose only filled band columns are P/B, say 关注值 3.0, 机会值 2.0 and 危险值
   4.0 (made-up values; DIS has this shape in the real sheet), **When** seeded, **Then** the entry
   has P/B bands with opportunity 2.0, watch 3.0, danger 4.0, and no P/E or P/S bands.
4. **Given** the INTC row (P/B and P/S bands) and the V row (P/E and P/B bands), **When** seeded,
   **Then** both sets of bands are kept on each entry.
5. **Given** the CEG row with no band values, **When** seeded, **Then** CEG is added without bands
   and appears on the review list as "no bands".
6. **Given** the RACE row with dual-value cells, such as the made-up `40（55）`, **When** seeded,
   **Then** 40 is stored as the band value, 55 as an alternate value, and RACE appears on the
   review list.
7. **Given** the MCD row with a negative P/B, **When** seeded, **Then** MCD is marked "not
   meaningful" for P/B and appears on the review list, and its P/E bands are kept unchanged.
8. **Given** the INTC and TSLA rows with P/E above 200, **When** seeded, **Then**
   both appear on the review list as "P/E above review level (200)", neither is marked not
   meaningful, and TSLA's P/E bands are kept. The owner can then set a P/E ceiling for INTC only.
9. **Given** a watchlist file already exists, **When** the owner runs the seed again without
   explicitly asking to replace it, **Then** nothing changes and the owner is told the seed has
   already been done.
10. **Given** the seeded watchlist, **When** the owner edits it by hand (adds a ticker, changes a
   band, adds a target multiple), **Then** the next ingest or seed check uses the edited values.

---

### Edge Cases

- **Extreme but positive multiples**: INTC's P/E (far above 200) is not meaningful, but DIS P/E
  above 100 in late 2021, NVDA P/E near 100, and TSLA P/E above 200 (which TSLA's own P/E bands
  track) are real values. No fixed ceiling is applied; values above 200 are put to the owner, who
  sets ceilings per ticker (FR-012).
- **Unknown ticker**: an export for a ticker not on the watchlist is still stored, and flagged
  "not on watchlist" in the log.
- **Partial weekly row**: covered by FR-015.
- **Same file twice in one drop**: the DIS weekly file and an identical copy named `(1)`; the
  second is reported as "no changes".
- **Unrecognised extra columns** (for example a new metric CIQ adds later): ignored, listed in the
  log, file still accepted.
- **Missing required columns** (no `Pricing Date`, no close price, or none of P/E, P/B, P/S):
  file rejected.
- **Non-CSV files** in the drop folder (for example `.xlsx` or `.crdownload` partial downloads):
  left in place and listed as skipped; never moved or deleted.
- **Empty file or header only**: rejected.
- **Dates after the ingest day**: rejected.
- **Very large values in volume** with thousands separators (`"987,654,321"`): read correctly.
- **Sheet layout changes** (a band column missing or renamed): seed stops before writing anything
  and lists the missing columns.
- **Sheet row with bands on two metrics** (INTC, V): all band sets kept.
- **Sheet row with no bands** (CEG): entry created without bands and put on the review list.
- **Partly filled band set** (for example watch and danger filled, opportunity blank): the filled
  values are kept and the entry goes on the review list as "incomplete bands".
- **Bands out of order** (opportunity above watch, or watch above danger): kept as entered and put
  on the review list. None occur in the current sheet.
- **Footer or blank rows** below the data (the index sheet ends with `数据来源：Wind`): ignored.

## Requirements *(mandatory)*

### Functional Requirements

**Drop folder and run**

- **FR-001**: The drop, processed and rejected folders and the storage location MUST be set by
  configuration, defaulting to `data/inbox/`, `data/processed/`, `data/rejected/` and
  `data/store/` under the project root. No machine-specific absolute paths are built in.
- **FR-002**: The owner MUST be able to run the ingest on demand with one command that processes
  every `.csv` file in the drop folder. Other files are left in place and listed as skipped.
- **FR-003**: Each file MUST be handled all-or-nothing: either all its rows are saved, or none
  are.
- **FR-004**: Accepted files MUST move to the processed folder and rejected files to the rejected
  folder. A move MUST NOT overwrite an existing file; a name collision gets a distinct name.

**Reading an export**

- **FR-005**: The ingest MUST read the real export layout: an optional byte-order mark, header
  labels with or without surrounding literal quote characters, columns in any order, and a last
  line with or without a newline.
- **FR-006**: The ticker MUST come from the column labels (the text before ` | `). All
  ticker-labelled columns in a file MUST name the same ticker, or the file is rejected.
- **FR-007**: The frequency (daily or weekly) MUST come from the column labels. Columns that state
  a frequency MUST agree, or the file is rejected.
- **FR-008**: The ingest MUST recognise these columns: pricing date; close price (labelled either
  `Share Price - Close (<freq>)($)` or `Share Price (<freq>)($)`); open, high and low price;
  volume; P/E (LTM), P/B (LTM) and P/S (LTM). A file MUST have a pricing date, a close price and
  at least one of the three multiples, or it is rejected. Other columns are ignored and listed in
  the log.
- **FR-009**: Dates MUST be read as month/day/year. A file with an unreadable date, a date after
  the ingest day, or the same date twice MUST be rejected, naming the row and value.
- **FR-010**: Thousands separators MUST be removed before reading numbers. Blank, `NM`, `NA` and
  `-` cells MUST be stored as missing; missing values are never replaced by zero or estimated.
  Any other non-numeric cell MUST cause rejection, naming the row and column.
- **FR-011**: Rows MUST be stored in ascending date order regardless of the order in the file.

**Not meaningful values**

- **FR-012**: Multiples that are zero or negative MUST be stored as given and marked "not
  meaningful". Positive values are never marked not meaningful automatically. Instead:
  - The owner MAY set a ceiling per ticker and metric in the watchlist (for example INTC P/E 200).
    Stored values above that ceiling are marked "not meaningful". There is no default ceiling.
  - The owner MAY mark a whole metric of a ticker not meaningful (for example MCD P/B).
  - Positive values above a review level (default 200, configurable) MUST be reported for the
    owner's review: by the seed on the review list (FR-027), and by the ingest as a count per
    metric in the log. They are stored and used normally until the owner sets a ceiling.
  - Changing a ceiling or mark takes effect on stored history without re-ingesting.
- **FR-013**: "Not meaningful" values MUST remain stored and visible with their flag. They are
  never deleted.

**Storage and refresh**

- **FR-014**: Stored observations MUST be identified by ticker, frequency and date. Daily and
  weekly series for the same ticker MUST be kept separately.
- **FR-015**: A weekly series MUST hold at most one row per calendar week (Monday to Sunday). When
  a newer export has a row for a week already stored, the newer row (including its date)
  replaces the older one.
- **FR-016**: Re-ingesting a file whose content is already stored MUST change nothing and MUST
  report 0 added and 0 changed.
- **FR-017**: When files overlap, values from the export with the later export date MUST win. The
  export date comes from the file name pattern `<name>_Chart_<MM>_<DD>_<YYYY>` (with or without a
  ` (n)` suffix); if the name does not match, the time of ingest is used. The log MUST report how
  many stored values were changed.
- **FR-018**: For each ticker and frequency, the latest stored date and the time of the last
  successful ingest MUST be available to later features (for staleness checks).

**Log and summary**

- **FR-019**: Every ingest run MUST append to a persistent ingest log, one record per file:
  time, file name, outcome (accepted, rejected, skipped), ticker, frequency, metrics found, date
  range, rows added / changed / unchanged, counts of missing and not-meaningful values per metric,
  ignored columns, whether the ticker is on the watchlist, and the rejection reason if any.
- **FR-020**: Each run MUST end with a short summary the owner can read in under a minute: files
  accepted, rejected, skipped, and one line per file.
- **FR-021**: A ticker not on the watchlist MUST still be stored, and flagged "not on watchlist"
  in the log and summary.

**Watchlist seed**

- **FR-022**: The owner MUST be able to run a one-time seed that reads the Wind sheet and writes
  the watchlist file. If a watchlist file already exists, the seed MUST refuse unless the owner
  explicitly asks to replace it; on replacement the previous file is kept as a backup.
- **FR-023**: The seed MUST check the sheet's headers first: `证券代码`, `证券简称`, headers
  starting `市盈率PE(TTM)`, `市净率PB(MRQ)` and `市销率PS(TTM)` (Wind appends parameter lines to
  these), and the nine band headers `关注值（PE）`, `机会值（PE）`, `危险值（PE）` and the same for PB
  and PS. Columns are found by header, not by position, and full-width or ASCII parentheses are
  both accepted. If any are missing the seed MUST stop without writing and list them.
- **FR-024**: Wind codes MUST be converted to plain tickers: drop `.O` and `.N`; `BRK_B.N` →
  `BRK.B`; `SPX.GI` → `SPX` (S&P 500); `NDX.GI` → `NDX` (Nasdaq-100). Any other suffix MUST be
  kept unconverted and put on the review list. The original Wind code is kept on the entry.
- **FR-025**: An entry MUST get a band set for every metric whose band columns are filled (one or
  more). 机会值 is stored as the opportunity (cheap) line, 关注值 as the watch (middle) line and
  危险值 as the danger (expensive) line. Rows with no bands MUST be imported without bands and put
  on the review list. Band sets with only some of the three values MUST keep the filled values
  and go on the review list.
- **FR-026**: Cells holding two values, such as `40（55）` or `40(55)`, MUST store the first as
  the band value and the bracketed one as an alternate, and put the entry on the review list.
- **FR-027**: For each metric (P/E, P/B or P/S, banded or not) of each sheet row:
  - a zero or negative current value MUST mark the entry not meaningful for that metric (FR-012)
    and put it on the review list (MCD P/B);
  - a current value above the review level MUST put the entry on the review list without marking
    it (INTC P/E, TSLA P/E).
  The sheet's value itself is not stored (FR-029). Marks are a starting point the owner can
  remove; later features judge stored history by FR-012 directly.
- **FR-028**: Bands not in the order opportunity < watch < danger MUST be kept as entered and put
  on the review list.
- **FR-029**: The watchlist file MUST hold only the owner's own settings: ticker, name, Wind code,
  type (stock or index), band sets, alternates, target multiples, flags and notes. It MUST NOT copy
  the sheet's market data (% changes, current multiples, `低于机会值(%)`, `高于危险值(%)`).
- **FR-030**: The watchlist MUST also contain the index list for the later index panel (SPX, NDX,
  DJI, RUI, SOX) as index entries. The seed MUST be able to read the Wind index sheet
  (`美国宽基指数情况`: 证券代码, 证券简称, 市盈率PE(TTM), two 市盈率分位数 columns) to create
  these entries with their codes and names. `.GI` codes map to `SPX`, `NDX`, `DJI`, `RUI` and
  `SOX`. Index entries get bands only where the stock sheet provides them (SPX and NDX, both on
  P/E). SPX and NDX appear in both sheets and MUST produce one entry each, not two. The index
  sheet's market data (% changes, P/E, percentiles) MUST NOT be copied into the watchlist (FR-029);
  its percentiles are kept out of this feature because their history windows are unlabelled.
- **FR-031**: Each entry MUST allow optional target multiples. The seed MUST add the target
  multiples listed in brief §12, question 2 (two P/B targets for one ticker).
- **FR-032**: After seeding, the watchlist file MUST be the source of truth. It MUST be checked
  whenever it is loaded, and errors (duplicate tickers, unknown metric, non-numeric band or
  ceiling, non-positive ceiling) MUST be reported with the entry and field.

**Protection of existing behaviour and data**

- **FR-033**: This feature MUST NOT change any behaviour of the existing `vix_alert` package or
  the `vix-alert` command (constitution Principle III).
- **FR-034**: Ingest and seed MUST work without network access and MUST NOT send data anywhere.
- **FR-035**: The data folders MUST be excluded from version control.
- **FR-036**: Capital IQ and Wind data MUST NOT be committed to the public repository. The real
  samples stay in the git-ignored `sample_data/` folder (location set by configuration). Tests
  that need them (including the brief §7 reference numbers in feature 002) MUST run when the
  folder is present and MUST skip with a message naming the missing file when it is not. Committed
  test files under `tests/fixtures/` MUST be small hand-made files that copy the export layout
  (byte-order mark, quoted labels, column orders, label variants) with made-up values.
- **FR-037**: The real watchlist file (and any backup the seed makes) MUST be excluded from
  version control, because the repository is public and the file holds the owner's bands, targets
  and ceilings. Its location is set by configuration. An example watchlist file with made-up
  tickers and values MUST be committed, showing every supported field (band sets on one and two
  metrics, alternates, target multiples, ceilings, not-meaningful marks). If the real watchlist is
  missing, ingest MUST still work (all tickers flagged "not on watchlist") and the owner MUST be
  told how to create it from the example or by running the seed.

### Key Entities

- **Export file**: one Capital IQ chart CSV. Attributes: file name, export date (from the name),
  ticker, frequency, metrics present, date range, row count.
- **Observation**: one row of history. Identified by ticker + frequency + date. Holds close price,
  optional open/high/low and volume, optional P/E, P/B, P/S. Each multiple may be missing or
  flagged not meaningful. Remembers which export file supplied its values.
- **Series**: all observations for one ticker and frequency. Has a latest date and a last
  ingested time.
- **Ingest record**: one entry in the ingest log per file per run (see FR-019).
- **Watchlist entry**: ticker, name, Wind code, type (stock/index), zero or more band sets,
  target multiples, per-metric ceilings, flags (needs review, not meaningful per metric), notes.
  Stored in the owner's local watchlist file; a committed example file shows the shape.
- **Band set**: one metric (P/E, P/B or P/S) with opportunity, watch and danger values, each with
  an optional alternate value (RACE).
- **Review item**: a watchlist entry plus the reason it needs the owner's attention.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: All five sample exports ingest on the first run with stored row counts exactly
  matching the files (DIS weekly 260, DIS daily 1,254, NFLX daily 1,248, MSFT weekly 261, NVDA
  weekly 261), and every stored latest value matches the file.
- **SC-002**: Ingesting any already-ingested file changes 0 stored values, every time.
- **SC-003**: 100% of the broken test files (bad date, future date, duplicate date, mixed
  tickers, mixed frequencies, missing required column, non-numeric cell, empty file) are rejected
  with a reason naming the file and the row or column, and 0 rows from them reach storage.
- **SC-004**: A drop of 40 files, each with 5 years of daily history, is ingested in under
  1 minute on the owner's PC.
- **SC-005**: The seed produces 36 stock-sheet entries plus DJI, RUI and SOX from the index sheet
  (39 entries, SPX and NDX not duplicated). All 35 rows that have bands keep every band value
  exactly as in the sheet (37 band sets, counting INTC and V twice). The review list contains at
  least CEG (no bands), RACE (dual values), MCD (P/B not meaningful), INTC (P/E above review
  level) and TSLA (P/E above review level). Only MCD P/B is marked not meaningful.
- **SC-006**: Starting from the run summary, the owner can find why a file was rejected in under
  1 minute, without opening the file.
- **SC-007**: The `vix-alert` command's output and the `VIXAnalyzer` results are unchanged before
  and after this feature (checked by regression tests).
- **SC-008**: After ingest and seed runs, no export files, stored data, real watchlist or secrets
  appear as new or changed files in version control.

## Assumptions

- Ingest runs when the owner starts it. Automatic daily runs come in feature 004 and will call the
  same ingest.
- The owner exports from Capital IQ Pro's chart page with the same settings as the samples. Daily
  and weekly exports are both supported.
- An export for a ticker not on the watchlist is still useful and is kept (FR-021).
- Overlapping exports: Capital IQ revises LTM multiples after earnings restatements, so the
  latest export is treated as the most correct (FR-017).
- Weekly rows are grouped by calendar week, Monday to Sunday (FR-015).
- Only P/E, P/B and P/S are used for valuation. Prices and volume are stored because later
  features need the close price for implied prices (brief §7).
- Both Wind sheets are in `sample_data/`. Their file names say 20251122, so their current
  multiples may be older than the Capital IQ exports (sheet DIS P/B 1.69 vs export 1.98 on
  2026-11-27). That is why the seed's not-meaningful marks (FR-027) are only a starting point.
- The review level of 200 is a prompt for the owner, not a rule. It flags INTC and TSLA P/E in
  today's sheet; the owner decides which is real.
- Keeping the watchlist local means it is not backed up by the repository. Backing it up is the
  owner's responsibility (the seed's own backup sits beside it, also local).
- Where a ticker has bands on two metrics, later features treat each band set separately (for
  example, INTC can alert on P/B and on P/S).
- The owner's real samples live in `sample_data/`, which the owner has already excluded from
  version control. The NVDA export (P/E-only, `Share Price (Weekly)` label) is worth copying there
  because it is the only sample with that layout.
- Storage engine and watchlist file format (brief suggests SQLite and YAML/TOML) are decided in
  the plan phase.
- Index exports (SPX, NDX, DJI, RUI, SOX) use the same layout; verifying that is feature 005.
- Setup done as part of this feature: Python 3.12 pinned in the project, pytest added as a dev
  dependency, data folders excluded from version control, and regression tests pinning the
  current `vix-alert` output (constitution Principle III and follow-up TODOs).

## Dependencies

- The four sample exports in `sample_data/`, plus the NVDA export from Downloads (FR-036).
- The Wind index sheet `20251122——美国宽基指数情况.xlsx` in `sample_data/`.
- The Wind stock sheet `20251122——美股核心资产的具体情况.xlsx` in `sample_data/`.
- Reading `.xlsx` files needs a spreadsheet-reading dependency; the plan must justify it
  (constitution Principle VI).
- Hand-made test files for blank, `NM`, `NA`, zero, negative and broken cases, since the real
  samples contain none.
