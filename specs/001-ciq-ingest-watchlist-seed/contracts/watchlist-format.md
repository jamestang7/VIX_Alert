# Contract: watchlist file (`config/watchlist.toml`)

The owner's local, git-ignored watchlist (FR-037, constitution v2.2.0). The repository holds only
`config/watchlist.example.toml`, which has this exact shape with made-up tickers. Validation rules
are in [../data-model.md](../data-model.md#validation-on-load-fr-032).

## Shape

```toml
# Market dashboard watchlist. This is the source of truth; edit by hand.
# Seeded <date> from <stock sheet>.xlsx and <index sheet>.xlsx.
# Review notes are in each entry's `review` list.
# NOTE: every ticker, name and number below is made up. Real values live only in the
# owner's git-ignored config/watchlist.toml.

[settings]
review_level = 200.0          # values above this are listed for review (FR-012)

[[entry]]                     # one band set, plus target multiples
ticker = "AAAA"
name = "示例甲(EXAMPLE A)"
wind_code = "AAAA.N"
type = "stock"
target_multiples = { pb = [4.0, 4.5] }

[entry.bands.pb]
opportunity = 2.0             # 机会值
watch = 3.0                   # 关注值
danger = 4.0                  # 危险值

[[entry]]                     # two band sets; P/E above the review level
ticker = "BBBB"
name = "示例乙(EXAMPLE B)"
wind_code = "BBBB.O"
type = "stock"
review = ["pe above review level 200 (512.00)"]
# ceilings = { pe = 200.0 }   # uncomment to treat BBBB P/E above 200 as not meaningful

[entry.bands.pb]
opportunity = 1.0
watch = 1.5
danger = 2.0

[entry.bands.ps]
opportunity = 2.0
watch = 3.0
danger = 4.0

[[entry]]                     # a metric marked not meaningful
ticker = "CCCC"
name = "示例丙(EXAMPLE C)"
wind_code = "CCCC.N"
type = "stock"
not_meaningful = ["pb"]
review = ["pb not meaningful (-50.00)"]

[entry.bands.pe]
opportunity = 15.0
watch = 20.0
danger = 25.0

[[entry]]                     # dual values from cells like 40（55）
ticker = "DDDD"
name = "示例丁"
wind_code = "DDDD.N"
type = "stock"
review = ["dual values in pe bands: 40（55）, 30（45）, 50（65）"]

[entry.bands.pe]
opportunity = 30.0
opportunity_alt = 45.0
watch = 40.0
watch_alt = 55.0
danger = 50.0
danger_alt = 65.0

[[entry]]                     # no bands
ticker = "EEEE"
name = "EXAMPLE E"
wind_code = "EEEE.O"
type = "stock"
review = ["no bands"]

[[entry]]                     # index from the index sheet
ticker = "IDXA"
name = "示例指数"
wind_code = "IDXA.GI"
type = "index"
```

## Rules

- Each `[[entry]]` table is one entry, in seed order: stock-sheet order first, then the indices
  added from the index sheet.
- Keys under `bands`, `target_multiples`, `ceilings` and `not_meaningful` are only `pe`, `pb` and
  `ps`.
- Numbers are always written with a decimal point (`22.0`) so TOML reads them as floats.
- Strings are written as TOML basic strings, with escaping produced by
  `json.dumps(ensure_ascii=False)`. Chinese text stays readable.
- The seed writes the file in UTF-8 without a byte-order mark. It re-reads the file with `tomllib`
  and compares the result before keeping it (research R2).
- The owner may reorder, add or delete entries and fields freely. Comments are kept only when the
  owner edits the file by hand; nothing in this feature rewrites the file after the seed.
