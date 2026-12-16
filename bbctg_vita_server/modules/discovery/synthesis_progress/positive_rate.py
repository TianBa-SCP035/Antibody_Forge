"""列表上的流式、亲和力阳性率。只读最新一份对应 Excel，不写回工单，也不新增列。"""

from __future__ import annotations

import logging
import struct
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import get_settings
from models.discovery import DiscoverySynthesisFile
from utils.uploads import contained_path

logger = logging.getLogger(__name__)

FLOW_KIND = "flow_excel"
AFFINITY_KIND = "affinity_excel"
FLOW_HEADER = "人"
FLOW_HEADER_FALLBACK = "人结合"
SAMPLE_ID_HEADER = "Sample ID"
ANALYTE_SET_NAME_HEADER = "Analyte Set Name"
_FLOW_TICK = "√"
_FLOW_CROSS = "×"
_HEADER_SCAN_ROWS = 30
_RATE_KINDS = (FLOW_KIND, AFFINITY_KIND)
_BLANK = {"flow_positive_rate": "", "affinity_positive_rate": ""}
_WS = " \t\r\n\u00a0\u3000\ufeff"
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ENDOFCHAIN = 0xFFFFFFFE
_FREESECT = 0xFFFFFFFF
_MAX_STREAM = 32 * 1024 * 1024


def for_order(db: Session, order_id: int) -> dict[str, str]:
    return rates_by_order(db, [order_id]).get(order_id, dict(_BLANK))


def attach(db: Session, items: list[dict[str, Any]]) -> None:
    """给列表行补上两个只读阳性率。没有文件、对不上表头或这一列没有字时留空。"""
    found = rates_by_order(db, [int(item["id"]) for item in items if item.get("id")])
    for item in items:
        item.update(found.get(int(item["id"]), _BLANK) if item.get("id") else _BLANK)


def rates_by_order(db: Session, order_ids: list[int]) -> dict[int, dict[str, str]]:
    ids = list(dict.fromkeys(int(item) for item in order_ids if item))
    out = {item: dict(_BLANK) for item in ids}
    if not ids:
        return out
    rows = db.scalars(
        select(DiscoverySynthesisFile)
        .where(
            DiscoverySynthesisFile.order_id.in_(ids),
            DiscoverySynthesisFile.file_kind.in_(_RATE_KINDS),
        )
        .order_by(DiscoverySynthesisFile.id.desc())
    ).all()
    latest: dict[tuple[int, str], DiscoverySynthesisFile] = {}
    for record in rows:
        latest.setdefault((record.order_id, record.file_kind), record)
    cache: dict[int, str] = {}
    for order_id in ids:
        out[order_id] = {
            "flow_positive_rate": _cached_rate(db, latest.get((order_id, FLOW_KIND)), cache),
            "affinity_positive_rate": _cached_rate(db, latest.get((order_id, AFFINITY_KIND)), cache),
        }
    return out


def rate_for_bytes(content: bytes, suffix: str, kind: str) -> str:
    """给测试和算率共用。kind 只认 flow_excel、affinity_excel。"""
    if kind not in {FLOW_KIND, AFFINITY_KIND}:
        return ""
    try:
        sheets = _sheets_from_bytes(content, suffix)
        if kind == FLOW_KIND:
            return _flow_rate(sheets)
        return _affinity_rate(sheets)
    except Exception as exc:
        logger.warning("合成结果阳性率没算出来：%s", exc)
        return ""


def _cached_rate(db: Any, record: DiscoverySynthesisFile | None, cache: dict[int, str]) -> str:
    if record is None:
        return ""
    if record.id in cache:
        return cache[record.id]
    try:
        path = _stored_path(record.storage_path)
        suffix = Path(record.original_name or path.name).suffix
        content = path.read_bytes()
        if record.file_kind in {FLOW_KIND, AFFINITY_KIND}:
            from modules.discovery.synthesis_progress.affinity_files import decrypt_office_bytes

            content = decrypt_office_bytes(db, content, suffix, must_unlock=False)
        text = rate_for_bytes(content, suffix, record.file_kind)
    except Exception as exc:
        logger.warning("合成结果阳性率没算出来 file_id=%s：%s", record.id, exc)
        text = ""
    cache[record.id] = text
    return text


def _find_header(cells: dict[tuple[int, int], str], header: str) -> tuple[int, int] | None:
    for row in range(_HEADER_SCAN_ROWS):
        for col in sorted(index for (at, index) in cells if at == row):
            if cells.get((row, col)) == header:
                return row, col
    return None


def _count_column(cells: dict[tuple[int, int], str], header_at: tuple[int, int], kind: str) -> tuple[int, int]:
    header_row, header_col = header_at
    positive = 0
    filled = 0
    if kind != FLOW_KIND:
        return positive, filled
    for (row, col), text in cells.items():
        if row <= header_row or col != header_col:
            continue
        if text == _FLOW_TICK:
            positive += 1
            filled += 1
        elif text == _FLOW_CROSS:
            filled += 1
    return positive, filled


def _first_countable(sheets: list[dict[tuple[int, int], str]], header: str, kind: str) -> str | None:
    """None 表示所有表都没有这列表头。有表头但 √ 和 × 都是 0 时继续看后面的表。"""
    saw = False
    for cells in sheets:
        found = _find_header(cells, header)
        if found is None:
            continue
        saw = True
        positive, filled = _count_column(cells, found, kind)
        if filled:
            return _format_rate(positive, filled)
    if saw:
        return ""
    return None


def _flow_rate(sheets: list[dict[tuple[int, int], str]]) -> str:
    person = _first_countable(sheets, FLOW_HEADER, FLOW_KIND)
    if person:
        return person
    combined = _first_countable(sheets, FLOW_HEADER_FALLBACK, FLOW_KIND)
    return combined if combined is not None else ""


def _affinity_rate(sheets: list[dict[tuple[int, int], str]]) -> str:
    """每张表先找 Sample ID，没有再找 Analyte Set Name。同一张两列都有时只计 Sample ID。各表相加，分母是 0 就留空。"""
    positive = 0
    total = 0
    for cells in sheets:
        found = _affinity_header(cells)
        if found is None:
            continue
        sheet_positive, sheet_total = _count_sample_id(cells, found)
        positive += sheet_positive
        total += sheet_total
    if not total:
        return ""
    return _format_rate(positive, total)


def _affinity_header(cells: dict[tuple[int, int], str]) -> tuple[int, int] | None:
    """前 30 行里完全相等的 Sample ID 优先。这张表没有，才用完全相等的 Analyte Set Name。"""
    found = _find_header(cells, SAMPLE_ID_HEADER)
    if found is not None:
        return found
    return _find_header(cells, ANALYTE_SET_NAME_HEADER)


def _count_sample_id(cells: dict[tuple[int, int], str], header_at: tuple[int, int]) -> tuple[int, int]:
    """分母是所选列去掉空白后以 h/H 开头的数据行，cyno 不算。同一行另有 positive 或 weak 算一行，表头和这一列自己不算。"""
    header_row, header_col = header_at
    by_row: dict[int, dict[int, str]] = {}
    for (row, col), text in cells.items():
        if row <= header_row or not text:
            continue
        by_row.setdefault(row, {})[col] = text
    positive = 0
    total = 0
    for cols in by_row.values():
        sample = cols.get(header_col, "")
        if sample[:1] not in {"h", "H"}:
            continue
        total += 1
        for col, text in cols.items():
            if col == header_col:
                continue
            if text.casefold() in {"positive", "weak"}:
                positive += 1
                break
    return positive, total


def _stored_path(storage_path: str) -> Path:
    return contained_path(Path(get_settings().repository_root) / "uploads", storage_path)


def _cell_text(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, float):
        if value != value:
            return ""
        if value.is_integer():
            value = int(value)
    text = str(value).replace("\ufe0f", "").replace("\ufe0e", "")
    return text.strip(_WS)


def _format_rate(positive: int, filled: int) -> str:
    tenths = (positive * 1000 + filled // 2) // filled
    return f"{positive}/{filled}（{tenths / 10:.1f}%）"


def _sheets_from_bytes(content: bytes, suffix: str) -> list[dict[tuple[int, int], str]]:
    if len(content) > _MAX_STREAM:
        raise ValueError("结果文件过大")
    suffix = suffix.lower()
    if content.startswith(b"PK") or suffix in {".xlsx", ".xlsm"}:
        return list(_xlsx_sheets(content))
    if content.startswith(_OLE_MAGIC):
        return _xls_sheets(content)
    if content.lstrip().startswith(b"<"):
        return [_xml_sheet(content)]
    return list(_xlsx_sheets(content))


def _xlsx_sheets(content: bytes) -> Iterator[dict[tuple[int, int], str]]:
    from io import BytesIO

    from openpyxl import load_workbook

    workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    try:
        for sheet in workbook.worksheets:
            cells: dict[tuple[int, int], str] = {}
            for row_index, row in enumerate(sheet.iter_rows(values_only=True)):
                if row_index >= _HEADER_SCAN_ROWS and not cells:
                    break
                for col_index, value in enumerate(row):
                    text = _cell_text(value)
                    if text:
                        cells[(row_index, col_index)] = text
                if row_index > 200_000:
                    break
            yield cells
    finally:
        workbook.close()


def _xml_sheet(content: bytes) -> dict[tuple[int, int], str]:
    import xml.etree.ElementTree as ET

    root = ET.fromstring(content)
    cells: dict[tuple[int, int], str] = {}
    for row_index, row in enumerate(node for node in root.iter() if node.tag.endswith("Row")):
        col_index = 0
        for cell in row:
            if not cell.tag.endswith("Cell"):
                continue
            index = ""
            for key, value in cell.attrib.items():
                if key.endswith("Index"):
                    index = value
                    break
            if index.isdigit():
                col_index = int(index) - 1
            texts = [node.text or "" for node in cell.iter() if node.tag.endswith("Data")]
            text = _cell_text("".join(texts))
            if text:
                cells[(row_index, col_index)] = text
            col_index += 1
    return cells


def _xls_sheets(content: bytes) -> list[dict[tuple[int, int], str]]:
    blob = _ole_stream(content, "Workbook") or _ole_stream(content, "Book")
    if blob is None:
        raise ValueError("xls 里没有工作簿")
    records = _biff_records(blob)
    strings = _shared_strings(records)
    sheets: list[dict[tuple[int, int], str]] = []
    cells: dict[tuple[int, int], str] | None = None
    index = 0
    while index < len(records):
        kind, data = records[index]
        index += 1
        if kind == 0x0809 and len(data) >= 4 and struct.unpack_from("<H", data, 2)[0] == 0x0010:
            cells = {}
            sheets.append(cells)
            continue
        if kind == 0x000A:
            cells = None
            continue
        if cells is None:
            continue
        if kind == 0x0204:
            _put_label(cells, data)
        elif kind == 0x00FD and len(data) >= 10:
            row, col, _xf, string_index = struct.unpack_from("<HHHI", data)
            _put(cells, row, col, strings[string_index] if 0 <= string_index < len(strings) else "")
        elif kind == 0x0203 and len(data) >= 14:
            row, col = struct.unpack_from("<HH", data)
            _put(cells, row, col, struct.unpack_from("<d", data, 6)[0])
        elif kind == 0x027E and len(data) >= 10:
            row, col = struct.unpack_from("<HH", data)
            _put(cells, row, col, _decode_rk(struct.unpack_from("<I", data, 6)[0]))
        elif kind == 0x00BD and len(data) >= 6:
            row, first = struct.unpack_from("<HH", data)
            cursor = 4
            col = first
            while cursor + 6 <= len(data) - 2:
                _put(cells, row, col, _decode_rk(struct.unpack_from("<I", data, cursor + 2)[0]))
                cursor += 6
                col += 1
        elif kind == 0x0006 and len(data) >= 14:
            row, col = struct.unpack_from("<HH", data)
            if data[12:14] == b"\xff\xff" and data[6] == 0 and index < len(records) and records[index][0] == 0x0207:
                _put_label(cells, records[index][1], row=row, col=col)
                index += 1
            elif data[12:14] != b"\xff\xff":
                _put(cells, row, col, struct.unpack_from("<d", data, 6)[0])
    return sheets


def _put_label(cells: dict[tuple[int, int], str], data: bytes, row: int | None = None, col: int | None = None) -> None:
    if row is None:
        if len(data) < 8:
            return
        row, col = struct.unpack_from("<HH", data)
        text = _decode_biff_string(data[6:])
    else:
        text = _decode_biff_string(data)
    _put(cells, row, col or 0, text)


def _put(cells: dict[tuple[int, int], str], row: int, col: int, value: Any) -> None:
    text = _cell_text(value)
    if text:
        cells[(row, col)] = text


def _decode_biff_string(data: bytes) -> str:
    if len(data) < 3:
        return ""
    count = struct.unpack_from("<H", data)[0]
    flags = data[2]
    pos = 3
    if flags & 0x8:
        pos += 2
    if flags & 0x4:
        pos += 4
    width = 2 if flags & 0x1 else 1
    raw = data[pos: pos + count * width]
    try:
        return raw.decode("utf-16le" if width == 2 else "latin1")
    except UnicodeDecodeError:
        return ""


def _decode_rk(value: int) -> float:
    if value & 0x2:
        number = float(value >> 2)
        if value & 0x80000000:
            number = float((value >> 2) - 0x40000000)
    else:
        number = struct.unpack("<d", struct.pack("<Q", (value & 0xFFFFFFFC) << 32))[0]
    if value & 0x1:
        number /= 100
    return number


def _biff_records(blob: bytes) -> list[tuple[int, bytes]]:
    records: list[tuple[int, bytes]] = []
    pos = 0
    while pos + 4 <= len(blob):
        kind, size = struct.unpack_from("<HH", blob, pos)
        pos += 4
        records.append((kind, blob[pos: pos + size]))
        pos += size
    return records


def _shared_strings(records: list[tuple[int, bytes]]) -> list[str]:
    for index, (kind, data) in enumerate(records):
        if kind != 0x00FC:
            continue
        pieces = [data]
        cursor = index + 1
        while cursor < len(records) and records[cursor][0] == 0x003C:
            pieces.append(records[cursor][1])
            cursor += 1
        return _parse_sst(pieces)
    return []


def _parse_sst(pieces: list[bytes]) -> list[str]:
    if len(pieces[0]) < 8:
        return []
    unique = struct.unpack_from("<I", pieces[0], 4)[0]
    reader = _SstReader(pieces)
    reader.read(8)
    strings: list[str] = []
    for _ in range(unique):
        strings.append(reader.read_string())
    return strings


class _SstReader:
    """SST 被 CONTINUE 截断时，字符数据的下一截开头是新的压缩标志。"""

    def __init__(self, pieces: list[bytes]) -> None:
        self.pieces = pieces
        self.piece = 0
        self.pos = 0

    def _advance(self) -> None:
        self.piece += 1
        self.pos = 0
        if self.piece >= len(self.pieces):
            raise ValueError("共享字符串被截断")

    def read(self, count: int) -> bytes:
        chunks: list[bytes] = []
        left = count
        while left:
            if self.piece >= len(self.pieces):
                raise ValueError("共享字符串被截断")
            available = len(self.pieces[self.piece]) - self.pos
            if available <= 0:
                self._advance()
                continue
            take = min(left, available)
            chunks.append(self.pieces[self.piece][self.pos: self.pos + take])
            self.pos += take
            left -= take
        return b"".join(chunks)

    def u8(self) -> int:
        return self.read(1)[0]

    def u16(self) -> int:
        return struct.unpack("<H", self.read(2))[0]

    def u32(self) -> int:
        return struct.unpack("<I", self.read(4))[0]

    def read_string(self) -> str:
        count = self.u16()
        flags = self.u8()
        rich = self.u16() if flags & 0x8 else 0
        ext = self.u32() if flags & 0x4 else 0
        wide = bool(flags & 0x1)
        chars: list[str] = []
        left = count
        while left:
            if self.piece >= len(self.pieces):
                raise ValueError("共享字符串被截断")
            available = len(self.pieces[self.piece]) - self.pos
            if available <= 0:
                self._advance()
                wide = bool(self.u8() & 0x1)
                continue
            width = 2 if wide else 1
            take = min(left, available // width)
            if take <= 0:
                self.pos = len(self.pieces[self.piece])
                continue
            raw = self.read(take * width)
            chars.append(raw.decode("utf-16le" if width == 2 else "latin1"))
            left -= take
        if rich or ext:
            self.read(rich * 4 + ext)
        return "".join(chars)


def _ole_stream(content: bytes, name: str) -> bytes | None:
    if len(content) < 512 or content[:8] != _OLE_MAGIC:
        return None
    sector_size = 1 << struct.unpack_from("<H", content, 0x1E)[0]
    mini_size = 1 << struct.unpack_from("<H", content, 0x20)[0]
    dir_start = struct.unpack_from("<I", content, 0x30)[0]
    cutoff = struct.unpack_from("<I", content, 0x38)[0]
    mini_fat_start = struct.unpack_from("<I", content, 0x3C)[0]
    difat_start = struct.unpack_from("<I", content, 0x44)[0]
    difat_count = struct.unpack_from("<I", content, 0x48)[0]
    fat_ids: list[int] = []
    for index in range(109):
        sector = struct.unpack_from("<I", content, 0x4C + index * 4)[0]
        if sector >= 0xFFFFFFFA:
            break
        fat_ids.append(sector)
    seen = set(fat_ids)
    sector = difat_start
    for _ in range(difat_count):
        if sector >= 0xFFFFFFFA or sector in seen:
            break
        seen.add(sector)
        block = _sector(content, sector_size, sector)
        for index in range(0, sector_size - 4, 4):
            item = struct.unpack_from("<I", block, index)[0]
            if item >= 0xFFFFFFFA:
                break
            fat_ids.append(item)
        sector = struct.unpack_from("<I", block, sector_size - 4)[0]
    fat: list[int] = []
    for sector in fat_ids:
        block = _sector(content, sector_size, sector)
        fat.extend(struct.unpack_from("<" + "I" * (sector_size // 4), block))
    directory = _read_chain(content, fat, dir_start, sector_size, 0)
    entries = [directory[offset: offset + 128] for offset in range(0, len(directory) - 127, 128)]
    if not entries:
        return None
    root = entries[0]
    mini_stream = _read_chain(
        content,
        fat,
        struct.unpack_from("<I", root, 0x74)[0],
        sector_size,
        struct.unpack_from("<I", root, 0x78)[0],
    )
    mini_fat = _read_chain(content, fat, mini_fat_start, sector_size, 0) if mini_fat_start < 0xFFFFFFFA else b""
    mini_table = [struct.unpack_from("<I", mini_fat, offset)[0] for offset in range(0, len(mini_fat) - 3, 4)]
    for entry in entries:
        length = struct.unpack_from("<H", entry, 0x40)[0]
        if length < 2 or entry[0x42] != 2:
            continue
        entry_name = entry[: length - 2].decode("utf-16le", errors="ignore")
        if entry_name != name:
            continue
        start = struct.unpack_from("<I", entry, 0x74)[0]
        size = struct.unpack_from("<I", entry, 0x78)[0]
        if size < cutoff and mini_table:
            return _read_mini(mini_stream, mini_table, start, mini_size, size)
        return _read_chain(content, fat, start, sector_size, size)
    return None


def _sector(content: bytes, sector_size: int, sector: int) -> bytes:
    offset = (sector + 1) * sector_size
    return content[offset: offset + sector_size]


def _read_chain(content: bytes, fat: list[int], start: int, sector_size: int, size: int) -> bytes:
    if start >= 0xFFFFFFFA:
        return b""
    chunks: list[bytes] = []
    sector = start
    seen: set[int] = set()
    while sector < 0xFFFFFFFA and sector not in seen and (not size or sum(len(item) for item in chunks) < size):
        if sector < 0 or sector >= len(fat):
            break
        seen.add(sector)
        chunks.append(_sector(content, sector_size, sector))
        sector = fat[sector]
        if len(seen) > 100_000:
            break
    blob = b"".join(chunks)
    return blob[:size] if size else blob


def _read_mini(stream: bytes, table: list[int], start: int, mini_size: int, size: int) -> bytes:
    chunks: list[bytes] = []
    sector = start
    seen: set[int] = set()
    while sector < 0xFFFFFFFA and sector not in seen and sum(len(item) for item in chunks) < size:
        if sector < 0 or sector >= len(table):
            break
        seen.add(sector)
        offset = sector * mini_size
        chunks.append(stream[offset: offset + mini_size])
        sector = table[sector]
    return b"".join(chunks)[:size]
