"""Parse and validate one Capital IQ chart export.

Contract: specs/001-ciq-ingest-watchlist-seed/contracts/ciq-export-format.md
Decisions: research.md R4 (csv module, header pattern), R5 (dates, ISO weeks), R6 (export date).

``parse_export`` never raises for bad input: it returns a :class:`Rejection` whose reason names
the row and/or column (rows count the header as row 1, like a text editor's line number).
"""

from __future__ import annotations

import csv
import io
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from market_dash.store import METRIC_COLUMNS, ExportIn, ObservationIn
from market_dash.valuation.quality import Quality, above_review_level, classify

PRICING_DATE = "Pricing Date"
MISSING_TOKENS = frozenset({"", "NM", "NA", "-"})

LABEL_PATTERN = re.compile(
    r"^(?P<ticker>[^|]+?) \| (?P<field>.+?)(?: \((?P<freq>Daily|Weekly)\))?(?:\((?P<unit>[^)]*)\))?$"
)
FILE_NAME_PATTERN = re.compile(
    r"^(?P<name>.+)_Chart_(?P<mm>\d{2})_(?P<dd>\d{2})_(?P<yyyy>\d{4})(?: \(\d+\))?\.csv$",
    re.IGNORECASE,
)

# field text with spaces removed, lower case -> stored column
FIELD_MAP: dict[str, str] = {
    "shareprice-close": "close",
    "shareprice": "close",
    "shareprice-open": "open",
    "shareprice-high": "high",
    "shareprice-low": "low",
    "volume": "volume",
    "price/eps(ltm)": "pe",
    "price/book(ltm)": "pb",
    "price/sales(ltm)": "ps",
}


@dataclass(frozen=True)
class Rejection:
    file_name: str
    reason: str
    ticker: str | None = None
    frequency: str | None = None


@dataclass(frozen=True)
class ParsedRow:
    line: int
    obs_date: date
    period_key: str
    values: dict[str, float | int | None]


@dataclass(frozen=True)
class ParsedExport:
    file_name: str
    ticker: str
    frequency: str  # "daily" | "weekly"
    export_date: date
    export_date_source: str  # "filename" | "ingest_time"
    columns: frozenset[str]  # stored columns the file provides
    rows: tuple[ParsedRow, ...]  # ascending by date
    ignored_columns: tuple[str, ...] = ()
    missing_counts: dict[str, int] = field(default_factory=dict)
    nonpositive_counts: dict[str, int] = field(default_factory=dict)
    above_review_counts: dict[str, int] = field(default_factory=dict)

    @property
    def metrics_found(self) -> tuple[str, ...]:
        return tuple(sorted(m for m in METRIC_COLUMNS if m in self.columns))

    @property
    def metrics_not_provided(self) -> tuple[str, ...]:
        return tuple(sorted(m for m in METRIC_COLUMNS if m not in self.columns))

    @property
    def first_date(self) -> date:
        return self.rows[0].obs_date

    @property
    def last_date(self) -> date:
        return self.rows[-1].obs_date

    def to_store(self) -> ExportIn:
        return ExportIn(
            ticker=self.ticker,
            frequency=self.frequency,
            export_date=self.export_date,
            provided_columns=self.columns,
            rows=[ObservationIn(r.period_key, r.obs_date, r.values) for r in self.rows],
        )


class _Reject(Exception):
    def __init__(self, reason: str, ticker: str | None = None, frequency: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.ticker = ticker
        self.frequency = frequency


def export_date_from_name(file_name: str) -> date | None:
    match = FILE_NAME_PATTERN.match(file_name)
    if not match:
        return None
    try:
        return date(int(match["yyyy"]), int(match["mm"]), int(match["dd"]))
    except ValueError:
        return None


def period_key(obs_date: date, frequency: str) -> str:
    if frequency == "weekly":
        year, week, _ = obs_date.isocalendar()
        return f"{year}-W{week:02d}"
    return obs_date.isoformat()


def clean_label(label: str) -> str:
    return label.strip().strip('"').strip()


def parse_export(
    path: Path,
    *,
    today: date,
    ingest_time: datetime,
    review_level: float,
) -> ParsedExport | Rejection:
    path = Path(path)
    try:
        return _parse(path, today=today, ingest_time=ingest_time, review_level=review_level)
    except _Reject as rej:
        return Rejection(path.name, rej.reason, rej.ticker, rej.frequency)


def _parse(path: Path, *, today: date, ingest_time: datetime, review_level: float) -> ParsedExport:
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise _Reject("file is not UTF-8 text") from None

    reader = csv.reader(io.StringIO(text, newline=""))
    lines: list[tuple[int, list[str]]] = []
    for row in reader:
        if any(cell.strip() for cell in row):
            lines.append((reader.line_num, row))
    if len(lines) < 2:
        raise _Reject("file has no data rows")

    header_line, header = lines[0]
    labels = [clean_label(h) for h in header]

    # --- columns ------------------------------------------------------------------------
    date_index = next((i for i, lab in enumerate(labels) if lab.lower() == PRICING_DATE.lower()), None)
    if date_index is None:
        raise _Reject(f'missing column "{PRICING_DATE}"')

    tickers: list[str] = []
    freqs: set[str] = set()
    column_of: dict[str, int] = {}
    ignored: list[str] = []
    for index, label in enumerate(labels):
        if index == date_index:
            continue
        match = LABEL_PATTERN.match(label)
        if not match:
            ignored.append(label)
            continue
        ticker = match["ticker"].strip()
        if ticker not in tickers:
            tickers.append(ticker)
        if match["freq"]:
            freqs.add(match["freq"])
        stored = FIELD_MAP.get(re.sub(r"\s+", "", match["field"]).lower())
        if stored is None:
            ignored.append(label)
            continue
        if stored in column_of:
            raise _Reject(
                f'two columns for the same field: "{labels[column_of[stored]]}" and "{label}"'
            )
        column_of[stored] = index

    ticker = tickers[0] if len(tickers) == 1 else None
    frequency = next(iter(freqs)).lower() if len(freqs) == 1 else None

    if "close" not in column_of:
        raise _Reject("missing close price column", ticker, frequency)
    if not any(m in column_of for m in METRIC_COLUMNS):
        raise _Reject("no valuation multiple columns (P/E, P/B, P/S)", ticker, frequency)
    if len(tickers) > 1:
        raise _Reject(f"columns name more than one ticker: {', '.join(sorted(tickers))}")
    if len(freqs) > 1:
        raise _Reject(f"mixed frequencies: {', '.join(sorted(freqs))}", ticker)
    if not freqs:
        raise _Reject("no frequency (Daily or Weekly) in the column labels", ticker)
    assert ticker is not None and frequency is not None

    # --- rows ---------------------------------------------------------------------------
    parsed: list[ParsedRow] = []
    first_line_of_date: dict[date, int] = {}
    first_line_of_week: dict[str, tuple[int, date]] = {}
    for line, row in lines[1:]:
        if len(row) != len(header):
            raise _Reject(f"row {line}: expected {len(header)} cells, found {len(row)}", ticker, frequency)

        raw_date = row[date_index].strip()
        try:
            obs_date = datetime.strptime(raw_date, "%m/%d/%Y").date()
        except ValueError:
            raise _Reject(
                f'row {line}, column "{PRICING_DATE}": invalid date "{raw_date}"', ticker, frequency
            ) from None
        if obs_date > today:
            raise _Reject(f"row {line}: date {obs_date.isoformat()} is in the future", ticker, frequency)
        if obs_date in first_line_of_date:
            raise _Reject(
                f"rows {first_line_of_date[obs_date]} and {line}: duplicate date {obs_date.isoformat()}",
                ticker,
                frequency,
            )
        first_line_of_date[obs_date] = line

        key = period_key(obs_date, frequency)
        if frequency == "weekly":
            if key in first_line_of_week:
                other_line, other_date = first_line_of_week[key]
                a, b = sorted([other_date, obs_date])
                raise _Reject(
                    f"rows {other_line} and {line}: {a.isoformat()} and {b.isoformat()} "
                    f"fall in the same week ({key})",
                    ticker,
                    frequency,
                )
            first_line_of_week[key] = (line, obs_date)

        values: dict[str, float | int | None] = {}
        for stored, index in column_of.items():
            values[stored] = _number(row[index], line, labels[index], stored, ticker, frequency)
        if values["close"] is None:
            raise _Reject(f"row {line}: close price is missing", ticker, frequency)
        parsed.append(ParsedRow(line, obs_date, key, values))

    parsed.sort(key=lambda r: r.obs_date)

    # --- counts (FR-012, FR-019) -------------------------------------------------------
    missing: Counter[str] = Counter()
    nonpositive: Counter[str] = Counter()
    above: Counter[str] = Counter()
    for r in parsed:
        for metric in METRIC_COLUMNS:
            if metric not in column_of:
                continue
            value = r.values[metric]
            quality = classify(value, metric, None)
            if quality is Quality.MISSING:
                missing[metric] += 1
            elif quality is Quality.NOT_MEANINGFUL:
                nonpositive[metric] += 1
            if above_review_level(value, review_level):
                above[metric] += 1

    from_name = export_date_from_name(path.name)
    return ParsedExport(
        file_name=path.name,
        ticker=ticker,
        frequency=frequency,
        export_date=from_name or ingest_time.date(),
        export_date_source="filename" if from_name else "ingest_time",
        columns=frozenset(column_of),
        rows=tuple(parsed),
        ignored_columns=tuple(ignored),
        missing_counts=dict(sorted(missing.items())),
        nonpositive_counts=dict(sorted(nonpositive.items())),
        above_review_counts=dict(sorted(above.items())),
    )


def _number(cell: str, line: int, label: str, stored: str, ticker: str, frequency: str):
    text = cell.strip()
    if text.upper() in MISSING_TOKENS:
        return None
    try:
        value = float(text.replace(",", ""))
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise _Reject(f'row {line}, column "{label}": not a number "{text}"', ticker, frequency)
    if stored == "volume":
        return int(round(value))
    return value
