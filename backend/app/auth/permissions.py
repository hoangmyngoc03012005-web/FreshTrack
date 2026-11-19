"""Roles and permission matrix, transcribed from BRULE07 (BRD Table 18, Data Dictionary 5.3.4)."""
from enum import Enum


class Role(str, Enum):
    COORDINATOR = "Điều phối viên"
    COLD_CHAIN_MONITOR = "Giám sát chuỗi lạnh"
    DRIVER = "Tài xế"
    OPERATIONS_MANAGER = "Quản lý vận hành"
    SYSTEM_ADMIN = "Quản trị hệ thống"


class Function(str, Enum):
    F1 = "Quản lý dữ liệu phân phối"
    F2 = "Lập kế hoạch tuyến vận chuyển"
    F3 = "Đánh giá hiệu quả tuyến"
    F4 = "Giám sát chuỗi lạnh"
    F5 = "Quản lý cảnh báo nhiệt độ"
    F6 = "Giám sát hoạt động vận chuyển"
    F7 = "Quản lý truy cập hệ thống"


class Level(str, Enum):
    NONE = "–"
    VIEW = "Xem"
    VIEW_OWN_TRIP = "Xem chuyến của mình"
    VIEW_OWN_VEHICLE = "Xem xe của mình"
    EDIT = "Sửa"
    PROCESS = "Xử lý"
    NOTIFIED = "Nhận thông báo & Xác nhận đã nhận"
    VIEW_AND_ESCALATION = "Xem, nhận báo cáo quá hạn"
    CONFIGURE_THRESHOLD = "Cấu hình ngưỡng (F5.4)"


_R = Role
_L = Level

MATRIX: dict[Function, dict[Role, Level]] = {
    Function.F1: {
        _R.COORDINATOR: _L.EDIT,
        _R.COLD_CHAIN_MONITOR: _L.VIEW,
        _R.DRIVER: _L.NONE,
        _R.OPERATIONS_MANAGER: _L.VIEW,
        _R.SYSTEM_ADMIN: _L.EDIT,
    },
    Function.F2: {
        _R.COORDINATOR: _L.EDIT,
        _R.COLD_CHAIN_MONITOR: _L.VIEW,
        _R.DRIVER: _L.VIEW_OWN_TRIP,
        _R.OPERATIONS_MANAGER: _L.VIEW,
        _R.SYSTEM_ADMIN: _L.NONE,
    },
    Function.F3: {
        _R.COORDINATOR: _L.PROCESS,
        _R.COLD_CHAIN_MONITOR: _L.NONE,
        _R.DRIVER: _L.NONE,
        _R.OPERATIONS_MANAGER: _L.VIEW,
        _R.SYSTEM_ADMIN: _L.NONE,
    },
    Function.F4: {
        _R.COORDINATOR: _L.VIEW,
        _R.COLD_CHAIN_MONITOR: _L.VIEW,
        _R.DRIVER: _L.VIEW_OWN_VEHICLE,
        _R.OPERATIONS_MANAGER: _L.VIEW,
        _R.SYSTEM_ADMIN: _L.NONE,
    },
    Function.F5: {
        _R.COORDINATOR: _L.VIEW,
        _R.COLD_CHAIN_MONITOR: _L.PROCESS,
        _R.DRIVER: _L.NOTIFIED,
        _R.OPERATIONS_MANAGER: _L.VIEW_AND_ESCALATION,
        _R.SYSTEM_ADMIN: _L.CONFIGURE_THRESHOLD,
    },
    Function.F6: {
        _R.COORDINATOR: _L.VIEW,
        _R.COLD_CHAIN_MONITOR: _L.VIEW,
        _R.DRIVER: _L.NONE,
        _R.OPERATIONS_MANAGER: _L.VIEW,
        _R.SYSTEM_ADMIN: _L.NONE,
    },
    Function.F7: {
        _R.COORDINATOR: _L.NONE,
        _R.COLD_CHAIN_MONITOR: _L.NONE,
        _R.DRIVER: _L.NONE,
        _R.OPERATIONS_MANAGER: _L.NONE,
        _R.SYSTEM_ADMIN: _L.EDIT,
    },
}


# CB1 (Data Dictionary 5.3.4): store demand (F1.3) is entered only by the Coordinator.
# The System Administrator's "Sửa" on F1 covers warehouse, stores and vehicles (F1.1, F1.2).
DEMAND_EDITORS = frozenset({Role.COORDINATOR})


def level_of(role: Role, function: Function) -> Level:
    return MATRIX[function][role]
