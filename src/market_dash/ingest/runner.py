"""Run an ingest over the drop folder (research.md R10, FR-001..FR-004, FR-019..FR-021).

Per file, in name order:
1. parse and validate fully in memory;
2. rejected -> log row, then move to rejected/;
3. accepted -> one transaction (observations + series + log row), commit, then move to
   processed/. If the move fails, the file stays in the inbox; the next run is a no-op for
   it (FR-016) and moves it.
Non-.csv files are logged as skipped and never moved.
"""

from __future__ import annotations

import secrets
import shutil
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

from market_dash.config import Settings
from market_dash.ingest.ciq_csv import ParsedExport, Rejection, parse_export
from market_dash.store import open_store
from market_dash.watchlist.model import (
    DEFAULT_REVIEW_LEVEL,
    Watchlist,
    WatchlistError,
    load_watchlist,
)


@dataclass
class FileResult:
    file_name: str
    outcome: str  # accepted | rejected | skipped
    reason: str | None = None
    ticker: str | None = None
    frequency: str | None = None
    metrics_found: tuple[str, ...] = ()
    metrics_not_provided: tuple[str, ...] = ()
    first_date: str | None = None
    last_date: str | None = None
    export_date: str | None = None
    export_date_source: str | None = None
    rows_in_file: int | None = None
    rows_added: int | None = None
    rows_changed: int | None = None
    rows_unchanged: int | None = None
    missing_counts: dict[str, int] = field(default_factory=dict)
    nonpositive_counts: dict[str, int] = field(default_factory=dict)
    above_review_counts: dict[str, int] = field(default_factory=dict)
    ignored_columns: list[str] = field(default_factory=list)
    on_watchlist: bool | None = None
    moved_to: str | None = None
    move_error: str | None = None
    log_id: int | None = None


@dataclass
class RunResult:
    run_id: str
    started_at: str
    inbox: str
    review_level: float
    watchlist_warning: str | None
    files: list[FileResult]

    @property
    def accepted(self) -> int:
        return sum(f.outcome == "accepted" for f in self.files)

    @property
    def rejected(self) -> int:
        return sum(f.outcome == "rejected" for f in self.files)

    @property
    def skipped(self) -> int:
        return sum(f.outcome == "skipped" for f in self.files)

    @property
    def move_errors(self) -> int:
        return sum(f.move_error is not None for f in self.files)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["summary"] = {
            "accepted": self.accepted,
            "rejected": self.rejected,
            "skipped": self.skipped,
            "move_errors": self.move_errors,
        }
        return data


def load_watchlist_for_ingest(path: Path) -> tuple[Watchlist | None, str | None]:
    """The watchlist if usable, else a one-line warning (ingest continues either way)."""
    try:
        return load_watchlist(path), None
    except FileNotFoundError:
        return None, (
            f"watchlist not found at {path}; tickers are not checked. Copy "
            "config/watchlist.example.toml there or run `market-dash seed-watchlist`."
        )
    except WatchlistError as exc:
        return None, (
            f"watchlist at {path} has {len(exc.problems)} error(s); tickers are not checked. "
            "Run `market-dash check-watchlist` for details."
        )


def unique_destination(folder: Path, name: str) -> Path:
    """``folder/name``, or ``name (2).ext``, ``name (3).ext``... if taken (FR-004)."""
    candidate = folder / name
    stem, suffix = Path(name).stem, Path(name).suffix
    n = 2
    while candidate.exists():
        candidate = folder / f"{stem} ({n}){suffix}"
        n += 1
    return candidate


def move_file(source: Path, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    destination = unique_destination(folder, source.name)
    shutil.move(str(source), str(destination))
    return destination


def run_ingest(
    settings: Settings,
    *,
    now: datetime | None = None,
    today: date | None = None,
) -> RunResult:
    now = now or datetime.now(timezone.utc)
    today = today or date.today()
    started_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    run_id = f"{now.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}"

    for folder in (settings.inbox, settings.processed, settings.rejected):
        folder.mkdir(parents=True, exist_ok=True)

    watchlist, warning = load_watchlist_for_ingest(settings.watchlist)
    review_level = watchlist.settings.review_level if watchlist else DEFAULT_REVIEW_LEVEL

    result = RunResult(run_id, started_at, str(settings.inbox), review_level, warning, [])
    entries = sorted((p for p in settings.inbox.iterdir() if p.is_file()), key=lambda p: p.name)

    with open_store(settings.store) as store:
        for path in entries:
            base_log = {"run_id": run_id, "logged_at": started_at, "file_name": path.name}

            if path.suffix.lower() != ".csv":
                reason = "not a .csv file"
                log_id = store.log_file({**base_log, "outcome": "skipped", "reason": reason})
                result.files.append(FileResult(path.name, "skipped", reason=reason, log_id=log_id))
                continue

            parsed = parse_export(path, today=today, ingest_time=now, review_level=review_level)

            if isinstance(parsed, Rejection):
                log_id = store.log_file(
                    {
                        **base_log,
                        "outcome": "rejected",
                        "reason": parsed.reason,
                        "ticker": parsed.ticker,
                        "frequency": parsed.frequency,
                    }
                )
                file_result = FileResult(
                    path.name,
                    "rejected",
                    reason=parsed.reason,
                    ticker=parsed.ticker,
                    frequency=parsed.frequency,
                    log_id=log_id,
                )
                _move(store, file_result, path, settings.rejected)
                result.files.append(file_result)
                continue

            file_result = _accepted_result(parsed, watchlist)
            counts = store.write_export(parsed.to_store(), {**base_log, **_accepted_log(parsed, file_result)})
            file_result.log_id = counts.log_id
            file_result.rows_added = counts.added
            file_result.rows_changed = counts.changed
            file_result.rows_unchanged = counts.unchanged
            _move(store, file_result, path, settings.processed)
            result.files.append(file_result)

    return result


def _accepted_result(parsed: ParsedExport, watchlist: Watchlist | None) -> FileResult:
    return FileResult(
        file_name=parsed.file_name,
        outcome="accepted",
        ticker=parsed.ticker,
        frequency=parsed.frequency,
        metrics_found=parsed.metrics_found,
        metrics_not_provided=parsed.metrics_not_provided,
        first_date=parsed.first_date.isoformat(),
        last_date=parsed.last_date.isoformat(),
        export_date=parsed.export_date.isoformat(),
        export_date_source=parsed.export_date_source,
        rows_in_file=len(parsed.rows),
        missing_counts=dict(parsed.missing_counts),
        nonpositive_counts=dict(parsed.nonpositive_counts),
        above_review_counts=dict(parsed.above_review_counts),
        ignored_columns=list(parsed.ignored_columns),
        on_watchlist=(parsed.ticker in watchlist) if watchlist is not None else None,
    )


def _accepted_log(parsed: ParsedExport, fr: FileResult) -> dict:
    return {
        "outcome": "accepted",
        "ticker": fr.ticker,
        "frequency": fr.frequency,
        "export_date": fr.export_date,
        "export_date_source": fr.export_date_source,
        "metrics_found": list(fr.metrics_found),
        "first_date": fr.first_date,
        "last_date": fr.last_date,
        "rows_in_file": fr.rows_in_file,
        "missing_counts": fr.missing_counts,
        "nonpositive_counts": fr.nonpositive_counts,
        "above_review_counts": fr.above_review_counts,
        "ignored_columns": fr.ignored_columns,
        "on_watchlist": fr.on_watchlist,
    }


def _move(store, file_result: FileResult, path: Path, folder: Path) -> None:
    try:
        destination = move_file(path, folder)
    except OSError as exc:
        file_result.move_error = f"could not move to {folder}: {exc}"
        return
    file_result.moved_to = destination.name
    store.set_moved_to(file_result.log_id, destination.name)
