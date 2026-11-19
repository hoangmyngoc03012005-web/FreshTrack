"""US12 / FR13: acknowledge, resolve and escalate alerts (BRULE08). TC23, TC24, TC25, permissions,
restart and migration. Test database only; time-dependent rules use a fixed clock."""
import sqlite3
import threading
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from alerts_common import (
    ADMIN, COORDINATOR, DRIVER, MANAGER, MONITOR, MONITOR_ID, alerts, base_minute, confirm_today, put,
)
from app import migrations
from app.alerts import escalation, service
from app.alerts.models import Alert, AlertStatus
from app.db import Base, SessionLocal, engine
from app.routing.presenter import as_utc
from app.startup import init_database
from app.telemetry import classification

T0 = datetime(2026, 11, 13, 1, 0, tzinfo=UTC)


@pytest.fixture
def trips(login):
    return confirm_today(login)


@pytest.fixture
def base():
    return base_minute(40)


def raise_alert(trips, base, temperature=9.0, minute=0, raised=None, vehicle_index=0):
    """Create one alert through the real intake; `raised` fixes its Thời điểm phát sinh."""
    vehicle = list(trips)[vehicle_index]
    outcome = put(vehicle, temperature, base + timedelta(minutes=minute), now=raised)
    [code] = outcome.alerts_created
    return code


def get(code) -> Alert:
    with SessionLocal() as db:
        return db.get(Alert, code)


# --- TC23: Mới -> Đã xác nhận -> Đã xử lý, who and when at each step --------------------------


def test_tc23_full_lifecycle_through_the_api(trips, base, login):
    code = raise_alert(trips, base)
    monitor = login(MONITOR)

    acknowledged = monitor.post(f"/api/alerts/{code}/acknowledge")
    assert acknowledged.status_code == 200, acknowledged.text
    body = acknowledged.json()
    assert (body["status"], body["acknowledged_by"], body["acknowledged_by_name"]) == ("Đã xác nhận", MONITOR_ID, "Giám sát Demo")

    resolved = monitor.post(f"/api/alerts/{code}/resolve", json={"action_taken": "Gọi tài xế kiểm tra thùng lạnh", "handling_note": "Cửa thùng hở, đã đóng lại"})
    assert resolved.status_code == 200, resolved.text
    body = resolved.json()
    assert (body["status"], body["handled_by"], body["action_taken"], body["handling_note"]) == (
        "Đã xử lý", MONITOR_ID, "Gọi tài xế kiểm tra thùng lạnh", "Cửa thùng hở, đã đóng lại")
    raised, acked, handled = (datetime.fromisoformat(body[k]) for k in ("raised_at", "acknowledged_at", "handled_at"))
    assert raised <= acked <= handled
    assert monitor.get("/api/alerts?state=resolved").json()[0]["alert_code"] == code
    assert monitor.get("/api/alerts?state=open").json() == []


def test_steps_cannot_be_skipped_or_repeated(trips, base, login):
    code = raise_alert(trips, base)
    monitor = login(MONITOR)
    skip = monitor.post(f"/api/alerts/{code}/resolve", json={"action_taken": "x", "handling_note": "y"})
    assert skip.status_code == 409 and get(code).status == "Mới"
    assert monitor.post(f"/api/alerts/{code}/acknowledge").status_code == 200
    assert monitor.post(f"/api/alerts/{code}/acknowledge").status_code == 409
    assert monitor.post(f"/api/alerts/{code}/resolve", json={"action_taken": "x", "handling_note": "y"}).status_code == 200
    assert monitor.post(f"/api/alerts/{code}/resolve", json={"action_taken": "x", "handling_note": "y"}).status_code == 409
    assert monitor.post(f"/api/alerts/{code}/acknowledge").status_code == 409
    assert monitor.post("/api/alerts/CB99999/acknowledge").status_code == 404


def test_acknowledging_and_resolving_can_be_done_by_different_monitors(trips, base, login):
    admin = login(ADMIN)
    created = admin.post("/api/users", json={"username": "giamsat02", "display_name": "Giám sát Hai", "password": "FreshTrack@2026", "role": "Giám sát chuỗi lạnh"})
    assert created.status_code == 201, created.text
    code = raise_alert(trips, base)
    login(MONITOR).post(f"/api/alerts/{code}/acknowledge")
    second = login("giamsat02").post(f"/api/alerts/{code}/resolve", json={"action_taken": "Chuyển hàng sang xe khác", "handling_note": "Đã chuyển"})
    assert second.status_code == 200
    assert (second.json()["acknowledged_by"], second.json()["handled_by"]) == (MONITOR_ID, created.json()["user_id"])


def test_two_monitors_acknowledging_at_once_succeed_only_once(trips, base):
    code = raise_alert(trips, base)
    results, barrier = [], threading.Barrier(2)

    def attempt():
        barrier.wait()
        with SessionLocal() as db:
            try:
                service.acknowledge(db, code, MONITOR_ID)
                results.append("ok")
            except service.AlertConflict:
                results.append("conflict")

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["conflict", "ok"]


# --- TC25: Critical cannot be closed without handling notes ------------------------------------


@pytest.mark.parametrize("note", [None, "", "   "])
def test_tc25_critical_needs_handling_notes(trips, base, login, note):
    code = raise_alert(trips, base, temperature=9.0)
    monitor = login(MONITOR)
    monitor.post(f"/api/alerts/{code}/acknowledge")
    refused = monitor.post(f"/api/alerts/{code}/resolve", json={"action_taken": "Kiểm tra", "handling_note": note})
    assert refused.status_code == 422 and "BRULE08" in refused.json()["detail"]
    assert get(code).status == "Đã xác nhận"
    assert monitor.post(f"/api/alerts/{code}/resolve", json={"action_taken": "Kiểm tra", "handling_note": "Đã xử lý xong"}).status_code == 200


def test_warning_can_be_closed_without_notes_but_needs_an_action(trips, base, login):
    code = raise_alert(trips, base, temperature=6.0)
    monitor = login(MONITOR)
    monitor.post(f"/api/alerts/{code}/acknowledge")
    assert monitor.post(f"/api/alerts/{code}/resolve", json={"action_taken": "  "}).status_code == 422
    closed = monitor.post(f"/api/alerts/{code}/resolve", json={"action_taken": "Theo dõi thêm", "handling_note": "  "})
    assert closed.status_code == 200 and closed.json()["handling_note"] is None


def test_database_itself_refuses_to_close_critical_without_notes(trips, base):
    code = raise_alert(trips, base, temperature=9.0)
    with SessionLocal() as db, pytest.raises(IntegrityError):
        db.execute(text("UPDATE alerts SET status='Đã xử lý', acknowledged_by='ND002', acknowledged_at=raised_at, "
                        "handled_by='ND002', handled_at=raised_at, action_taken='x', handling_note=' ' WHERE alert_code=:c"), {"c": code})
        db.commit()
    with SessionLocal() as db, pytest.raises(IntegrityError):  # and skipping "Đã xác nhận"
        db.execute(text("UPDATE alerts SET status='Đã xử lý' WHERE alert_code=:c"), {"c": code})
        db.commit()


def test_an_alert_can_be_closed_while_the_trip_is_still_critical(trips, base, login):
    code = raise_alert(trips, base, temperature=9.0)
    put(list(trips)[0], 9.5, base + timedelta(minutes=1))
    monitor = login(MONITOR)
    monitor.post(f"/api/alerts/{code}/acknowledge")
    closed = monitor.post(f"/api/alerts/{code}/resolve", json={"action_taken": "Báo kho chuẩn bị nhận hàng", "handling_note": "Xe vẫn đang lạnh kém"})
    assert closed.status_code == 200 and closed.json()["trip_current_status"] == "Critical"
    put(list(trips)[0], 9.6, base + timedelta(minutes=2))  # still Critical: no new alert (status unchanged)
    assert len(alerts()) == 1


# --- TC24: escalation after more than 10 minutes -----------------------------------------------


@pytest.mark.parametrize(("after", "escalated"), [
    (timedelta(minutes=9, seconds=59), False),
    (timedelta(minutes=10), False),  # exactly 10 minutes is still on time (approved boundary)
    (timedelta(minutes=10, microseconds=1), True),
    (timedelta(minutes=10, seconds=1), True),
    (timedelta(minutes=10, seconds=60), True),
])
def test_tc24_escalation_boundary(trips, base, after, escalated):
    raised = base + timedelta(minutes=1)
    code = raise_alert(trips, base, raised=raised)
    with SessionLocal() as db:
        done = service.escalate_overdue(db, now=raised + after)
    assert (done == [code]) is escalated
    alert = get(code)
    assert alert.status == "Mới"  # escalation never changes the handling status
    assert (alert.escalated_at is not None) is escalated
    if escalated:
        assert as_utc(alert.escalated_at) == raised + after


def test_escalation_is_reported_once(trips, base):
    raised = base + timedelta(minutes=1)
    code = raise_alert(trips, base, raised=raised)
    with SessionLocal() as db:
        assert service.escalate_overdue(db, now=raised + timedelta(minutes=11)) == [code]
        assert service.escalate_overdue(db, now=raised + timedelta(minutes=12)) == []
    assert as_utc(get(code).escalated_at) == raised + timedelta(minutes=11)


def test_acknowledged_in_time_is_never_escalated(trips, base):
    raised = base + timedelta(minutes=1)
    early = raise_alert(trips, base, raised=raised, vehicle_index=0)
    on_the_dot = raise_alert(trips, base, raised=raised, vehicle_index=1)
    with SessionLocal() as db:
        service.acknowledge(db, early, MONITOR_ID, now=raised + timedelta(minutes=9, seconds=59))
        service.acknowledge(db, on_the_dot, MONITOR_ID, now=raised + timedelta(minutes=10))
        assert service.escalate_overdue(db, now=raised + timedelta(hours=2)) == []


def test_warning_is_never_escalated(trips, base):
    raised = base + timedelta(minutes=1)
    code = raise_alert(trips, base, temperature=6.0, raised=raised)
    with SessionLocal() as db:
        assert service.escalate_overdue(db, now=raised + timedelta(hours=2)) == []
    assert get(code).escalated_at is None


def test_escalated_alert_continues_its_lifecycle(trips, base, login):
    raised = datetime.now(UTC) - timedelta(minutes=11)
    code = raise_alert(trips, base, raised=raised)
    monitor = login(MONITOR)
    listed = monitor.get("/api/alerts").json()  # reading the list runs the check
    assert listed[0]["escalated_at"] and listed[0]["overdue"] is True
    escalated_at = get(code).escalated_at
    assert monitor.post(f"/api/alerts/{code}/acknowledge").status_code == 200
    assert monitor.post(f"/api/alerts/{code}/resolve", json={"action_taken": "a", "handling_note": "b"}).status_code == 200
    assert get(code).escalated_at == escalated_at  # the report stays on record


def test_concurrent_checks_report_once(trips, base):
    raised = base + timedelta(minutes=1)
    code = raise_alert(trips, base, raised=raised)
    reported, barrier = [], threading.Barrier(3)

    def check():
        barrier.wait()
        with SessionLocal() as db:
            reported.extend(service.escalate_overdue(db, now=raised + timedelta(minutes=11)))

    threads = [threading.Thread(target=check) for _ in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert reported == [code]


def test_restart_reports_overdue_alerts_once(trips, base):
    raised = datetime.now(UTC) - timedelta(minutes=15)
    code = raise_alert(trips, base, raised=raised)
    init_database()  # what the backend does at startup
    first = get(code).escalated_at
    assert first is not None
    init_database()
    assert escalation.check_once() == []
    assert get(code).escalated_at == first
    assert len(alerts()) == 1  # startup never creates alerts


def test_manager_sees_stored_escalations_after_logging_in_later(trips, base, login):
    raised = datetime.now(UTC) - timedelta(minutes=30)
    code = raise_alert(trips, base, raised=raised)
    with SessionLocal() as db:
        service.escalate_overdue(db)
    manager = login(MANAGER)  # logs in after the report was made
    [shown] = manager.get("/api/alerts/escalations").json()
    assert shown["alert_code"] == code and shown["escalated_at"]
    assert manager.get("/api/alerts/summary").json()["escalated_open"] == 1


# --- Permissions (BRULE07, BRD Table 18), checked in the backend --------------------------------


@pytest.mark.parametrize(("user", "view", "process", "escalations"), [
    (COORDINATOR, 200, 403, 403),
    (MONITOR, 200, None, 403),
    (MANAGER, 200, 403, 200),
    (DRIVER, 403, 403, 403),
    (ADMIN, 403, 403, 403),
])
def test_permissions_follow_the_matrix(trips, base, login, user, view, process, escalations):
    code = raise_alert(trips, base)
    session = login(user)
    assert session.get("/api/alerts").status_code == view
    assert session.get("/api/alerts/summary").status_code == view
    assert session.get(f"/api/alerts/{code}").status_code == view
    assert session.get("/api/alerts/escalations").status_code == escalations
    if process:
        assert session.post(f"/api/alerts/{code}/acknowledge").status_code == process
        assert session.post(f"/api/alerts/{code}/resolve", json={"action_taken": "x", "handling_note": "y"}).status_code == process
        assert get(code).status == "Mới"


def test_not_logged_in_is_refused(client):
    assert client.get("/api/alerts").status_code == 401
    assert client.post("/api/alerts/CB00001/acknowledge").status_code == 401


def test_summary_counts(trips, base, login):
    critical = raise_alert(trips, base, temperature=9.0, vehicle_index=0)
    raise_alert(trips, base, temperature=6.0, vehicle_index=1)
    monitor = login(MONITOR)
    monitor.post(f"/api/alerts/{critical}/acknowledge")
    assert monitor.get("/api/alerts/summary").json() == {"open": 2, "new": 1, "critical_open": 1, "escalated_open": 0}
    assert monitor.get("/api/alerts?state=bad").status_code == 422


# --- Migration of a Step 7 database --------------------------------------------------------------


def test_migration_only_adds_d7_and_creates_no_retroactive_alerts(tmp_path):
    path = tmp_path / "step7.db"
    legacy = create_engine(f"sqlite:///{path.as_posix()}")
    Base.metadata.create_all(legacy, tables=[t for name, t in Base.metadata.tables.items() if name != "alerts"])
    with sqlite3.connect(path) as raw:  # abnormal readings stored before Step 8
        raw.executemany(
            "INSERT INTO temperature_readings (vehicle_code, recorded_at, trip_code, temperature_c, temperature_status, status_since) VALUES (?,?,?,?,?,?)",
            [("XE01", "2026-11-13 01:00:00.000000", "CX20261113-XE01", 9.0, "Critical", "2026-11-13 01:00:00.000000"),
             ("XE01", "2026-11-13 01:01:00.000000", "CX20261113-XE01", 6.0, "Critical", "2026-11-13 01:00:00.000000")])
        before = raw.execute("SELECT * FROM temperature_readings ORDER BY recorded_at").fetchall()
    Session = sessionmaker(bind=legacy, autoflush=False, expire_on_commit=False)

    def start():
        Base.metadata.create_all(legacy)
        changes = migrations.upgrade(legacy)
        with Session() as db:
            classification.seed_thresholds(db)
            classification.backfill(db)
            service.escalate_overdue(db)
        return changes

    start()
    assert "alerts" in inspect(legacy).get_table_names()
    with sqlite3.connect(path) as raw:
        assert raw.execute("SELECT count(*) FROM alerts").fetchone()[0] == 0
        assert raw.execute("SELECT * FROM temperature_readings ORDER BY recorded_at").fetchall() == before
        assert raw.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert start() == []  # second start: nothing to do
    legacy.dispose()


def test_d7_table_shape():
    """Data Dictionary 2.5 fields plus the three approved technical fields, and the FR17 driver
    confirmation fields of a Critical alert (Step 11.3, approved update of this scope check)."""
    columns = {c["name"] for c in inspect(engine).get_columns("alerts")}
    assert columns == {
        "alert_code", "alert_type", "level", "vehicle_code", "trip_code", "temperature_c", "raised_at", "status",
        "acknowledged_by", "acknowledged_at", "handled_by", "handled_at", "action_taken", "handling_note",
        "escalated_at", "reading_recorded_at", "related_alert_code", "recomputed_at",
        "driver_ack_by", "driver_ack_at",
    }
