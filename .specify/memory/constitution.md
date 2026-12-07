<!--
Sync Impact Report
==================
Version change: 2.0.0 → 2.1.0
Bump rationale: MINOR. Principle IV gains rules for data-provider account credentials
(Capital IQ Pro web login). Nothing is removed; the Technology section's separate password
rule is replaced by a pointer to Principle IV, which resolves a conflict between the two.

Modified principles:
- IV. Local-First and Private (title unchanged): `.env` secrets narrowed to API keys and
  Twilio values; new credential rules (prefer manual login + persistent browser profile;
  stored password only in Windows Credential Manager via keyring; no MFA/CAPTCHA/SSO
  automation; browser profile and cookies are secrets kept outside the repo; no credentials
  or token-bearing URLs in logs, screenshots or traces; local-only, off by default).

Modified sections:
- Technology & Data Constraints: "Automated downloads" defers to Principle IV for credentials;
  records that access is via the web login, not the Excel plug-in.

Prior history: 1.0.0 → 2.0.0 made Principle III non-negotiable and fixed Python 3.12, uv and
pytest as the toolchain.

Added sections: none
Removed sections: none

Follow-up TODOs:
- pyproject.toml declares requires-python >=3.10; the constitution now requires 3.12. Set
  requires-python and add .python-version (3.12) in feature 001.
- .gitignore does not yet ignore data/ (Principle IV). Add it in feature 001.
- No tests/ directory or vix_alert regression tests exist yet (Principle III). Add them in
  feature 001, before any other feature work touches the repo.
- The brief's "existing VIX SMS alerts" are not in committed code; Principle III protects
  today's CLI and VIXAnalyzer API. VIX SMS alerts are new work in feature 004.
- Capital IQ license confirmation for automated web download is still pending (owner).
  Feature 006 stays blocked until it is confirmed.
- `keyring` is needed only if a password is stored; justify it in feature 006's plan
  (Principle VI).
-->

# VIX Alert / Market Valuation Dashboard Constitution

## Core Principles

### I. Correct Numbers First (NON-NEGOTIABLE)

Every statistic, band, percentile, z-score and implied price the app shows MUST be covered by
unit tests that check it against known values.

- The reference results in `doc/PROJECT_BRIEF.md` §7 (DIS PB weekly, NFLX PS daily) MUST be
  reproduced by tests, to the stated precision, before any feature that displays them ships.
- Statistical conventions MUST be explicit and fixed in code: sample std (`ddof=1`),
  percentile = share of observations ≤ current value, IQR = Q3 − Q1.
- A failing number test blocks the feature. No new feature work proceeds on top of it.
- Point-in-time values (such as implied prices built on a drifting per-share base) MUST be
  labelled as point-in-time.

Rationale: the dashboard exists to support money decisions. A wrong number that looks right
does more harm than a missing feature.

### II. No Silent Data Problems

Invalid, missing, stale or "not meaningful" data MUST be shown and logged. It MUST NOT be
hidden, dropped without a record, or guessed.

- Ingest MUST record every file processed, every file rejected, and the reason for rejection.
- Values excluded from statistics (blank, `NM`/`NA`, negative or extreme multiples) MUST be
  flagged as "not meaningful" in the UI. They MUST NOT be imputed or interpolated.
- Data older than the configured staleness limit (default 5 trading days) MUST be marked stale
  in the UI and digest, and MUST NOT trigger alerts.
- Ambiguous source values (for example the `RACE` dual-value cells) MUST be stored as-is with
  a flag for owner review rather than resolved silently.
- Re-ingesting the same file MUST be harmless (idempotent upsert).

Rationale: the owner can only judge a signal if they can see the quality of the data under it.

### III. Never Change Existing vix_alert Behavior (NON-NEGOTIABLE)

Existing `vix_alert` behavior MUST NOT change. There are no exceptions to this principle.

- The `vix-alert` CLI (including `--period` and `--json`) MUST keep its current arguments,
  defaults, output format and exit behavior.
- The public `VIXAnalyzer` API (`fetch_data`, `calculate_statistics`, `get_summary`,
  `to_dict`) MUST keep its signatures, return shapes and computed values.
- The VIX data-source fallback order and the threshold math (mean, std, ±1/±2 std) MUST NOT
  change.
- New features MUST reach VIX functionality by importing and wrapping `vix_alert` from new
  modules. They MUST NOT edit logic in `src/vix_alert/`.
- Regression tests MUST pin the current CLI output and API results, and MUST pass in every
  feature's done gate.

Rationale: `vix_alert` is a working, published package (0.1.0) and the base the dashboard
grows from. The dashboard builds around it, never into it.

### IV. Local-First and Private

The app MUST run fully on the owner's machine and keep the owner's data and credentials
private.

- Secrets (Twilio credentials, phone numbers, API keys) MUST come only from `.env` or the
  environment. They MUST NOT appear in code, config files under version control, logs or
  error messages. Data-provider account logins follow the stricter rules below.
- Data-provider account credentials (for example the S&P Capital IQ Pro email and password
  used on the web login at `https://www.capitaliq.spglobal.com`) MUST follow these rules:
  - Preferred: no stored password. The owner logs in by hand once in a persistent browser
    profile, and the download module reuses that session until it expires.
  - If a password is stored, it MUST live in the OS credential store (Windows Credential
    Manager via `keyring`), not in `.env`, code or any file in the repo. Only the download
    module reads it, at login time.
  - The app MUST NOT automate or bypass MFA, CAPTCHA or SSO prompts. It pauses and hands
    control to the owner.
  - Browser profiles, cookies and session tokens are secrets. They MUST be stored outside
    the repo (path from config) and never committed, copied or uploaded.
  - Credentials MUST be sent only to the provider's own login domain. They MUST NOT appear
    in logs, error messages, screenshots or browser traces; capture is off during login.
    URLs carrying session or password-reset tokens MUST NOT be logged or stored.
  - Credential-based download is off by default and runs only on the owner's local machine.
    It MUST NOT be enabled on a cloud deployment.
- Data folders (`data/inbox/`, `data/processed/`, `data/store/`) and `.env` MUST be
  git-ignored.
- The app MUST NOT send telemetry or analytics to third parties. Outbound network calls are
  limited to configured data sources and the configured notification provider.
- Configuration MUST come from environment variables or a config file, with no hard-coded
  Windows paths, so a later private cloud deploy needs no code changes.
- Every notification path MUST support a dry-run mode that prints messages instead of
  sending them.

Rationale: single-user personal tool holding licensed data and paid credentials.

### V. Small, Reviewable Steps

Work MUST move one Spec Kit feature at a time, in small changes the owner can review.

- Each feature has its own spec, plan and tasks, and follows the phase order in
  `doc/PROJECT_BRIEF.md` §10 unless the owner reorders it.
- All tests MUST pass before a feature is considered done and before the next one starts.
- Open questions MUST NOT block progress: use the documented default and leave a
  `TODO(owner)` note.

Rationale: small steps keep each change easy to verify and easy to revert.

### VI. Simple Over Clever

Stay with the chosen stack and add complexity only when a concrete need justifies it.

- Stack: Python + Streamlit + pandas/numpy, managed with uv.
- Each new runtime dependency MUST be justified in the feature's plan (what it does, why the
  current stack cannot do it).
- No speculative abstractions, plugin systems or generic frameworks for a single use.
- Optional modules (such as the CIQ browser agent) MUST be separately switchable and off by
  default.

Rationale: one owner maintains this; every extra moving part is a long-term cost.

### VII. Inform, Never Trade

The app supports decisions. It MUST NOT place, stage or submit orders, and MUST NOT connect
to any brokerage or trading API.

- Alerts and digests describe conditions (band crossings, percentile moves, stale data); they
  MUST NOT phrase output as trade instructions.

Rationale: keeps the system's failure modes limited to bad information, which the owner can
check, rather than unintended trades.

## Technology & Data Constraints

- **Runtime**: Python 3.12 is the required interpreter. Code MUST run on 3.12; features MUST
  NOT depend on behavior from other Python versions.
- **Environment and dependencies**: uv is the only tool for environments and dependencies.
  Dependencies are declared in `pyproject.toml` and locked in `uv.lock`; both MUST be committed
  together. Commands run through `uv run` (for example `uv run pytest`). Ad-hoc `pip install`
  into the project environment is not allowed.
- **Tests**: pytest is the only test framework. Tests live in `tests/`, with sample data in
  `tests/fixtures/`.
- **UI**: Streamlit.
- **Layout**: `src/vix_alert/` stays as is; new code lives in its own package(s) beside it
  (proposed `src/market_dash/`, refined in the plan phase).
- **Data source**: S&P Capital IQ Pro CSV exports placed manually in `data/inbox/`. The parser
  MUST follow the ingest contract in `doc/PROJECT_BRIEF.md` §5 (ticker from the column label,
  frequency from the column label, newest-first rows re-sorted ascending, thousands separators
  stripped, `NM`/`NA`/blank treated as missing).
- **Watchlist**: an editable config file (YAML or TOML) under version control is the source of
  truth. The spreadsheet import is a one-time seed, not a sync.
- **Automated downloads**: any automated retrieval from Capital IQ MUST NOT be built or enabled
  until the owner confirms the license terms allow it. When built, it MUST be off by default,
  MUST handle credentials, sessions and MFA as Principle IV requires, and MUST write the same
  CSV format as manual exports. The current access path is the web login (no Excel plug-in).
- **Notifications**: Twilio SMS only, using env-var names `TWILIO_ACCOUNT_SID`,
  `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`, `RECIPIENT_PHONE_NUMBER`. Alerts fire once per
  crossing and re-arm after the value crosses back, unless the owner changes the policy.

## Development Workflow & Quality Gates

- **Workflow**: `/speckit-specify` → `/speckit-clarify` (as needed) → `/speckit-plan` →
  `/speckit-tasks` → `/speckit-implement`, one feature at a time.
- **Plan gate**: every plan MUST include a Constitution Check that lists each principle and
  how the feature complies, or records a justified exception.
- **Test gate**:
  - Numeric code: tests against known values (Principle I).
  - Ingest code: tests using real sample CSVs in `tests/fixtures/`, including malformed and
    duplicate inputs.
  - `vix_alert`: pytest regression tests pinning the CLI output and `VIXAnalyzer` API
    (Principle III), using mocked data sources so they run offline.
  - Notification code: tests run in dry-run mode only; tests MUST NOT send real messages.
- **Done gate**: `uv run pytest` passes on Python 3.12, the `vix-alert` CLI still runs with
  unchanged output, and no secrets or data files are staged.
- **Commits**: small and focused; one feature branch per Spec Kit feature.

## Governance

This constitution overrides other project conventions where they conflict. The project brief
(`doc/PROJECT_BRIEF.md`) supplies requirements and defaults; this document supplies the rules
every feature must follow.

- **Amendments**: proposed via `/speckit-constitution`, approved by the owner, and recorded
  with a Sync Impact Report. Amendments that change existing obligations MUST note which
  in-flight specs or plans need updating.
- **Versioning** (semantic):
  - MAJOR: a principle is removed or redefined in a backward-incompatible way.
  - MINOR: a principle or section is added, or guidance is materially expanded.
  - PATCH: clarifications and wording fixes with no change in meaning.
- **Compliance review**: each plan's Constitution Check and each feature's done gate are where
  compliance is verified. Exceptions MUST be written down with a reason in the plan's
  complexity or exceptions section; unexplained deviations are defects.

**Version**: 2.1.0 | **Ratified**: 2026-12-07 | **Last Amended**: 2026-12-07
