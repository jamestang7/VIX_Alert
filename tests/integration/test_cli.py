"""market-dash command-line tests: output format and exit codes (contracts/cli.md)."""

import json
import re
import shutil
from pathlib import Path

import pytest

from market_dash.cli import main

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "ciq"
REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def home(project_home, no_network):
    return project_home


def drop(home: Path, sub: str, *names: str) -> None:
    inbox = home / "data" / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    for name in names:
        shutil.copy(FIX / sub / name, inbox / name)


def run(capsys, *argv: str) -> tuple[int, str, str]:
    code = main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


# --- ingest -------------------------------------------------------------------------------


def test_ingest_text_output(home, capsys):
    drop(home, "good", "Zeta Corp_Chart_11_30_2026.csv", "Pe Only Co_Chart_11_17_2026.csv")
    code, out, _ = run(capsys, "ingest")
    assert code == 0
    lines = out.splitlines()
    assert re.match(r"^Ingest run \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ  inbox: data/inbox$", lines[0])
    assert lines[1].startswith("warning: watchlist not found")
    assert "  ACCEPTED  Pe Only Co_Chart_11_17_2026.csv" in lines
    assert (
        "            PEO weekly  pe (pb, ps not provided)  2026-09-18..2026-11-17  "
        "10 rows: 10 added, 0 changed, 0 unchanged" in lines
    )
    assert (
        "            ZZZ daily  pb,pe,ps  2026-10-19..2026-11-27  "
        "30 rows: 30 added, 0 changed, 0 unchanged" in lines
    )
    assert "            note: watchlist unavailable" in lines
    assert lines[-1] == "Summary: 2 accepted, 0 rejected, 0 skipped.  Log: market-dash log"


def test_ingest_json(home, capsys):
    drop(home, "good", "Quux Inc_Chart_11_27_2026.csv")
    code, out, _ = run(capsys, "ingest", "--json")
    data = json.loads(out)
    assert code == 0
    assert data["summary"] == {"accepted": 1, "rejected": 0, "skipped": 0, "move_errors": 0}
    f = data["files"][0]
    assert (f["ticker"], f["frequency"], f["rows_added"]) == ("QQQX", "weekly", 10)


def test_ingest_empty_inbox(home, capsys):
    code, out, _ = run(capsys, "ingest")
    assert code == 0 and "No files in the inbox." in out


def test_ingest_rejected_and_skipped(home, capsys):
    drop(home, "broken", "broken_bad_date.csv")
    drop(home, "skip", "notes.crdownload")
    code, out, _ = run(capsys, "ingest")
    assert code == 1
    lines = out.splitlines()
    assert "  REJECTED  broken_bad_date.csv" in lines
    assert (
        '            row 4, column "Pricing Date": invalid date "13/45/2026"'
        "  -> data/rejected/broken_bad_date.csv" in lines
    )
    assert "  SKIPPED   notes.crdownload  (not a .csv file)" in lines
    assert lines[-1].startswith("Summary: 0 accepted, 1 rejected, 1 skipped.")


def test_ingest_note_lines_only_when_nonzero(home, capsys):
    (home / "config").mkdir()
    shutil.copy(REPO_ROOT / "config" / "watchlist.example.toml", home / "config" / "watchlist.toml")
    drop(home, "warn", "warn_missing_tokens.csv")
    _, out, _ = run(capsys, "ingest")
    assert "note: missing: pb 1, pe 3, ps 1" in out
    assert "zero/negative" not in out and "above review level" not in out
    assert "note: WRN not on watchlist" in out
    assert "warning:" not in out

    drop(home, "warn", "warn_nonpositive.csv", "warn_above_review.csv", "renamed export.csv")
    _, out, _ = run(capsys, "ingest")
    assert "note: zero/negative: pe 2" in out
    assert "note: above review level 200: pe 2" in out
    assert "note: file name has no _Chart_MM_DD_YYYY export date" in out


def test_bad_store_is_usage_error(home, capsys, monkeypatch):
    store = home / "data" / "store" / "market.db"
    store.parent.mkdir(parents=True)
    import sqlite3

    conn = sqlite3.connect(store)
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("INSERT INTO meta VALUES ('schema_version', '99')")
    conn.commit()
    conn.close()
    code, _, err = run(capsys, "ingest")
    assert code == 2 and "schema version 99" in err


# --- log ----------------------------------------------------------------------------------


def test_log_views(home, capsys):
    drop(home, "good", "Quux Inc_Chart_11_27_2026.csv")
    drop(home, "broken", "broken_bad_date.csv")
    run(capsys, "ingest")

    code, out, _ = run(capsys, "log")
    assert code == 0
    assert out.index("broken_bad_date.csv") < out.index("Quux Inc")  # newest first
    assert "moved to: Quux Inc_Chart_11_27_2026.csv" in out

    _, out, _ = run(capsys, "log", "--rejected")
    assert "REJECTED  broken_bad_date.csv" in out and "Quux" not in out
    assert 'row 4, column "Pricing Date": invalid date "13/45/2026"' in out

    _, out, _ = run(capsys, "log", "--ticker", "qqqx")
    assert "Quux" in out and "broken" not in out

    _, out, _ = run(capsys, "log", "--last", "1", "--json")
    records = json.loads(out)
    assert len(records) == 1 and records[0]["outcome"] == "rejected"
    run_id = records[0]["run_id"]

    _, out, _ = run(capsys, "log", "--run", run_id, "--json")
    assert len(json.loads(out)) == 2

    _, out, _ = run(capsys, "log", "--run", "nope")
    assert out.strip() == "No ingest-log records."


def test_log_without_store(home, capsys):
    code, out, _ = run(capsys, "log")
    assert code == 0 and "No ingest-log records." in out
    assert not (home / "data" / "store" / "market.db").exists()


def test_log_bad_last(home, capsys):
    assert run(capsys, "log", "--last", "0")[0] == 2


# --- seed-watchlist / check-watchlist -----------------------------------------------------


def test_check_watchlist_missing(home, capsys):
    code, _, err = run(capsys, "check-watchlist")
    assert code == 2
    assert "config/watchlist.example.toml" in err and "seed-watchlist" in err


def test_check_watchlist_ok_and_errors(home, capsys):
    (home / "config").mkdir()
    target = home / "config" / "watchlist.toml"
    shutil.copy(REPO_ROOT / "config" / "watchlist.example.toml", target)
    code, out, _ = run(capsys, "check-watchlist")
    assert code == 0 and out.strip() == "OK: 6 entries, 5 band sets, 4 review notes"

    target.write_text('[[entry]]\nticker = "A"\nname = "A"\ntype = "stock"\nceilings = {pe = "abc"}\n',
                      encoding="utf-8")
    code, out, _ = run(capsys, "check-watchlist")
    assert code == 1
    assert out.splitlines()[0] == "entry \"A\": ceilings.pe: must be a positive number, got 'abc'"


def test_seed_cli(home, capsys, tmp_path):
    from wind_fixtures import make_stock_sheet, make_index_sheet

    stocks = make_stock_sheet(tmp_path / "stocks.xlsx")
    indices = make_index_sheet(tmp_path / "indices.xlsx")

    code, out, _ = run(capsys, "seed-watchlist", "--stocks", str(stocks), "--indices", str(indices), "--dry-run")
    assert code == 0 and out.startswith("Dry run: would seed")
    assert not (home / "config" / "watchlist.toml").exists()

    code, out, _ = run(capsys, "seed-watchlist", "--stocks", str(stocks), "--indices", str(indices),
                       "--target", "AAAA:pb=4.0,4.5")
    lines = out.splitlines()
    assert code == 0
    assert lines[0] == "Seeded 9 entries (7 from stock sheet, 2 from index sheet) -> config/watchlist.toml"
    assert lines[1] == "Band sets: 7 (pe 3, pb 3, ps 1)"
    assert lines[2].startswith("Review list (")
    assert "  EEEE   no bands" in lines

    code, _, err = run(capsys, "seed-watchlist", "--stocks", str(stocks))
    assert code == 1 and "already exists" in err

    code, _, _ = run(capsys, "check-watchlist")
    assert code == 0


def test_seed_cli_errors(home, capsys, tmp_path):
    from wind_fixtures import make_stock_sheet

    code, _, err = run(capsys, "seed-watchlist", "--stocks", str(tmp_path / "missing.xlsx"))
    assert code == 2 and "not found" in err

    bad = make_stock_sheet(tmp_path / "bad.xlsx", drop_headers=["危险值（PS）"])
    code, _, err = run(capsys, "seed-watchlist", "--stocks", str(bad))
    assert code == 2 and "危险值(PS)" in err and "Nothing was written" in err

    good = make_stock_sheet(tmp_path / "good.xlsx")
    code, _, err = run(capsys, "seed-watchlist", "--stocks", str(good), "--target", "AAAA:ev=3")
    assert code == 2 and "metric must be one of" in err
    code, _, err = run(capsys, "seed-watchlist", "--stocks", str(good), "--target", "NOPE:pb=3")
    assert code == 2 and "not in the sheets: NOPE" in err
    assert not (home / "config" / "watchlist.toml").exists()
