"""Read the owner's Wind ``.xlsx`` sheets (FR-023, FR-024, FR-026; research.md R3).

Columns are found by header text, not position. Wind appends parameter lines to some headers
("市盈率PE(TTM)\\n[交易日期] 最新收盘日\\n[单位] 倍"), so only the first line is compared, after
normalising full-width brackets.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from market_dash.watchlist.model import METRICS

CODE = "证券代码"
NAME = "证券简称"
CURRENT_HEADERS = {"pe": "市盈率PE(TTM)", "pb": "市净率PB(MRQ)", "ps": "市销率PS(TTM)"}
BAND_KINDS = {"watch": "关注值", "opportunity": "机会值", "danger": "危险值"}
METRIC_LABEL = {"pe": "PE", "pb": "PB", "ps": "PS"}

STOCK_REQUIRED = (
    [CODE, NAME]
    + list(CURRENT_HEADERS.values())
    + [f"{BAND_KINDS[k]}({METRIC_LABEL[m]})" for m in METRICS for k in ("watch", "opportunity", "danger")]
)
INDEX_REQUIRED = [CODE, NAME, CURRENT_HEADERS["pe"]]

_DUAL = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*\(\s*(-?\d+(?:\.\d+)?)\s*\)\s*$")


class SheetFormatError(Exception):
    """The sheet is missing required headers; nothing should be written."""

    def __init__(self, path: Path, missing: list[str]):
        self.path = path
        self.missing = missing
        super().__init__(f"{Path(path).name}: missing column(s): {', '.join(missing)}")


@dataclass(frozen=True)
class SheetRow:
    line: int
    wind_code: str
    name: str
    current: dict[str, float | None]
    bands: dict[tuple[str, str], Any] = field(default_factory=dict)  # (metric, kind) -> raw cell


def normalise_header(value: Any) -> str:
    if value is None:
        return ""
    first = str(value).replace("\r", "\n").split("\n", 1)[0]
    first = first.replace("（", "(").replace("）", ")")
    return re.sub(r"\s+", "", first)


def wind_to_ticker(code: str) -> tuple[str, str, str | None]:
    """Wind code -> (ticker, type, review note or None). data-model.md "Wind code conversion"."""
    code = code.strip()
    if "." not in code:
        return code, "stock", f"unknown Wind suffix in {code}"
    base, suffix = code.rsplit(".", 1)
    suffix = suffix.upper()
    if suffix in ("O", "N"):
        return base.replace("_", "."), "stock", None
    if suffix == "GI":
        return base.replace("_", "."), "index", None
    return code, "stock", f"unknown Wind suffix in {code}"


def parse_band_cell(value: Any) -> tuple[float | None, float | None, str | None]:
    """Band cell -> (value, alternate, review note). data-model.md "Band cell parsing"."""
    if value is None:
        return None, None, None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        if math.isfinite(number):
            return number, None, None
        return None, None, f'unreadable band cell "{value}"'
    text = str(value).strip()
    if not text:
        return None, None, None
    try:
        number = float(text)
        if math.isfinite(number):
            return number, None, None
    except ValueError:
        pass
    match = _DUAL.match(text.replace("（", "(").replace("）", ")"))
    if match:
        return float(match[1]), float(match[2]), None  # caller adds the "dual values" note
    return None, None, f'unreadable band cell "{text}"'


def _number(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, str):
        try:
            number = float(value.strip().replace(",", ""))
        except ValueError:
            return None
        return number if math.isfinite(number) else None
    return None


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def read_sheet(path: Path, kind: str) -> list[SheetRow]:
    """Read the first worksheet of a Wind export. ``kind`` is "stocks" or "indices"."""
    from openpyxl import load_workbook  # imported here so ingest never pays for it

    required = STOCK_REQUIRED if kind == "stocks" else INDEX_REQUIRED
    workbook = load_workbook(Path(path), read_only=True, data_only=True)
    try:
        sheet = workbook.worksheets[0]
        rows = sheet.iter_rows(values_only=True)
        header = next(rows, None) or ()
        positions: dict[str, int] = {}
        for index, cell in enumerate(header):
            key = normalise_header(cell)
            if key and key not in positions:
                positions[key] = index
        missing = [h for h in required if h not in positions]
        if missing:
            raise SheetFormatError(Path(path), missing)

        def cell(row: tuple, key: str) -> Any:
            i = positions.get(key)
            return row[i] if i is not None and i < len(row) else None

        result: list[SheetRow] = []
        for line, row in enumerate(rows, start=2):
            code = cell(row, CODE)
            name = cell(row, NAME)
            others = [v for i, v in enumerate(row) if i not in (positions[CODE], positions[NAME])]
            if _blank(code):
                continue
            if _blank(name) and all(_blank(v) for v in others):
                continue  # footer such as "数据来源：Wind"
            current = {m: _number(cell(row, h)) for m, h in CURRENT_HEADERS.items() if h in positions}
            bands: dict[tuple[str, str], Any] = {}
            if kind == "stocks":
                for metric in METRICS:
                    for band_kind, label in BAND_KINDS.items():
                        bands[(metric, band_kind)] = cell(row, f"{label}({METRIC_LABEL[metric]})")
            result.append(
                SheetRow(
                    line=line,
                    wind_code=str(code).strip(),
                    name=str(name).strip() if not _blank(name) else str(code).strip(),
                    current=current,
                    bands=bands,
                )
            )
        return result
    finally:
        workbook.close()
