"""CSV import following Data Dictionary 5.1.2: each record is checked on its own.

Invalid records are rejected with their line number and reason; valid ones are saved.
"""
import csv
import io
import math
import re
from collections.abc import Callable
from enum import Enum

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.distribution import service
from app.distribution.rules import CODE_HINT, CODE_PATTERN, LATITUDE_RANGE, LONGITUDE_RANGE, Reason

MAX_FILE_BYTES = 1_000_000


class ImportKind(str, Enum):
    LOCATIONS = "kho-cua-hang"
    VEHICLES = "xe"
    DEMANDS = "nhu-cau"


COLUMNS = {
    ImportKind.LOCATIONS: ["loai", "ma", "vi_do", "kinh_do"],
    ImportKind.VEHICLES: ["ma_xe", "tai_trong_kg"],
    ImportKind.DEMANDS: ["ma_cua_hang", "nhu_cau_kg"],
}


class RowError(BaseModel):
    line: int
    reason: Reason
    detail: str


class ImportResult(BaseModel):
    kind: ImportKind
    saved: int
    rejected: list[RowError]


class ImportFileError(Exception):
    """The file as a whole cannot be read, so no record is processed."""


class _Rejected(Exception):
    def __init__(self, reason: Reason, detail: str):
        self.reason, self.detail = reason, detail


def _read_rows(raw: bytes, columns: list[str]) -> tuple[list[tuple[int, dict[str, str]]], bool]:
    if len(raw) > MAX_FILE_BYTES:
        raise ImportFileError("File vượt quá 1 MB.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportFileError("File phải là CSV mã hóa UTF-8.") from None
    first_line = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    header = [cell.strip().lower() for cell in next(reader, [])]
    if not header:
        raise ImportFileError("File trống.")
    missing = [column for column in columns if column not in header]
    if missing:
        raise ImportFileError(
            f"File thiếu cột: {', '.join(missing)}. Các cột cần có: {', '.join(columns)}."
        )
    positions = {column: header.index(column) for column in columns}
    rows = []
    for row in reader:
        if not any(cell.strip() for cell in row):
            continue
        values = {c: row[i].strip() if i < len(row) else "" for c, i in positions.items()}
        rows.append((reader.line_num, values))
    if not rows:
        raise ImportFileError("File không có dòng dữ liệu.")
    # Spreadsheets in Vietnamese locale export ";" as separator and "," as decimal mark.
    return rows, delimiter == ";"


def _require_all(values: dict[str, str]) -> None:
    for column, value in values.items():
        if not value:
            raise _Rejected(Reason.MISSING_FIELD, f"Thiếu giá trị cột {column}.")


def _code(values: dict[str, str], column: str) -> str:
    if not re.fullmatch(CODE_PATTERN, values[column]):
        raise _Rejected(Reason.BAD_FORMAT, f"Cột {column} {CODE_HINT}.")
    return values[column]


def _number(values: dict[str, str], column: str, decimal_comma: bool) -> float:
    text = values[column].replace(",", ".") if decimal_comma else values[column]
    try:
        number = float(text)
    except ValueError:
        number = math.nan
    if not math.isfinite(number):
        raise _Rejected(Reason.BAD_FORMAT, f"Cột {column} phải là số.")
    return number


def _within(value: float, bounds: tuple[float, float], column: str) -> float:
    if not bounds[0] <= value <= bounds[1]:
        raise _Rejected(Reason.BAD_FORMAT, f"Cột {column} phải nằm trong khoảng {bounds[0]:g} đến {bounds[1]:g}.")
    return value


def _location(db: Session, values: dict[str, str], decimal_comma: bool) -> str:
    kind = values["loai"].lower()
    if kind not in ("kho", "cua_hang"):
        raise _Rejected(Reason.BAD_FORMAT, "Cột loai phải là kho hoặc cua_hang.")
    code = _code(values, "ma")
    latitude = _within(_number(values, "vi_do", decimal_comma), LATITUDE_RANGE, "vi_do")
    longitude = _within(_number(values, "kinh_do", decimal_comma), LONGITUDE_RANGE, "kinh_do")
    if kind == "kho":
        service.save_warehouse(db, code, latitude, longitude)
    else:
        service.save_store(db, code, latitude, longitude)
    return code


def _vehicle(db: Session, values: dict[str, str], decimal_comma: bool) -> str:
    code = _code(values, "ma_xe")
    capacity = _number(values, "tai_trong_kg", decimal_comma)
    if capacity <= 0:
        raise _Rejected(Reason.BAD_FORMAT, "Cột tai_trong_kg phải lớn hơn 0.")
    service.save_vehicle(db, code, capacity)
    return code


def _demand(db: Session, values: dict[str, str], decimal_comma: bool) -> str:
    code = _code(values, "ma_cua_hang")
    demand = _number(values, "nhu_cau_kg", decimal_comma)
    if demand < 0:
        raise _Rejected(Reason.NEGATIVE_DEMAND, "Nhu cầu không được âm.")
    service.set_demand(db, code, demand)
    return code


_HANDLERS: dict[ImportKind, Callable[[Session, dict[str, str], bool], str]] = {
    ImportKind.LOCATIONS: _location,
    ImportKind.VEHICLES: _vehicle,
    ImportKind.DEMANDS: _demand,
}
_KEY_COLUMN = {ImportKind.LOCATIONS: "ma", ImportKind.VEHICLES: "ma_xe", ImportKind.DEMANDS: "ma_cua_hang"}


def import_csv(db: Session, kind: ImportKind, raw: bytes) -> ImportResult:
    rows, decimal_comma = _read_rows(raw, COLUMNS[kind])
    first_seen: dict[str, int] = {}
    rejected: list[RowError] = []
    saved = 0
    for line, values in rows:
        try:
            _require_all(values)
            key = values[_KEY_COLUMN[kind]]
            if key in first_seen:
                raise _Rejected(Reason.BAD_FORMAT, f"Mã {key} bị trùng với dòng {first_seen[key]}.")
            try:
                _HANDLERS[kind](db, values, decimal_comma)
            except service.DataConflict as conflict:
                raise _Rejected(Reason.BAD_FORMAT, str(conflict)) from None
            db.flush()
            first_seen[key] = line
            saved += 1
        except _Rejected as error:
            rejected.append(RowError(line=line, reason=error.reason, detail=error.detail))
    db.commit()
    return ImportResult(kind=kind, saved=saved, rejected=rejected)
