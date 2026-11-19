"""In-place upgrades for databases created by earlier steps. Each change runs only if needed.

`create_all` adds missing tables but never adds columns to existing ones, so columns introduced
later are added here. Rows that existed before a column was added are filled from the current
D1-D3 data, which is the best information available for them.
"""
from sqlalchemy import Engine, inspect

from app.alerts.models import AlertType
from app.telemetry.models import STATUS_CHECK

_PLAN_SNAPSHOT = {
    "route_plans": {
        "warehouse_latitude": "(SELECT latitude FROM warehouses w WHERE w.warehouse_code = route_plans.warehouse_code)",
        "warehouse_longitude": "(SELECT longitude FROM warehouses w WHERE w.warehouse_code = route_plans.warehouse_code)",
    },
    "route_stops": {
        "latitude": "(SELECT latitude FROM stores s WHERE s.store_code = route_stops.store_code)",
        "longitude": "(SELECT longitude FROM stores s WHERE s.store_code = route_stops.store_code)",
        "demand_kg": "(SELECT demand_kg FROM store_demands d WHERE d.store_code = route_stops.store_code)",
    },
}


_LOCKED = "Phương án đã chốt, không thể sửa (FR05)."
_ROUTE_HAS_TRIP = "EXISTS (SELECT 1 FROM trips t WHERE t.route_id = {row}.route_id)"
_PLAN_CONFIRMED = "EXISTS (SELECT 1 FROM plan_confirmations c WHERE c.plan_id = {row}.plan_id)"

# AC 05-2 / TC12: a confirmed plan and its trips cannot be changed. Enforced by the database
# itself, so no code path (or manual SQL) can alter them without first reopening the plan.
_LOCK_TRIGGERS = {
    "trg_route_stops_locked_insert": ("BEFORE INSERT ON route_stops", _ROUTE_HAS_TRIP.format(row="NEW")),
    "trg_route_stops_locked_update": ("BEFORE UPDATE ON route_stops", _ROUTE_HAS_TRIP.format(row="OLD")),
    "trg_route_stops_locked_delete": ("BEFORE DELETE ON route_stops", _ROUTE_HAS_TRIP.format(row="OLD")),
    "trg_routes_locked_insert": ("BEFORE INSERT ON routes", _PLAN_CONFIRMED.format(row="NEW")),
    "trg_routes_locked_update": ("BEFORE UPDATE ON routes", _PLAN_CONFIRMED.format(row="OLD")),
    "trg_routes_locked_delete": ("BEFORE DELETE ON routes", _PLAN_CONFIRMED.format(row="OLD")),
    "trg_plan_vehicles_locked_update": ("BEFORE UPDATE ON plan_vehicles", _PLAN_CONFIRMED.format(row="OLD")),
    "trg_plan_vehicles_locked_delete": ("BEFORE DELETE ON plan_vehicles", _PLAN_CONFIRMED.format(row="OLD")),
    "trg_route_plans_locked_update": ("BEFORE UPDATE ON route_plans", _PLAN_CONFIRMED.format(row="OLD")),
    "trg_route_plans_locked_delete": ("BEFORE DELETE ON route_plans", _PLAN_CONFIRMED.format(row="OLD")),
    "trg_trips_identity_locked": (
        "BEFORE UPDATE OF trip_code, plan_id, route_id, vehicle_code, shift_date ON trips",
        "1",
    ),
    "trg_confirmations_locked": ("BEFORE UPDATE ON plan_confirmations", "1"),
}


def _install_locks(connection) -> list[str]:
    done = []
    connection.exec_driver_sql(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_route_identity ON routes (route_id, plan_id, vehicle_code)"
    )
    connection.exec_driver_sql(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_trip_identity ON trips (trip_code, vehicle_code)"
    )
    existing = {row[0] for row in connection.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'trigger'")}
    for name, (event, condition) in _LOCK_TRIGGERS.items():
        if name in existing:
            continue
        connection.exec_driver_sql(
            f"CREATE TRIGGER {name} {event} FOR EACH ROW WHEN {condition} "
            f"BEGIN SELECT RAISE(ABORT, '{_LOCKED}'); END"
        )
        done.append(name)
    return done


def upgrade(engine: Engine) -> list[str]:
    """Apply pending changes and return a description of what was done."""
    done = []
    tables = set(inspect(engine).get_table_names())
    with engine.begin() as connection:
        for table, columns in _PLAN_SNAPSHOT.items():
            if table not in tables:
                continue
            existing = {column["name"] for column in inspect(connection).get_columns(table)}
            for column, fill in columns.items():
                if column in existing:
                    continue
                connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} FLOAT")
                connection.exec_driver_sql(f"UPDATE {table} SET {column} = {fill}")
                done.append(f"{table}.{column}")
        if {"route_plans", "plan_vehicles", "vehicles"} <= tables | set(inspect(connection).get_table_names()):
            result = connection.exec_driver_sql(
                "INSERT INTO plan_vehicles (plan_id, vehicle_code, capacity_kg) "
                "SELECT p.plan_id, v.vehicle_code, v.capacity_kg FROM route_plans p CROSS JOIN vehicles v "
                "WHERE NOT EXISTS (SELECT 1 FROM plan_vehicles pv WHERE pv.plan_id = p.plan_id)"
            )
            if result.rowcount:
                done.append(f"plan_vehicles: {result.rowcount} rows")
        if {"routes", "route_stops", "trips", "plan_confirmations"} <= set(inspect(connection).get_table_names()):
            done += _install_locks(connection)
        if "temperature_readings" in tables:
            done += _add_status_columns(connection)
            done += _add_received_at(connection)
        if "alerts" in set(inspect(connection).get_table_names()):
            done += _add_connection_lost_index(connection)
            done += _add_driver_ack_columns(connection)
        if {"trips", "trip_drivers", "trip_progress"} <= set(inspect(connection).get_table_names()):
            done += _install_trip_rules(connection)
    return done


# Driver assignment and trip progress (Step 13). The trip_progress table itself is created by create_all.
# These triggers only act on new writes, so rows stored before this step are never touched or rejected.
_ONE_TRIP_PER_SHIFT = "Tài xế đã được giao một chuyến khác trong cùng ca."
_START_BY_DRIVER = "Chỉ tài xế được giao chuyến mới bắt đầu được chuyến, và chuyến phải bắt đầu trước khi hoàn thành."
_PROGRESS_LOCKED = "Trạng thái chuyến chỉ đi theo Đã chốt -> Đang giao -> Hoàn thành, không sửa hay quay lại."
_TRIP_RULE_TRIGGERS = {
    # One trip per driver per shift, also when two assignments arrive at the same moment (SQLite runs
    # writes one at a time, so the second insert sees the first).
    "trg_trip_drivers_one_per_shift": (
        "BEFORE INSERT ON trip_drivers",
        "EXISTS (SELECT 1 FROM trip_drivers d JOIN trips t ON t.trip_code = d.trip_code "
        "JOIN trips n ON n.trip_code = NEW.trip_code "
        "WHERE d.driver_user_id = NEW.driver_user_id AND t.shift_date = n.shift_date)",
        _ONE_TRIP_PER_SHIFT,
    ),
    # Started only by the assigned driver, and never inserted as already completed (no skipped step).
    "trg_trip_progress_start_by_driver": (
        "BEFORE INSERT ON trip_progress",
        "NEW.completed_at IS NOT NULL OR NEW.completed_by IS NOT NULL OR NOT EXISTS "
        "(SELECT 1 FROM trip_drivers d WHERE d.trip_code = NEW.trip_code AND d.driver_user_id = NEW.started_by)",
        _START_BY_DRIVER,
    ),
    # Completed once, by the driver who started it; the start and a completed row never change.
    "trg_trip_progress_update_rules": (
        "BEFORE UPDATE ON trip_progress",
        "OLD.completed_at IS NOT NULL OR NEW.trip_code IS NOT OLD.trip_code OR NEW.started_at IS NOT OLD.started_at "
        "OR NEW.started_by IS NOT OLD.started_by OR NEW.completed_at IS NULL "
        "OR NEW.completed_by IS NOT OLD.started_by",
        _PROGRESS_LOCKED,
    ),
}


def _install_trip_rules(connection) -> list[str]:
    existing = {row[0] for row in connection.exec_driver_sql("SELECT name FROM sqlite_master WHERE type = 'trigger'")}
    done = []
    for name, (event, condition, message) in _TRIP_RULE_TRIGGERS.items():
        if name in existing:
            continue
        connection.exec_driver_sql(
            f"CREATE TRIGGER {name} {event} FOR EACH ROW WHEN {condition} BEGIN SELECT RAISE(ABORT, '{message}'); END"
        )
        done.append(name)
    return done


# FR17 (Step 11.3): the driver's confirmation of a Critical alert, on the alert (D7). Added empty; the
# rules (both or neither, Critical only) are enforced by the API, and by CHECKs on new databases.
_DRIVER_ACK_COLUMNS = {
    "driver_ack_by": "VARCHAR(20) REFERENCES users (user_id)",
    "driver_ack_at": "DATETIME",
}


def _add_driver_ack_columns(connection) -> list[str]:
    existing = {column["name"] for column in inspect(connection).get_columns("alerts")}
    done = []
    for column, definition in _DRIVER_ACK_COLUMNS.items():
        if column not in existing:
            connection.exec_driver_sql(f"ALTER TABLE alerts ADD COLUMN {column} {definition}")
            done.append(f"alerts.{column}")
    return done


# FR12 (Step 11.2): reception time of each reading (rule R4). Existing readings keep it empty and
# their recording time is used instead. Nothing else in D6 is touched.
def _add_received_at(connection) -> list[str]:
    existing = {column["name"] for column in inspect(connection).get_columns("temperature_readings")}
    if "received_at" in existing:
        return []
    connection.exec_driver_sql("ALTER TABLE temperature_readings ADD COLUMN received_at DATETIME")
    return ["temperature_readings.received_at"]


# FR12: one "Mất kết nối" alert per trip and latest reading. A new index on the existing table (no
# rebuild); create_all only adds indexes when it creates a table.
_CONNECTION_LOST_INDEX = "uq_connection_lost_event"


def _add_connection_lost_index(connection) -> list[str]:
    exists = connection.exec_driver_sql(
        "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = ?", (_CONNECTION_LOST_INDEX,)
    ).scalar()
    if exists:
        return []
    connection.exec_driver_sql(
        f"CREATE UNIQUE INDEX {_CONNECTION_LOST_INDEX} ON alerts (trip_code, reading_recorded_at) "
        f"WHERE alert_type = '{AlertType.CONNECTION_LOST.value}'"
    )
    return [f"alerts.{_CONNECTION_LOST_INDEX}"]


# FR10: derived status columns of D6. Added empty; startup then classifies the existing readings
# (telemetry.classification.backfill). The raw columns are not touched.
_READING_STATUS_COLUMNS = {
    "temperature_status": f"VARCHAR(10) CONSTRAINT ck_temperature_status CHECK ({STATUS_CHECK})",
    "status_since": "DATETIME",
}


def _add_status_columns(connection) -> list[str]:
    done = []
    existing = {column["name"] for column in inspect(connection).get_columns("temperature_readings")}
    for column, definition in _READING_STATUS_COLUMNS.items():
        if column not in existing:
            connection.exec_driver_sql(f"ALTER TABLE temperature_readings ADD COLUMN {column} {definition}")
            done.append(f"temperature_readings.{column}")
    return done
