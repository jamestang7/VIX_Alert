"""Build small made-up Wind sheets in tmp with openpyxl (research.md R15).

Never commit binaries or real values: every ticker, name and number here is made up, but the
header text and cell shapes copy the owner's real Wind exports.
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook

STOCK_HEADERS = [
    "证券代码",
    "证券简称",
    "涨跌幅\n[交易日期] 最新收盘日\n[单位] %",
    "区间涨跌幅\n[起始交易日期] 截止日1周前\n[截止交易日期] 最新收盘日\n[单位] %",
    "市盈率PE(TTM)\n[交易日期] 最新收盘日\n[单位] 倍",
    "市净率PB(MRQ)\n[交易日期] 最新收盘日\n[单位] 倍",
    "市销率PS(TTM)\n[交易日期] 最新收盘日",
    "关注值（PE）", "机会值（PE）", "危险值（PE）",
    "关注值（PB）", "机会值（PB）", "危险值（PB）",
    "关注值（PS）", "机会值（PS）", "危险值（PS）",
    "低于机会值(%)", "高于危险值(%)",
]

# code, name, pe, pb, ps, (pe watch, opp, danger), (pb ...), (ps ...)
DEFAULT_STOCK_ROWS = [
    ("AAAA.N", "示例甲(EXAMPLE A)", 30.1, 3.3, 4.4, (None,) * 3, (3.0, 2.0, 4.0), (None,) * 3),
    ("BBBB.O", "示例乙(EXAMPLE B)", 512.0, 1.4, 2.6, (None,) * 3, (1.5, 1.0, 2.0), (3.0, 2.0, 4.0)),
    ("CCCC.N", "示例丙(EXAMPLE C)", 18.0, -50.0, 5.0, (20.0, 15.0, 25.0), (None,) * 3, (None,) * 3),
    ("DDDD.N", "示例丁", 42.0, None, 9.9, ("40（55）", "30(45)", "50（65）"), (None,) * 3, (None,) * 3),
    ("EEEE.O", "EXAMPLE E", 12.0, 2.0, 1.0, (None,) * 3, (None,) * 3, (None,) * 3),
    ("BRK_B.N", "示例伯克(EXAMPLE B-B)", 15.0, 1.3, 2.0, (None,) * 3, (1.4, 1.2, 1.6), (None,) * 3),
    ("IDXA.GI", "示例指数", 28.0, None, None, (25.0, 21.0, 33.0), (None,) * 3, (None,) * 3),
]

INDEX_HEADERS = [
    "证券代码",
    "证券简称",
    "涨跌幅\n[交易日期] 最新收盘日\n[单位] %",
    "市盈率PE(TTM)\n[交易日期] 最新收盘日\n[单位] 倍",
    "市盈率分位数\n[交易日期] 最新收盘日\n[单位] %",
    "市盈率分位数\n[交易日期] 最新收盘日\n[单位] %",
]

DEFAULT_INDEX_ROWS = [
    ("IDXA.GI", "其他名称", 0.5, 28.0, 80.0, 60.0),  # also in the stock sheet: stock sheet wins
    ("IDXB.GI", "示例指数乙", 1.0, 30.0, 70.0, 50.0),
    ("IDXC.GI", "示例指数丙", -0.2, 45.0, 75.0, 65.0),
]


def make_stock_sheet(path: Path, rows=None, drop_headers: list[str] | None = None) -> Path:
    headers = [h for h in STOCK_HEADERS if h not in (drop_headers or [])]
    wb = Workbook()
    ws = wb.active
    ws.title = "万得"
    ws.append(headers)
    for code, name, pe, pb, ps, pe_bands, pb_bands, ps_bands in rows or DEFAULT_STOCK_ROWS:
        full = [code, name, 1.23, -0.45, pe, pb, ps, *pe_bands, *pb_bands, *ps_bands, 8.5, None]
        by_header = dict(zip(STOCK_HEADERS, full))
        ws.append([by_header[h] for h in headers])
    wb.save(path)
    return path


def make_index_sheet(path: Path, rows=None) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.append(INDEX_HEADERS)
    for row in rows or DEFAULT_INDEX_ROWS:
        ws.append(list(row))
    ws.append([])
    ws.append(["数据来源：Wind"])  # footer, as in the real index sheet
    wb.save(path)
    return path
