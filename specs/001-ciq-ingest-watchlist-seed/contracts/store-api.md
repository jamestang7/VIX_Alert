# Contract: Python API for later features

Features 002–005 use these functions instead of reading SQLite or TOML directly. All live in the
`market_dash` package. Signatures are the contract; internals may change.

## `market_dash.config`

```python
@dataclass(frozen=True)
class Settings:
    home: Path
    inbox: Path
    processed: Path
    rejected: Path
    store: Path
    watchlist: Path
    sample_data: Path

def load_settings(overrides: Mapping[str, str | Path] | None = None) -> Settings
```

`load_settings` reads environment variables, then applies the overrides, then resolves relative
paths against `home` (research R11). It never touches the disk.

## `market_dash.store`

```python
def open_store(path: Path) -> Store          # creates the schema if missing; checks schema_version

class Store:
    def series(self) -> list[SeriesInfo]
    def series_info(self, ticker: str, frequency: str) -> SeriesInfo | None
    def load_series(self, ticker: str, frequency: str,
                    start: date | None = None, end: date | None = None) -> pandas.DataFrame
    def ingest_log(self, last: int = 20, *, rejected_only: bool = False,
                   ticker: str | None = None, run_id: str | None = None) -> list[IngestRecord]
    def close(self) -> None
```

`load_series` returns one row per stored observation, sorted ascending by `obs_date`:

| Column | Type |
|---|---|
| `obs_date` (index) | `datetime64[ns]` |
| `close`, `open`, `high`, `low`, `pe`, `pb`, `ps` | `float64`, NaN when missing |
| `volume` | `Int64` (nullable) |

The columns are the same for every series. Metrics a series never had are all NaN; use
`SeriesInfo.metrics_seen` to tell "never provided" from "missing".

## `market_dash.watchlist`

```python
def load_watchlist(path: Path) -> Watchlist          # raises WatchlistError listing every problem
class WatchlistError(Exception):
    problems: list[str]                              # "entry \"INTC\": ceilings.pe: ..."
```

`Watchlist`, `WatchlistEntry` and `BandSet` are frozen dataclasses with the fields in
[../data-model.md](../data-model.md).

## `market_dash.valuation.quality`

```python
class Quality(Enum):
    OK = "ok"
    MISSING = "missing"
    NOT_MEANINGFUL = "not_meaningful"

def classify(value: float | None, metric: str, entry: WatchlistEntry | None) -> Quality
def above_review_level(value: float | None, review_level: float) -> bool
```

`classify` is the single rule from FR-012 and research R8:

1. `None`/NaN → `MISSING`.
2. Zero or negative → `NOT_MEANINGFUL`.
3. `metric` is in `entry.not_meaningful` → `NOT_MEANINGFUL`.
4. The value is above `entry.ceilings[metric]` → `NOT_MEANINGFUL`.
5. Otherwise → `OK`.

With `entry=None` (ticker not on the watchlist), only rules 1–2 apply. Feature 002 must filter
history with this function and nothing else.
