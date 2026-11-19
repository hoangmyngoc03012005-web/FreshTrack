"""Value rules shared by the forms and the CSV import (Data Dictionary 2.1, 5.1.2)."""
from enum import Enum

CODE_PATTERN = r"^[A-Za-z0-9_-]{1,20}$"
CODE_HINT = "chỉ gồm chữ không dấu, số, gạch ngang hoặc gạch dưới, tối đa 20 ký tự"
LATITUDE_RANGE = (-90.0, 90.0)
LONGITUDE_RANGE = (-180.0, 180.0)


class Reason(str, Enum):
    """Lý do lỗi: the closed list from Data Dictionary 2.1."""

    MISSING_FIELD = "Thiếu trường"
    BAD_FORMAT = "Sai định dạng"
    NEGATIVE_DEMAND = "Nhu cầu âm"
