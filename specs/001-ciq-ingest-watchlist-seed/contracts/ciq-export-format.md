# Contract: Capital IQ chart export (input)

What `market-dash ingest` accepts. This is based on the four real exports in `sample_data/` and the
NVDA export in the owner's Downloads folder. Where it differs from `doc/PROJECT_BRIEF.md` §5,
this contract wins.

## File

| Property | Rule | Seen in samples |
|---|---|---|
| Extension | `.csv` only; other files are skipped | — |
| Encoding | UTF-8, with or without a byte-order mark | All have a byte-order mark |
| Line endings | LF or CRLF; last line may lack a newline | No final newline |
| Name | Any. If it matches `<name>_Chart_<MM>_<DD>_<YYYY>[ (n)].csv`, the date is the export date | `The Walt Disney Company_Chart_11_30_2026 (1).csv` |

## Header row

- The first column is `Pricing Date`.
- Every other label is cleaned (whitespace trimmed, surrounding literal `"` removed), then read as
  `<TICKER> | <field>[ (<Daily|Weekly>)][(<unit>)]`.
- Columns may come in any order.

| Field | Meaning | Required |
|---|---|---|
| `Share Price - Close` or `Share Price` | close | yes |
| `Share Price - Open` / `- High` / `- Low` | open / high / low | no |
| `Volume` | volume | no |
| `Price/ EPS (LTM)` | P/E | at least one of P/E, P/B, P/S |
| `Price/ Book (LTM)` | P/B | ″ |
| `Price/ Sales (LTM)` | P/S | ″ |
| anything else with a `TICKER \|` prefix | ignored and logged | — |

## Rejection rules

A rejected file is moved to `rejected/`, logged, and contributes no data.

| # | Condition | Example reason |
|---|---|---|
| E1 | File empty or header only | `file has no data rows` |
| E2 | No `Pricing Date` column | `missing column "Pricing Date"` |
| E3 | No close price column | `missing close price column` |
| E4 | None of P/E, P/B, P/S | `no valuation multiple columns (P/E, P/B, P/S)` |
| E5 | Two tickers among the labels | `columns name more than one ticker: DIS, NFLX` |
| E6 | Daily and Weekly labels mixed, or no frequency on any label | `mixed frequencies: Daily, Weekly` |
| E7 | A date not in `M/D/YYYY` form | `row 37, column "Pricing Date": invalid date "13/45/2026"` |
| E8 | A date after the ingest day | `row 2: date 2027-01-04 is in the future` |
| E9 | The same date twice | `rows 14 and 15: duplicate date 2026-03-02` |
| E10 | Weekly file with two rows in the same ISO week | `rows 3 and 4: 2026-11-30 and 2026-12-01 fall in the same week (2026-W49)` |
| E11 | A non-numeric cell other than the missing tokens | `row 9, column "DIS \| Price/ Book (LTM)(x)": not a number "abc"` |
| E12 | Close price missing in a row | `row 9: close price is missing` |
| E13 | A row with a different number of cells from the header | `row 9: expected 9 cells, found 8` |

Row numbers count the header as row 1, so they match the line number in a text editor.

## Cell values

| Cell | Stored as |
|---|---|
| `1,234,567` | 1234567 (separators removed) |
| `101.25`, `300`, `-15.2` | float as written; zero and negative values are stored |
| blank, `NM`, `NA`, `-` (any case, trimmed) | missing (null) |

Rows may come in any order; they are stored in ascending date order.
