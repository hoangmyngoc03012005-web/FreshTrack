"""Data stores D6 (temperature readings) and D9 (temperature thresholds), Data Dictionary 4.1,
and the No Data periods of P4.3 (FR12).

D6 key: vehicle code + recording time (one reading per vehicle per minute, BRULE06).
The raw columns (vehicle, time, trip, temperature, received time) are written once by P4.1 and
never changed. The status columns are derived by P4.2 (FR10) and may be recomputed when a late
reading arrives.

No Data (FR12, approved for Step 11.2) is not stored as rows of D6: D6 keeps only real, valid
readings. Each declared No Data period is one row of `no_data_periods` (design A2).
"""
from datetime import datetime, timedelta
from enum import Enum

from sqlalchemy import (
    CheckConstraint, DateTime, Float, ForeignKey, ForeignKeyConstraint, Index, Integer, String, UniqueConstraint, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

MIN_TEMPERATURE_C = -30.0
MAX_TEMPERATURE_C = 50.0
# BRULE06 (BRD Table 19, Data Dictionary 2.4): no valid reading for >= 3 minutes means No Data.
# A constant, not a D9 value: the Data Dictionary keeps it out of D9 (no flow reads it from a store).
NO_DATA_AFTER = timedelta(minutes=3)


class TemperatureStatus(str, Enum):
    """Domain of "Trạng thái nhiệt độ" (Data Dictionary 2.4).

    FR10 only ever writes Normal, Warning or Critical to D6. "No Data" (FR12) is the status of a
    trip while one of its No Data periods is open (`no_data_periods`); it is never written to a reading.
    """

    NORMAL = "Normal"
    WARNING = "Warning"
    CRITICAL = "Critical"
    NO_DATA = "No Data"


STATUS_VALUES = ", ".join(f"'{s.value}'" for s in TemperatureStatus)
STATUS_CHECK = f"temperature_status IS NULL OR temperature_status IN ({STATUS_VALUES})"


class TemperatureReading(Base):
    __tablename__ = "temperature_readings"
    __table_args__ = (
        CheckConstraint(
            f"temperature_c BETWEEN {MIN_TEMPERATURE_C} AND {MAX_TEMPERATURE_C}", name="ck_temperature_range"
        ),
        CheckConstraint(STATUS_CHECK, name="ck_temperature_status"),
        # The trip must belong to the same vehicle, so readings can never land on another vehicle's trip.
        ForeignKeyConstraint(["trip_code", "vehicle_code"], ["trips.trip_code", "trips.vehicle_code"], name="fk_reading_trip"),
    )

    vehicle_code: Mapped[str] = mapped_column(String(20), ForeignKey("vehicles.vehicle_code"), primary_key=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    trip_code: Mapped[str] = mapped_column(String(30))
    temperature_c: Mapped[float] = mapped_column(Float)
    # Derived (FR10). Nullable only because the columns are added to existing databases by
    # migration; startup classifies every reading, and ingest classifies each new one.
    temperature_status: Mapped[str | None] = mapped_column(String(10))
    status_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Server time when P4.1 stored the reading (FR12, rule R4). Empty for readings stored before Step 11.2.
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NoDataPeriod(Base):
    """One declared No Data period of a trip (P4.3, FR12, BRULE06; Data Dictionary 5.2.4, F-4.3-2).

    Opened by the timer when no valid reading has been *received* for >= 3 minutes (rule R4),
    together with exactly one "Mất kết nối" alert. Two recovery points are kept apart:
    - transport resumed: the first reading stored after the period opened, whatever its recording
      time (for example a buffered reading sent late);
    - data current again (`ended_at`): the first stored reading recorded after `last_reading_at`
      and less than 3 minutes old when received. Only this closes the period.
    `last_reading_at` (recording time of the trip's latest reading when the period was declared)
    is the fixed anchor used by FR10 (rule B3); it never changes. Rows are never deleted.
    """

    __tablename__ = "no_data_periods"
    __table_args__ = (
        ForeignKeyConstraint(["trip_code", "vehicle_code"], ["trips.trip_code", "trips.vehicle_code"], name="fk_no_data_trip"),
        ForeignKeyConstraint(
            ["vehicle_code", "last_reading_at"],
            ["temperature_readings.vehicle_code", "temperature_readings.recorded_at"],
            name="fk_no_data_last_reading",
        ),
        # One period per loss of data (the same latest reading can only start one period) ...
        UniqueConstraint("trip_code", "last_reading_at", name="uq_no_data_event"),
        # ... and at most one open period per trip ("if the vehicle is already No Data, no new alert").
        Index("uq_no_data_open_per_trip", "trip_code", unique=True, sqlite_where=text("ended_at IS NULL")),
        CheckConstraint("detected_at >= started_at", name="ck_no_data_detected"),
        CheckConstraint(
            "(ended_at IS NULL AND recovered_reading_at IS NULL) "
            "OR (ended_at IS NOT NULL AND recovered_reading_at IS NOT NULL AND ended_at >= detected_at "
            "AND recovered_reading_at > last_reading_at AND transport_resumed_at IS NOT NULL)",
            name="ck_no_data_recovery",
        ),
        CheckConstraint(
            "(transport_resumed_at IS NULL) = (transport_resumed_reading_at IS NULL)", name="ck_no_data_transport",
        ),
    )

    period_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vehicle_code: Mapped[str] = mapped_column(String(20), ForeignKey("vehicles.vehicle_code"))
    trip_code: Mapped[str] = mapped_column(String(30))
    last_reading_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # anchor L (recording time)
    last_received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # latest reception before the loss
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # last_received_at + 3 min
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # when the timer declared it
    alert_code: Mapped[str] = mapped_column(String(10), ForeignKey("alerts.alert_code"), unique=True)
    transport_resumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    transport_resumed_reading_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recovered_reading_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TemperatureThreshold(Base):
    """D9 (Data Dictionary 4.1): thresholds read by P4.2. Preloaded from BRULE05, read-only in the MVP.

    One shared set for the MVP product groups (vegetables and fresh meat, Data Dictionary 2.4);
    per-group thresholds and editing are FR15 (Could), not built. No API writes this table.
    """

    __tablename__ = "temperature_thresholds"
    __table_args__ = (
        CheckConstraint(
            "warning_min_c <= normal_min_c AND normal_min_c < normal_max_c AND normal_max_c <= warning_max_c",
            name="ck_threshold_order",
        ),
        CheckConstraint("warning_to_critical_minutes > 0", name="ck_threshold_duration"),
    )

    threshold_code: Mapped[str] = mapped_column(String(20), primary_key=True)
    product_group: Mapped[str] = mapped_column(String(100))
    normal_min_c: Mapped[float] = mapped_column(Float)
    normal_max_c: Mapped[float] = mapped_column(Float)
    warning_min_c: Mapped[float] = mapped_column(Float)
    warning_max_c: Mapped[float] = mapped_column(Float)
    warning_to_critical_minutes: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(100))
