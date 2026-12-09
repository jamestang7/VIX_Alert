from pathlib import Path

import pytest

from market_dash.watchlist.model import (
    DEFAULT_REVIEW_LEVEL,
    BandSet,
    WatchlistError,
    load_watchlist,
)

REPO_ROOT = Path(__file__).resolve().parents[2]

VALID = """
[settings]
review_level = 150.0

[[entry]]
ticker = "AAAA"
name = "示例甲(EXAMPLE A)"
wind_code = "AAAA.N"
type = "stock"
target_multiples = { pb = [4.0, 4.5] }
ceilings = { pe = 300.0 }
not_meaningful = ["ps"]
review = ["note"]
notes = "free text"

[entry.bands.pb]
opportunity = 2.0
watch = 3.0
danger = 4.0

[[entry]]
ticker = "IDXA"
name = "示例指数"
type = "index"
"""


def write(tmp_path, text: str) -> Path:
    path = tmp_path / "watchlist.toml"
    path.write_text(text, encoding="utf-8")
    return path


def problems_for(tmp_path, text: str) -> list[str]:
    with pytest.raises(WatchlistError) as excinfo:
        load_watchlist(write(tmp_path, text))
    return excinfo.value.problems


def test_valid_file(tmp_path):
    wl = load_watchlist(write(tmp_path, VALID))
    assert wl.settings.review_level == 150.0
    assert [e.ticker for e in wl.entries] == ["AAAA", "IDXA"]
    a = wl.get("aaaa")
    assert a is not None and a.name == "示例甲(EXAMPLE A)"
    assert a.bands == {"pb": BandSet(opportunity=2.0, watch=3.0, danger=4.0)}
    assert a.target_multiples == {"pb": (4.0, 4.5)}
    assert a.ceilings == {"pe": 300.0}
    assert a.not_meaningful == ("ps",)
    assert a.review == ("note",)
    assert "IDXA" in wl and "ZZZ" not in wl
    assert wl.band_set_count == 1
    assert wl.review_note_count == 1


def test_default_review_level(tmp_path):
    wl = load_watchlist(write(tmp_path, '[[entry]]\nticker="A"\nname="A"\ntype="stock"\n'))
    assert wl.settings.review_level == DEFAULT_REVIEW_LEVEL == 200.0


def test_empty_file_is_valid(tmp_path):
    assert load_watchlist(write(tmp_path, "")).entries == ()


@pytest.mark.parametrize(
    ("snippet", "expected"),
    [
        ('[[entry]]\nname="A"\ntype="stock"\n', "entry #1: ticker: required text is missing"),
        ('[[entry]]\nticker="A"\ntype="stock"\n', 'entry "A": name: required text is missing'),
        ('[[entry]]\nticker="A"\nname="A"\ntype="fund"\n', 'entry "A": type: must be one of'),
        (
            '[[entry]]\nticker="A"\nname="A"\ntype="stock"\n[entry.bands.ev]\nwatch=1.0\n',
            'entry "A": bands.ev: unknown metric',
        ),
        (
            '[[entry]]\nticker="A"\nname="A"\ntype="stock"\n[entry.bands.pe]\nwatch="x"\n',
            'entry "A": bands.pe.watch: must be a number',
        ),
        (
            '[[entry]]\nticker="A"\nname="A"\ntype="stock"\n[entry.bands.pe]\nwatch_alt=1.0\n',
            'entry "A": bands.pe: needs at least one of',
        ),
        (
            '[[entry]]\nticker="A"\nname="A"\ntype="stock"\nceilings={pe="abc"}\n',
            'entry "A": ceilings.pe: must be a positive number',
        ),
        (
            '[[entry]]\nticker="A"\nname="A"\ntype="stock"\nceilings={pe=0}\n',
            'entry "A": ceilings.pe: must be a positive number',
        ),
        (
            '[[entry]]\nticker="A"\nname="A"\ntype="stock"\ntarget_multiples={pb=[3.0,-1]}\n',
            'entry "A": target_multiples.pb: must be positive numbers',
        ),
        (
            '[[entry]]\nticker="A"\nname="A"\ntype="stock"\nnot_meaningful=["xx"]\n',
            'entry "A": not_meaningful: unknown metric',
        ),
        (
            '[[entry]]\nticker="A"\nname="A"\ntype="stock"\nceiling={pe=1.0}\n',
            'entry "A": ceiling: unknown field',
        ),
        ('[settings]\nreview_level=-5\n', "settings.review_level: must be a positive number"),
        ("this is = not toml [", "not valid TOML"),
    ],
)
def test_single_problem(tmp_path, snippet, expected):
    problems = problems_for(tmp_path, snippet)
    assert any(expected in p for p in problems), problems


def test_duplicate_ticker_case_insensitive(tmp_path):
    text = '[[entry]]\nticker="AAA"\nname="A"\ntype="stock"\n[[entry]]\nticker="aaa"\nname="B"\ntype="stock"\n'
    assert problems_for(tmp_path, text) == ['entry "aaa": ticker: duplicate of entry #1']


def test_all_problems_reported_together(tmp_path):
    text = (
        '[[entry]]\nticker="A"\nname="A"\ntype="fund"\n'
        '[[entry]]\nticker="B"\nname="B"\ntype="stock"\nceilings={pe="x"}\n'
    )
    problems = problems_for(tmp_path, text)
    assert len(problems) == 2
    assert problems[0].startswith('entry "A": type')
    assert problems[1].startswith('entry "B": ceilings.pe')


def test_incomplete_and_out_of_order_bands_load(tmp_path):
    text = (
        '[[entry]]\nticker="A"\nname="A"\ntype="stock"\n'
        "[entry.bands.pe]\nwatch=20.0\ndanger=30.0\n"
        "[entry.bands.pb]\nopportunity=5.0\nwatch=3.0\ndanger=4.0\n"
    )
    wl = load_watchlist(write(tmp_path, text))
    assert wl.entries[0].bands["pe"].opportunity is None
    assert wl.entries[0].bands["pb"].opportunity == 5.0


def test_committed_example_loads():
    wl = load_watchlist(REPO_ROOT / "config" / "watchlist.example.toml")
    assert len(wl.entries) == 6
    assert wl.band_set_count == 5
    assert wl.get("BBBB").bands.keys() == {"pb", "ps"}
    assert wl.get("DDDD").bands["pe"].watch_alt == 55.0
    assert wl.get("CCCC").not_meaningful == ("pb",)
    assert wl.get("IDXA").type == "index"
