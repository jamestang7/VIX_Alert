"""``market-dash`` command line (contracts/cli.md). ``vix-alert`` is separate and unchanged.

Exit codes: 0 success or nothing to do; 1 finished but needs attention (rejected files, move
failures, watchlist errors, seed refused); 2 usage or configuration error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from market_dash.config import Settings, load_settings
from market_dash.ingest.runner import FileResult, RunResult, run_ingest
from market_dash.store import IngestRecord, StoreError, open_store
from market_dash.watchlist.model import WatchlistError, load_watchlist

EXIT_OK, EXIT_ATTENTION, EXIT_USAGE = 0, 1, 2
EXAMPLE_WATCHLIST = "config/watchlist.example.toml"


def build_parser() -> argparse.ArgumentParser:
    def locations(*names: str) -> argparse.ArgumentParser:
        parent = argparse.ArgumentParser(add_help=False)
        group = parent.add_argument_group("locations (override MARKET_DASH_* environment variables)")
        for name in names:
            group.add_argument(f"--{name}", metavar="PATH", dest=f"path_{name}")
        return parent

    ingest_paths = locations("inbox", "processed", "rejected", "store", "watchlist")
    store_path = locations("store")
    watchlist_path = locations("watchlist")

    parser = argparse.ArgumentParser(
        prog="market-dash",
        description="Capital IQ ingest and owner watchlist for the market valuation dashboard.",
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    p = sub.add_parser("ingest", parents=[ingest_paths], help="ingest every .csv file in the inbox")
    p.add_argument("--json", action="store_true", help="print the run as JSON")

    p = sub.add_parser("log", parents=[store_path], help="show ingest-log records, newest first")
    p.add_argument("--last", type=int, default=20, metavar="N", help="records to show (default 20)")
    p.add_argument("--rejected", action="store_true", help="rejected files only")
    p.add_argument("--ticker", metavar="T")
    p.add_argument("--run", metavar="RUN_ID")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("seed-watchlist", parents=[watchlist_path], help="one-time seed from the Wind sheets")
    p.add_argument("--stocks", required=True, metavar="STOCK_XLSX", help="美股核心资产 sheet")
    p.add_argument("--indices", metavar="INDEX_XLSX", help="美国宽基指数 sheet (adds DJI, RUI, SOX)")
    p.add_argument("--replace", action="store_true", help="overwrite an existing watchlist (keeps a backup)")
    p.add_argument("--dry-run", action="store_true", help="print the result; write nothing")
    p.add_argument(
        "--target",
        action="append",
        default=[],
        metavar="TICKER:METRIC=V1[,V2]",
        help="target multiples for an entry, e.g. AAAA:pb=4.0,4.5 (repeatable)",
    )

    sub.add_parser("check-watchlist", parents=[watchlist_path], help="validate the watchlist file")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    overrides = {k: getattr(args, f"path_{k}", None) for k in ("inbox", "processed", "rejected", "store", "watchlist")}
    try:
        settings = load_settings(overrides)
        handler = {
            "ingest": cmd_ingest,
            "log": cmd_log,
            "seed-watchlist": cmd_seed,
            "check-watchlist": cmd_check,
        }[args.command]
        return handler(args, settings)
    except StoreError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE


def _display(path: Path, settings: Settings) -> str:
    try:
        return Path(path).relative_to(settings.home).as_posix()
    except ValueError:
        return str(path)


# --- ingest -------------------------------------------------------------------------------


def _counts_text(counts: dict[str, int]) -> str:
    return ", ".join(f"{metric} {n}" for metric, n in counts.items())


def _metrics_text(found: tuple[str, ...] | list[str], not_provided: tuple[str, ...] | list[str]) -> str:
    text = ",".join(found)
    if not_provided:
        text += f" ({', '.join(not_provided)} not provided)"
    return text


def _rows_text(n, added, changed, unchanged) -> str:
    return f"{n} rows: {added} added, {changed} changed, {unchanged} unchanged"


def format_run(result: RunResult, settings: Settings) -> str:
    out = [f"Ingest run {result.started_at}  inbox: {_display(Path(result.inbox), settings)}"]
    if result.watchlist_warning:
        out.append(f"warning: {result.watchlist_warning}")
    if not result.files:
        out.append("  No files in the inbox.")
    pad = " " * 12
    for f in result.files:
        if f.outcome == "skipped":
            out.append(f"  SKIPPED   {f.file_name}  ({f.reason})")
            continue
        if f.outcome == "rejected":
            out.append(f"  REJECTED  {f.file_name}")
            where = f"  -> {_display(settings.rejected / f.moved_to, settings)}" if f.moved_to else ""
            out.append(f"{pad}{f.reason}{where}")
        else:
            out.append(f"  ACCEPTED  {f.file_name}")
            out.append(
                f"{pad}{f.ticker} {f.frequency}  {_metrics_text(f.metrics_found, f.metrics_not_provided)}  "
                f"{f.first_date}..{f.last_date}  "
                + _rows_text(f.rows_in_file, f.rows_added, f.rows_changed, f.rows_unchanged)
            )
            out.extend(f"{pad}note: {note}" for note in _notes(f, result))
        if f.move_error:
            out.append(f"{pad}warning: {f.move_error}; the file stays in the inbox")
    out.append(
        f"Summary: {result.accepted} accepted, {result.rejected} rejected, {result.skipped} skipped."
        "  Log: market-dash log"
    )
    return "\n".join(out)


def _notes(f: FileResult, result: RunResult) -> list[str]:
    notes = []
    if f.missing_counts:
        notes.append(f"missing: {_counts_text(f.missing_counts)}")
    if f.nonpositive_counts:
        notes.append(f"zero/negative: {_counts_text(f.nonpositive_counts)}")
    if f.above_review_counts:
        notes.append(f"above review level {result.review_level:g}: {_counts_text(f.above_review_counts)}")
    if f.ignored_columns:
        notes.append(f"ignored columns: {', '.join(f.ignored_columns)}")
    if f.export_date_source == "ingest_time":
        notes.append(
            "file name has no _Chart_MM_DD_YYYY export date; today's date was used, "
            "so this file counts as the newest export"
        )
    if f.on_watchlist is False:
        notes.append(f"{f.ticker} not on watchlist")
    elif f.on_watchlist is None:
        notes.append("watchlist unavailable")
    return notes


def cmd_ingest(args, settings: Settings) -> int:
    result = run_ingest(settings)
    if args.json:
        print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
    else:
        print(format_run(result, settings))
    return EXIT_ATTENTION if (result.rejected or result.move_errors) else EXIT_OK


# --- log ----------------------------------------------------------------------------------


def format_record(r: IngestRecord) -> list[str]:
    head = f"#{r.id}  {r.logged_at}  {r.outcome.upper():<8}  {r.file_name}"
    pad = " " * 6
    lines = [head]
    if r.outcome == "accepted":
        all_metrics = ("pb", "pe", "ps")
        lines.append(
            f"{pad}{r.ticker} {r.frequency}  "
            f"{_metrics_text(r.metrics_found, [m for m in all_metrics if m not in r.metrics_found])}  "
            f"{r.first_date}..{r.last_date}  "
            + _rows_text(r.rows_in_file, r.rows_added, r.rows_changed, r.rows_unchanged)
        )
        if r.missing_counts:
            lines.append(f"{pad}missing: {_counts_text(r.missing_counts)}")
        if r.nonpositive_counts:
            lines.append(f"{pad}zero/negative: {_counts_text(r.nonpositive_counts)}")
        if r.above_review_counts:
            lines.append(f"{pad}above review level: {_counts_text(r.above_review_counts)}")
        if r.ignored_columns:
            lines.append(f"{pad}ignored columns: {', '.join(r.ignored_columns)}")
        if r.on_watchlist is False:
            lines.append(f"{pad}not on watchlist")
    elif r.reason:
        lines.append(f"{pad}{r.reason}")
    if r.outcome != "skipped":
        lines.append(f"{pad}moved to: {r.moved_to}" if r.moved_to else f"{pad}not moved (still in the inbox)")
    lines.append(f"{pad}run: {r.run_id}")
    return lines


def cmd_log(args, settings: Settings) -> int:
    if args.last < 1:
        print("error: --last must be at least 1", file=sys.stderr)
        return EXIT_USAGE
    if not settings.store.exists():
        records: list[IngestRecord] = []
    else:
        with open_store(settings.store) as store:
            records = store.ingest_log(
                args.last, rejected_only=args.rejected, ticker=args.ticker, run_id=args.run
            )
    if args.json:
        print(json.dumps([r.to_dict() for r in records], indent=2, ensure_ascii=False))
    elif not records:
        print("No ingest-log records.")
    else:
        print("\n".join(line for r in records for line in format_record(r)))
    return EXIT_OK


# --- watchlist ----------------------------------------------------------------------------


def cmd_seed(args, settings: Settings) -> int:
    from market_dash.watchlist.seed import SeedError, SeedRefused, seed_watchlist
    from market_dash.watchlist.wind_sheet import SheetFormatError

    for label, path in (("--stocks", args.stocks), ("--indices", args.indices)):
        if path and not Path(path).is_file():
            print(f"error: {label} file not found: {path}", file=sys.stderr)
            return EXIT_USAGE
    try:
        result = seed_watchlist(
            Path(args.stocks),
            Path(args.indices) if args.indices else None,
            settings.watchlist,
            replace=args.replace,
            dry_run=args.dry_run,
            targets=args.target,
        )
    except SeedRefused as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_ATTENTION
    except SheetFormatError as exc:
        print(f"error: {exc}. Nothing was written.", file=sys.stderr)
        return EXIT_USAGE
    except (SeedError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE

    total = len(result.watchlist.entries)
    target = _display(result.path, settings)
    source_text = f"{result.from_stock_sheet} from stock sheet, {result.from_index_sheet} from index sheet"
    if result.written:
        print(f"Seeded {total} entries ({source_text}) -> {target}")
        if result.backup:
            print(f"Previous watchlist kept as {_display(result.backup, settings)}")
    else:
        print(f"Dry run: would seed {total} entries ({source_text}) -> {target}; nothing written")
    by_metric = result.band_sets_by_metric
    print(
        f"Band sets: {result.watchlist.band_set_count} "
        f"(pe {by_metric['pe']}, pb {by_metric['pb']}, ps {by_metric['ps']})"
    )
    print(f"Review list ({len(result.review)}):")
    for ticker, note in result.review:
        print(f"  {ticker:<6} {note}")
    return EXIT_OK


def cmd_check(args, settings: Settings) -> int:
    path = settings.watchlist
    try:
        watchlist = load_watchlist(path)
    except FileNotFoundError:
        print(
            f"No watchlist at {_display(path, settings)}. Create it by copying {EXAMPLE_WATCHLIST} "
            "there and editing it, or run `market-dash seed-watchlist --stocks <sheet.xlsx>`.",
            file=sys.stderr,
        )
        return EXIT_USAGE
    except WatchlistError as exc:
        for problem in exc.problems:
            print(problem)
        print(f"{len(exc.problems)} problem(s) in {_display(path, settings)}")
        return EXIT_ATTENTION
    print(
        f"OK: {len(watchlist.entries)} entries, {watchlist.band_set_count} band sets, "
        f"{watchlist.review_note_count} review notes"
    )
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
