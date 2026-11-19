"""Shared helpers for the Step 8 alert tests (test database only, from conftest)."""
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.alerts.models import Alert
from app.db import SessionLocal
from app.routing.presenter import as_utc
from app.routing.trips import VIETNAM, today_in_vietnam
from app.telemetry.ingest import ingest

COORDINATOR, MONITOR, DRIVER, MANAGER, ADMIN = "dieuphoi01", "giamsat01", "taixe01", "quanly01", "quantri01"
MONITOR_ID, MANAGER_ID = "ND002", "ND004"
DEVICE = {"X-Device-Key": "test-device-key", "Content-Type": "application/json"}


def confirm_today(login) -> dict[str, str]:
    coordinator = login(COORDINATOR)
    plan = coordinator.post("/api/routing/plans").json()
    confirmed = coordinator.post(f"/api/routing/plans/{plan['plan_id']}/confirm", json={"shift_date": today_in_vietnam().isoformat()})
    assert confirmed.status_code == 201, confirmed.text
    return {t["vehicle_code"]: t["trip_code"] for t in confirmed.json()["confirmation"]["trips"]}


def base_minute(minutes_back: int = 40) -> datetime:
    start = (datetime.now(VIETNAM) - timedelta(minutes=minutes_back)).replace(second=0, microsecond=0)
    if start.date() != today_in_vietnam():
        pytest.skip(f"Needs {minutes_back} minutes of today's shift; run again later in the day.")
    return start


def record(vehicle: str, temperature: float, when: datetime) -> dict:
    return {"ma_xe": vehicle, "nhiet_do": temperature, "thoi_diem": when.isoformat()}


def post(client, vehicle: str, temperature: float, when: datetime):
    return client.post("/api/telemetry/readings", headers=DEVICE, content=json.dumps(record(vehicle, temperature, when)))


def put(vehicle: str, temperature: float, when: datetime, now: datetime | None = None):
    with SessionLocal() as db:
        return ingest(db, record(vehicle, temperature, when), "http", now=now)


def alerts(trip_code: str | None = None) -> list[Alert]:
    with SessionLocal() as db:
        query = select(Alert).order_by(Alert.reading_recorded_at, Alert.alert_code)
        if trip_code:
            query = query.where(Alert.trip_code == trip_code)
        return list(db.scalars(query))


def keys(rows: list[Alert]) -> list[tuple[datetime, str]]:
    return [(as_utc(a.reading_recorded_at), a.level) for a in rows]


def utc(when: datetime) -> datetime:
    return when.astimezone(UTC)
