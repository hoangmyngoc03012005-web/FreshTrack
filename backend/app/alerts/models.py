"""Data store D7: temperature alerts (Data Dictionary 2.5 and 4.1; BRULE08).

One row per alert. The handling lifecycle (Mới -> Đã xác nhận -> Đã xử lý) is independent of the
temperature status in D6. Rows are never deleted: closed alerts are the alert history (FR14).

Fields beyond Data Dictionary 2.5, approved for Step 8:
- reading_recorded_at: the D6 reading whose status change raised the alert (flow F-5.1-1 carries
  the recording time); with trip and level it identifies the status-change event.
- related_alert_code: on a Critical alert, the Warning alert of the same abnormal period it
  escalated from (Warning -> Critical), so the two are shown as one period.
- recomputed_at: set when a late reading recomputed the trip's history and this alert's status
  change no longer exists in the recomputed sequence. The alert itself is kept unchanged.
The driver acknowledgement fields of D7 (FR17, Step 11.3): driver_ack_by / driver_ack_at = "Mã người
dùng xác nhận nhận thông báo cảnh báo Critical" / "Thời điểm xác nhận"; "Xác nhận đã nhận thông báo" = Có
when they are set. Only on Critical alerts (BRULE08); independent of the handling lifecycle.

"Mất kết nối" alerts (FR12, Step 11.2) have no level and no temperature; reading_recorded_at is the
recording time of the trip's latest valid reading when No Data was declared (flow F-5.1-3). Each
belongs to exactly one row of no_data_periods. They are never escalated (BRULE08 escalation is for
Critical only) and never changed by FR10 recomputation.
"""
from datetime import datetime
from enum import Enum

from sqlalchemy import (
    CheckConstraint, DateTime, Float, ForeignKey, ForeignKeyConstraint, Index, String, Text, UniqueConstraint, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AlertType(str, Enum):
    THRESHOLD = "Vượt ngưỡng nhiệt độ"
    CONNECTION_LOST = "Mất kết nối"  # FR12 (Should): raised by P4.3 when a trip goes No Data


class AlertLevel(str, Enum):
    WARNING = "Warning"
    CRITICAL = "Critical"


class AlertStatus(str, Enum):
    NEW = "Mới"
    ACKNOWLEDGED = "Đã xác nhận"
    RESOLVED = "Đã xử lý"


def _values(enum: type[Enum]) -> str:
    return ", ".join(f"'{member.value}'" for member in enum)


_T, _L, _S = AlertType, AlertLevel, AlertStatus


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        ForeignKeyConstraint(["trip_code", "vehicle_code"], ["trips.trip_code", "trips.vehicle_code"], name="fk_alert_trip"),
        ForeignKeyConstraint(
            ["vehicle_code", "reading_recorded_at"],
            ["temperature_readings.vehicle_code", "temperature_readings.recorded_at"],
            name="fk_alert_reading",
        ),
        # One alert per status-change event: trip + triggering reading + new level (FR11, AC 10-3).
        UniqueConstraint("trip_code", "reading_recorded_at", "level", name="uq_alert_event"),
        # uq_alert_event cannot cover "Mất kết nối" alerts: their level is NULL and SQLite treats NULLs
        # as distinct. One such alert per trip and latest reading (FR12: no duplicate alerts).
        Index(
            "uq_connection_lost_event", "trip_code", "reading_recorded_at", unique=True,
            sqlite_where=text(f"alert_type = '{AlertType.CONNECTION_LOST.value}'"),
        ),
        CheckConstraint(f"alert_type IN ({_values(_T)})", name="ck_alert_type"),
        CheckConstraint(
            f"(alert_type = '{_T.THRESHOLD.value}' AND level IN ({_values(_L)}) "
            "AND reading_recorded_at IS NOT NULL AND temperature_c IS NOT NULL) "
            f"OR (alert_type = '{_T.CONNECTION_LOST.value}' AND level IS NULL)",
            name="ck_alert_level",
        ),
        CheckConstraint(f"status IN ({_values(_S)})", name="ck_alert_status"),
        # BRULE08: the steps go in order and each one records who and when (AC 12-1).
        CheckConstraint(
            f"(status = '{_S.NEW.value}' AND acknowledged_by IS NULL AND acknowledged_at IS NULL "
            "AND handled_by IS NULL AND handled_at IS NULL) "
            f"OR (status = '{_S.ACKNOWLEDGED.value}' AND acknowledged_by IS NOT NULL AND acknowledged_at IS NOT NULL "
            "AND handled_by IS NULL AND handled_at IS NULL) "
            f"OR (status = '{_S.RESOLVED.value}' AND acknowledged_by IS NOT NULL AND acknowledged_at IS NOT NULL "
            "AND handled_by IS NOT NULL AND handled_at IS NOT NULL AND length(trim(action_taken)) > 0)",
            name="ck_alert_lifecycle",
        ),
        CheckConstraint("acknowledged_at IS NULL OR acknowledged_at >= raised_at", name="ck_alert_ack_time"),
        CheckConstraint("handled_at IS NULL OR handled_at >= acknowledged_at", name="ck_alert_handled_time"),
        # BRULE08 / AC 12-3: a Critical alert cannot be closed without handling notes.
        CheckConstraint(
            f"NOT (level = '{_L.CRITICAL.value}' AND status = '{_S.RESOLVED.value}' "
            "AND (handling_note IS NULL OR length(trim(handling_note)) = 0))",
            name="ck_alert_critical_note",
        ),
        CheckConstraint(f"escalated_at IS NULL OR level = '{_L.CRITICAL.value}'", name="ck_alert_escalation"),
        CheckConstraint("(driver_ack_by IS NULL) = (driver_ack_at IS NULL)", name="ck_alert_driver_ack"),
        CheckConstraint(f"driver_ack_by IS NULL OR level = '{_L.CRITICAL.value}'", name="ck_alert_driver_ack_critical"),
    )

    alert_code: Mapped[str] = mapped_column(String(10), primary_key=True)
    alert_type: Mapped[str] = mapped_column(String(30))
    level: Mapped[str | None] = mapped_column(String(10))
    vehicle_code: Mapped[str] = mapped_column(String(20), ForeignKey("vehicles.vehicle_code"))
    trip_code: Mapped[str] = mapped_column(String(30))
    reading_recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    temperature_c: Mapped[float | None] = mapped_column(Float)
    raised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # Thời điểm phát sinh
    status: Mapped[str] = mapped_column(String(15))
    acknowledged_by: Mapped[str | None] = mapped_column(String(20), ForeignKey("users.user_id"))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    handled_by: Mapped[str | None] = mapped_column(String(20), ForeignKey("users.user_id"))
    handled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    action_taken: Mapped[str | None] = mapped_column(Text)  # Hành động xử lý
    handling_note: Mapped[str | None] = mapped_column(Text)  # Nội dung xử lý
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # Thời điểm báo quá hạn
    related_alert_code: Mapped[str | None] = mapped_column(String(10), ForeignKey("alerts.alert_code"))
    recomputed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    driver_ack_by: Mapped[str | None] = mapped_column(String(20), ForeignKey("users.user_id"))  # FR17
    driver_ack_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # FR17
