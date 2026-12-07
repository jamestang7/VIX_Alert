# Project Brief: Market Valuation Dashboard (extends VIX_alert)

> Handoff document for Claude Code. It condenses the requirements, decisions and worked examples from a planning conversation. Use it as the source of truth when running the Spec Kit workflow (constitution → specify → plan → tasks → implement). Where this brief says **OPEN**, use the stated default and leave a `TODO(owner)` note; don't block on it.

---

## 1. Goal

A personal, local-first web dashboard that shows, in one place:

1. **Index valuation**: PE percentiles for S&P 500, Nasdaq-100, Dow, Russell 1000, Philadelphia Semiconductor (SOX).
2. **VIX signal**: whatever the existing `vix_alert` package computes, shown as a panel.
3. **Stock valuation bands**: per-stock PE / PB / PS history with percentile, mean, median, ±1 std, IQR, and implied prices.
4. **Price targets**: target multiples converted to target prices.

Plus **alerts** (SMS) when valuations cross bands, and a **weekly digest**.

Single user (the owner). Not a public product. Decision support only, not trading automation: the app never places orders.

---

## 2. Existing code (starting point)

Repo: `E:\project\VIX_alert` (Windows, Python 3.12, managed with **uv**, git remote `origin`, branch `master`).

```
pyproject.toml, uv.lock, requirements.txt, README.md, LICENSE
src/vix_alert/__init__.py
src/vix_alert/analyzer.py     # VIX analysis logic
src/vix_alert/cli.py          # entry point: `vix-alert`
dist/                         # built wheel + sdist (0.1.0)
```

Dependencies in use: `yfinance`, `pandas`, `numpy`, `twilio`, `schedule`, `python-dotenv`.
Secrets are loaded from `.env` (Twilio credentials, phone numbers).

**First task for Claude Code:** read `analyzer.py`, `cli.py` and `README.md` and document in the spec exactly what the VIX alert does today (data source, rule/thresholds, message format, schedule). **Don't change existing VIX behavior**; wrap it.

---

## 3. Decisions (settled)

| Area | Decision |
|---|---|
| Stack | Python 3.12 + **Streamlit** for the UI; pandas/numpy for math; keep uv |
| Repo | **Grow this repo** into the dashboard. `vix_alert` becomes one module beside new ones. Rename the project later, not now |
| Hosting | **Local first** (Windows, `localhost`). Design so cloud deploy later is easy (config via env, no hard-coded Windows paths) |
| Data source | **S&P Capital IQ Pro CSV exports** for stocks *and* indices (owner downloads them manually in v1) |
| Ingest v1 | A **drop folder**: owner saves CSVs into `data/inbox/`; app parses, validates, stores, and moves files to `data/processed/` |
| Ingest later | A **browser agent** that automates the CIQ download, built **last**, as an optional, separately-switchable module, and **only after the owner confirms the CIQ license terms allow automated downloads**. It must output the same CSV format as manual exports so nothing downstream changes |
| Watchlist + bands | Seeded from the owner's sheet `20251122——美股核心资产的具体情况.xlsx` (Wind export; see §6) |
| Band views | Show all methods **side by side**, with a **toggle** to view only one: (a) percentile-based, (b) mean ± std, (c) the sheet's hand-set bands |
| Alerts | Keep existing VIX SMS alerts. Add valuation-band alerts. Add a **weekly digest**. All via **Twilio SMS** |
| Schedule | Refresh + alert check **daily after US close** (~5:00–6:00 pm ET, trading days). Digest **weekly** |
| SDD method | **GitHub Spec Kit**: `specify init --here --ai claude`, then one feature at a time |

---

## 4. Proposed module layout

```
src/vix_alert/            # existing, untouched behavior
src/market_dash/
    config.py             # settings from env / config file
    ingest/ciq_csv.py     # parse + validate Capital IQ CSVs
    ingest/watchlist.py   # import watchlist + bands from the sheet
    store.py              # local storage (SQLite or Parquet; plan phase decides)
    valuation/stats.py    # percentile, mean, median, std, IQR, z-score
    valuation/targets.py  # multiple → implied price
    alerts/rules.py       # band-crossing logic, de-duplication
    alerts/notify.py      # Twilio SMS (reuse vix_alert's sender if suitable)
    digest.py             # weekly summary text
    jobs.py               # daily/weekly scheduled jobs
    agent/ciq_download.py # LAST phase, disabled by default
app/streamlit_app.py      # dashboard
data/inbox/  data/processed/  data/store/   # git-ignored
tests/                    # pytest; fixtures from real sample CSVs
```

This is a suggestion; the `/speckit.plan` phase may refine it.

---

## 5. Capital IQ CSV format (the ingest contract)

Two real exports exist (`The Walt Disney Company_Chart_11_30_2026.csv`, `Netflix, Inc._Chart_11_30_2026.csv`). Observed shape:

- File name pattern: `<Company Name>_Chart_<MM>_<DD>_<YYYY>.csv`
- Header row with **quoted** column names, e.g.
  - `"Pricing Date"`
  - `"DIS | Share Price - Close (Weekly)($)"` or `"NFLX | Share Price - Close (Daily)($)"`
  - `"NFLX | Price/ EPS (LTM)(x)"`, `"… | Price/ Book (LTM)(x)"`, `"… | Price/ Sales (LTM)(x)"`
  - Daily files may also have open/high/low/volume columns
- Ticker is the text before ` | ` in each metric column. Use it as the key, not the file name
- Rows are **newest first**; sort ascending after parsing
- Frequency is **daily or weekly** (read it from the column label)
- Numbers may contain **thousands separators** (volume); strip commas
- Some cells may be blank or `NM`/`NA`; treat as missing

The parser must: detect ticker, frequency and which metrics are present; validate dates; reject duplicates; upsert into storage so re-dropping the same file is harmless; and keep a log of what was ingested.

**Ask the owner** to put the two sample CSVs in `tests/fixtures/` for tests.

---

## 6. Watchlist + bands seed (from the owner's sheet)

The sheet is a Wind export with these columns (Chinese headers): ticker (Wind code like `AAPL.O`, `DIS.N`, `SPX.GI`), name, daily/1w/1m/3m % change, PE(TTM), PB(MRQ), PS(TTM), then **关注值 / 机会值 / 危险值** (watch / opportunity / danger) for PE, PB and PS, then `低于机会值(%)` and `高于危险值(%)`.

Rules:

- Each ticker has bands on **one** metric only (PE, PB or PS). The filled band columns tell you which.
- **Meaning of bands:** 机会值 (opportunity) is the low/cheap line, 关注值 (watch) is the middle, and 危险值 (danger) is the high/expensive line.
- Convert Wind codes to plain tickers: strip `.O`, `.N`; `BRK_B.N` → `BRK.B`; `SPX.GI` → S&P 500, `NDX.GI` → Nasdaq-100.
- **Edge cases:**
  - `RACE` has two values per cell, like `50（68）` (full-width parentheses). Store the first as the band value and the bracketed one as an alternate; flag it for owner review.
  - Negative or extreme multiples (e.g. MCD PB −101.85, INTC PE 831) are marked **"not meaningful"**: exclude them from stats and charts, and don't alert on them.
- After import, the watchlist lives in an editable config file (YAML or TOML) that is the source of truth. Re-import is a one-time seed, not a sync.

Seed tickers (37 rows): AAPL, ADBE, AMAT, AMD, AMZN, ASML, AVGO, BRK.B, CEG, COST, DIS, EMR, GOOGL, HSY, INTC, JNJ, KO, MCD, META, MNST, MSFT, NDX, NFLX, NKE, NVDA, PEP, QCOM, RACE, SPX, T, TM, TSLA, TSM, V, VZ, WMT.

Index list for the index panel: SPX, NDX, DJI (Dow), RUI (Russell 1000), SOX.

---

## 7. Valuation math (validated by hand in the planning conversation)

For each ticker and metric, over a selectable window (**default 5 years**; toggle 1 / 3 / 5 / 10, **OPEN**: confirm default):

- `mean`, `median`, `std` (sample, ddof=1), `Q1`, `Q3`, `IQR = Q3 − Q1`
- Bands: `mean ± 1 std` (optionally ±2), `median ± 1 std`, IQR fences `Q1 − 1.5·IQR`, `Q3 + 1.5·IQR`
- `percentile` of the current value = share of observations ≤ current value
- `z = (current − mean) / std`

**Implied prices.** Back out the per-share base from the latest price and multiple, then apply other multiples:

```
base_per_share = price / multiple        # EPS, BVPS or sales-per-share
implied_price  = target_multiple × base_per_share
```

Show implied prices for each band level, and for the sheet's 机会/关注/危险 values.

**Reference results to use as test cases** (from the real CSVs, window Dec 2021 – Nov 27 2026):

| Ticker | Metric | n | mean | median | std | Q1 | Q3 | IQR | latest | percentile |
|---|---|---|---|---|---|---|---|---|---|---|
| DIS (weekly) | PB | 260 | 1.91 | 1.84 | 0.35 | 1.68 | 2.02 | 0.34 | 1.98 | ~71st |
| NFLX (daily) | PS | 1248 | 7.34 | 7.13 | 2.80 | 5.23 | 9.19 | 3.96 | 5.14 | 23.6th |

Also known: DIS BVPS ≈ $64.26 (127.24 / 1.98), so PB 2.13 → ~$137 (≈86th percentile); NFLX sales/share ≈ $11.85.

**Pitfalls to handle:**
- **Skewed distributions:** mean and median can differ a lot (DIS skew ≈ 1.9), so show both.
- **Window choice:** NFLX's current PS was the 23.6th percentile over 5 years but the 1st over 3 years. Make the window obvious in the UI.
- **Changing base:** The per-share base drifts over time (DIS BVPS +32% over 5 years), so implied prices are point-in-time. Label them that way.

---

## 8. Dashboard (Streamlit), v1 screens

1. **Overview**
   - Index PE table: latest PE, percentile, z-score, sheet band status.
   - VIX panel.
   - Watchlist table, one row per ticker: metric used, latest value, percentile, z, band status (below 机会 / between / above 危险), and the % to the nearest band.
   - Sortable, with color-coding.
2. **Ticker detail**
   - Chart of the multiple over time on the left axis, with its **percentile on a right axis**.
   - Horizontal lines for mean, ±1 std and the sheet bands, controlled by the band-method toggle.
   - Stats table.
   - Implied-price table.
3. **Settings / Data**
   - Ingest log, last-updated date per ticker, stale-data warnings, files rejected and why.

**Global controls:** window selector and band-method toggle (all / percentile / mean±std / sheet).

---

## 9. Alerts

- **Existing VIX SMS alerts:** unchanged.
- **Valuation alert:** fire when a ticker's latest multiple crosses its **机会值** (going below) or **危险值** (going above).
  - Optional percentile lines; **OPEN**, default ≤10th / ≥90th, off by default.
- **De-duplication:** alert **once per crossing**, not every day it stays past the line. Re-arm after it crosses back.
  - **OPEN**: confirm vs. a daily reminder.
- **Weekly digest:** one SMS listing tickers past bands, the biggest percentile moves of the week, and stale data. Keep it short (SMS length).
- **Stale data:** don't alert on data older than N trading days (default 5). Mention it in the digest instead.
- **Safety:**
  - Secrets only from `.env`.
  - A dry-run mode that prints messages instead of sending them.

---

## 10. Phased delivery (one Spec Kit feature each)

1. **001 – CSV ingest + storage + watchlist seed.** Parser, validation, drop folder, config file, tests against the sample CSVs.
2. **002 – Valuation stats + implied prices.** Must reproduce the §7 reference numbers in tests.
3. **003 – Streamlit dashboard v1.** The §8 screens.
4. **004 – Alerts + scheduler + weekly digest.** Integrate with existing VIX alerts.
5. **005 – Index panel** using CIQ index exports (verify CIQ provides PE history for these indices; if not, mark it **OPEN**).
6. **006 – (Optional, gated) CIQ browser-agent download.** Only after the owner confirms license terms. Off by default. Writes standard CSVs into `data/inbox/`. Never stores the owner's password in code. Pauses for login, MFA and CAPTCHAs and hands control back to the owner.
7. **Later – Cloud deploy** (private, password-protected).

---

## 11. Constitution principles (for `/speckit.constitution`)

- Correctness of numbers over features: every statistic is unit-tested against known values.
- No silent data problems: invalid, stale or "not meaningful" data is shown and logged, never hidden or guessed.
- Don't break existing `vix_alert` behavior. Keep the `vix-alert` CLI working.
- Local-first and private. Secrets in `.env`, data folders git-ignored, no third-party telemetry.
- Small, reviewable steps: one feature per spec, tests pass before moving on.
- Simple over clever: stay with Python + Streamlit + pandas, and add dependencies only with a reason.
- The app informs decisions; it never executes trades.

---

## 12. Open questions (use defaults, leave TODOs)

| # | Question | Default |
|---|---|---|
| 1 | Extra tickers beyond the sheet? | None; owner adds via config |
| 2 | Per-stock custom target multiples (e.g. DIS PB 3.0) in addition to sheet bands? | Yes, optional `target_multiples` per ticker in config (seed DIS PB 3.0 and 3.3) |
| 3 | Default history window | 5 years, with a 1/3/10 toggle |
| 4 | Alert re-trigger policy | Once per crossing |
| 5 | Percentile-based alerts | Off by default (10th/90th when on) |
| 6 | Storage engine | Decide in plan phase (SQLite suggested) |
| 7 | Does CIQ export PE history for SPX/NDX/DJI/RUI/SOX? | Verify before feature 005 |
