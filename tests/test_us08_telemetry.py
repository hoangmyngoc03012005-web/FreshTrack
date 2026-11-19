"""US08 / FR09: temperature intake. TC16, TC17, TC38 (MQTT authentication), TC45, TC46."""
import importlib.util
import json
import socket
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.config import PROJECT_ROOT, settings
from app.db import SessionLocal, engine
from app.routing.models import Trip, TripStatus
from app.routing.trips import VIETNAM, today_in_vietnam
from app.telemetry.ingest import Reason, Result, ingest
from app.telemetry.models import TemperatureReading
from app.telemetry.mqtt_listener import MqttListener

COORDINATOR, MONITOR, DRIVER, MANAGER, ADMIN = "dieuphoi01", "giamsat01", "taixe01", "quanly01", "quantri01"
DEVICE = {"X-Device-Key": "test-device-key"}


def stamp(minutes_ago: float = 0) -> str:
    return (datetime.now(VIETNAM) - timedelta(minutes=minutes_ago)).replace(microsecond=0).isoformat()


def record(vehicle: str, temperature: float = 3.2, at: str | None = None) -> dict:
    return {"ma_xe": vehicle, "nhiet_do": temperature, "thoi_diem": at or stamp()}


@pytest.fixture
def trips(login):
    coordinator = login(COORDINATOR)
    plan = coordinator.post("/api/routing/plans").json()
    confirmed = coordinator.post(f"/api/routing/plans/{plan['plan_id']}/confirm", json={"shift_date": today_in_vietnam().isoformat()})
    assert confirmed.status_code == 201, confirmed.text
    return {t["vehicle_code"]: t["trip_code"] for t in confirmed.json()["confirmation"]["trips"]}


@pytest.fixture
def device(client):
    def post(payload, headers=DEVICE):
        body = payload if isinstance(payload, (bytes, str)) else json.dumps(payload)
        return client.post("/api/telemetry/readings", content=body, headers={"Content-Type": "application/json", **headers})

    return post


def stored(trip_code=None):
    with SessionLocal() as db:
        query = select(TemperatureReading).order_by(TemperatureReading.recorded_at)
        if trip_code:
            query = query.where(TemperatureReading.trip_code == trip_code)
        return list(db.scalars(query))


def log_lines():
    path = Path(settings.telemetry_log_path)
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


# --- TC16: valid records are received and stored with the right trip ----------------------


def test_tc16_valid_record_is_stored_with_trip_code(trips, device):
    vehicle, trip_code = next(iter(trips.items()))
    at = stamp(1)

    response = device(record(vehicle, 3.4, at))

    assert response.status_code == 201
    assert response.json() == {"result": "accepted", "trip_code": trip_code}
    [reading] = stored()
    assert (reading.vehicle_code, reading.trip_code, reading.temperature_c) == (vehicle, trip_code, 3.4)
    assert reading.recorded_at.replace(tzinfo=UTC) == datetime.fromisoformat(at).astimezone(UTC)


def test_tc16_three_trips_receive_independently(trips, device, login):
    for minute in range(3):
        for index, vehicle in enumerate(trips):
            assert device(record(vehicle, 2.0 + index + minute / 10, stamp(5 - minute))).status_code == 201

    viewer = login(MONITOR)
    for index, (vehicle, trip_code) in enumerate(trips.items()):
        readings = viewer.get(f"/api/telemetry/trips/{trip_code}/readings").json()
        assert [r["temperature_c"] for r in readings] == [2.0 + index, 2.1 + index, 2.2 + index]
        assert all(r.trip_code == trip_code and r.vehicle_code == vehicle for r in stored(trip_code))
    assert len(stored()) == 9


def test_tc16_readings_read_back_exactly(trips, device, login):
    vehicle, trip_code = next(iter(trips.items()))
    sent = [(stamp(10 - i), round(1.5 + i * 0.37, 2)) for i in range(5)]
    for at, value in sent:
        device(record(vehicle, value, at))

    readings = login(MANAGER).get(f"/api/telemetry/trips/{trip_code}/readings").json()

    assert [(datetime.fromisoformat(r["recorded_at"]), r["temperature_c"]) for r in readings] == [
        (datetime.fromisoformat(at).astimezone(UTC), value) for at, value in sent
    ]


def test_trip_summary_shows_count_and_latest(trips, device, login):
    vehicle, trip_code = next(iter(trips.items()))
    device(record(vehicle, 2.5, stamp(2)))
    device(record(vehicle, 3.5, stamp(1)))

    summary = {t["trip_code"]: t for t in login(COORDINATOR).get("/api/telemetry/trips").json()}

    assert summary[trip_code]["reading_count"] == 2 and summary[trip_code]["last_temperature_c"] == 3.5
    assert all(summary[c]["reading_count"] == 0 for c in trips.values() if c != trip_code)


@pytest.mark.parametrize("temperature", [-30, 50, 0, -2.5, 8.1])
def test_tc16_range_limits_are_accepted(trips, device, temperature):
    assert device(record(next(iter(trips)), temperature)).status_code == 201


def test_receiving_does_not_change_trip_status(trips, device):
    vehicle = next(iter(trips))
    device(record(vehicle))

    with SessionLocal() as db:
        assert {t.status for t in db.scalars(select(Trip))} == {TripStatus.CONFIRMED}


# --- TC17: invalid records are rejected, logged and not stored ----------------------------


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"ma_xe": None}, "Thiếu trường"),
        ({"nhiet_do": None}, "Thiếu trường"),
        ({"thoi_diem": ""}, "Thiếu trường"),
        ({"nhiet_do": "ba độ"}, "Sai định dạng"),
        ({"nhiet_do": True}, "Sai định dạng"),
        ({"ma_xe": "XE 01"}, "Sai định dạng"),
        ({"thoi_diem": "12/11/2026 08:00"}, "Sai định dạng"),
        ({"thoi_diem": "2026-11-12T08:00:00"}, "Sai định dạng"),
        ({"nhiet_do": -30.1}, "Nhiệt độ ngoài dải đo"),
        ({"nhiet_do": 50.1}, "Nhiệt độ ngoài dải đo"),
        ({"thoi_diem": (datetime.now(VIETNAM) + timedelta(minutes=10)).isoformat()}, "Thời điểm ở tương lai"),
        ({"ma_xe": "XE99"}, "Xe không tồn tại"),
    ],
)
def test_tc17_invalid_records_are_rejected_and_logged(trips, device, change, reason):
    payload = {**record(next(iter(trips))), **change}

    response = device(payload)

    assert response.status_code == 422
    assert response.json()["detail"].startswith(reason)
    assert stored() == []
    assert log_lines()[-1]["reason"] == reason and log_lines()[-1]["source"] == "http"


def test_tc17_vehicle_without_trip_today_is_rejected(trips, device):
    unused = next(code for code in ("XE01", "XE02", "XE03", "XE04") if code not in trips)

    response = device(record(unused))

    assert response.status_code == 422 and response.json()["detail"].startswith("Xe không có chuyến trong ca")
    assert stored() == []


def test_tc17_reading_from_a_day_without_trip_is_rejected(trips, device):
    yesterday = (datetime.now(VIETNAM) - timedelta(days=1)).replace(microsecond=0).isoformat()

    assert device(record(next(iter(trips)), 3.0, yesterday)).status_code == 422


@pytest.mark.parametrize("body", [b"{not json", b"[1, 2]", b'"text"', "3.5"])
def test_tc17_malformed_bodies_are_rejected(trips, device, body):
    response = device(body)

    assert response.status_code == 422 and log_lines()[-1]["reason"] == "Sai định dạng"


def test_rejections_endpoint_lists_recent_entries(trips, device, login):
    device({**record(next(iter(trips))), "nhiet_do": 99})

    entries = login(MONITOR).get("/api/telemetry/rejections").json()

    assert entries[0]["reason"] == "Nhiệt độ ngoài dải đo" and entries[0]["payload"]["nhiet_do"] == 99


# --- Duplicates -------------------------------------------------------------------------


def test_identical_duplicate_is_kept_once(trips, device):
    payload = record(next(iter(trips)), 3.3, stamp(1))

    first, second = device(payload), device(payload)

    assert (first.status_code, second.status_code) == (201, 200)
    assert second.json()["result"] == "duplicate"
    assert len(stored()) == 1


def test_same_time_different_temperature_is_rejected(trips, device):
    vehicle, at = next(iter(trips)), stamp(1)
    device(record(vehicle, 3.3, at))

    response = device(record(vehicle, 4.4, at))

    assert response.status_code == 409
    assert [r.temperature_c for r in stored()] == [3.3]
    assert log_lines()[-1]["reason"] == "Trùng thời điểm nhưng khác nhiệt độ"


def test_same_instant_in_another_time_zone_is_a_duplicate(trips, device):
    vehicle = next(iter(trips))
    local = datetime.now(VIETNAM).replace(microsecond=0) - timedelta(minutes=1)
    device(record(vehicle, 3.3, local.isoformat()))

    assert device(record(vehicle, 3.3, local.astimezone(UTC).isoformat())).json()["result"] == "duplicate"


# --- Device authentication (NFR03) ------------------------------------------------------


@pytest.mark.parametrize("headers", [{}, {"X-Device-Key": "wrong"}])
def test_device_key_is_required(trips, device, headers):
    assert device(record(next(iter(trips))), headers=headers).status_code == 401
    assert stored() == []


def test_user_session_is_not_a_device(trips, login):
    response = login(COORDINATOR).post("/api/telemetry/readings", json=record(next(iter(trips))))

    assert response.status_code == 401


# --- MQTT transport (same pipeline) -------------------------------------------------------


@pytest.fixture
def listener():
    return MqttListener("127.0.0.1", 1, "u", "p")  # never started: messages are handed in directly


def test_mqtt_message_is_stored_like_http(trips, listener):
    vehicle, trip_code = next(iter(trips.items()))

    outcome = listener.handle(f"freshtrack/temperature/{vehicle}", json.dumps(record(vehicle, 4.1)).encode())

    assert outcome.result is Result.ACCEPTED and outcome.trip_code == trip_code
    assert listener.status["accepted"] == 1 and stored()[0].temperature_c == 4.1


def test_mqtt_topic_must_match_vehicle(trips, listener):
    vehicles = list(trips)
    outcome = listener.handle(f"freshtrack/temperature/{vehicles[1]}", json.dumps(record(vehicles[0])).encode())

    assert outcome.result is Result.REJECTED and stored() == []
    assert log_lines()[-1]["source"] == "mqtt"


def test_mqtt_non_json_is_rejected(trips, listener):
    assert listener.handle("freshtrack/temperature/XE01", b"\xff not json").result is Result.REJECTED
    assert listener.status["rejected"] == 1


def test_tc45_tc46_one_pipeline_for_every_source(trips):
    """NFR07: a new source only has to produce the standard record and call ingest."""
    vehicle, trip_code = next(iter(trips.items()))
    with SessionLocal() as db:
        outcome = ingest(db, record(vehicle, 2.2), "esp32-demo")

    assert outcome.result is Result.ACCEPTED and outcome.trip_code == trip_code


# --- Viewing permissions (F4) -----------------------------------------------------------


@pytest.mark.parametrize("username, status", [(COORDINATOR, 200), (MONITOR, 200), (MANAGER, 200), (DRIVER, 403), (ADMIN, 403)])
def test_view_permissions(trips, login, username, status):
    session = login(username)
    trip_code = next(iter(trips.values()))

    for path in ("/api/telemetry/trips", f"/api/telemetry/trips/{trip_code}/readings", "/api/telemetry/rejections", "/api/telemetry/status"):
        assert session.get(path).status_code == status


def test_anonymous_cannot_view(client):
    assert client.get("/api/telemetry/trips").status_code == 401


def test_unknown_trip_returns_404(login):
    assert login(MONITOR).get("/api/telemetry/trips/CX00000000-XE01/readings").status_code == 404


# --- Database integrity -----------------------------------------------------------------


def test_database_rejects_reading_on_another_vehicles_trip(trips):
    vehicles = list(trips)
    with engine.connect() as connection, pytest.raises(IntegrityError):
        connection.exec_driver_sql(
            "INSERT INTO temperature_readings (vehicle_code, recorded_at, trip_code, temperature_c) VALUES (?, '2026-01-01 00:00:00', ?, 3.0)", (vehicles[0], trips[vehicles[1]])
        )


@pytest.mark.parametrize("value", [-30.5, 51])
def test_database_rejects_out_of_range_temperature(trips, value):
    vehicle = next(iter(trips))
    with engine.connect() as connection, pytest.raises(IntegrityError):
        connection.exec_driver_sql(
            "INSERT INTO temperature_readings (vehicle_code, recorded_at, trip_code, temperature_c) VALUES (?, '2026-01-01 00:00:00', ?, ?)", (vehicle, trips[vehicle], value)
        )


def test_database_rejects_duplicate_key(trips, device):
    vehicle = next(iter(trips))
    device(record(vehicle, 3.0, stamp(1)))
    with engine.connect() as connection:
        raw_time = connection.exec_driver_sql("SELECT recorded_at FROM temperature_readings").scalar()
    with engine.connect() as connection, pytest.raises(IntegrityError):
        connection.exec_driver_sql(
            "INSERT INTO temperature_readings (vehicle_code, recorded_at, trip_code, temperature_c) VALUES (?, ?, ?, 9.0)", (vehicle, raw_time, trips[vehicle])
        )


# --- Simulator ----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def simulator():
    spec = importlib.util.spec_from_file_location("sensor_sim", PROJECT_ROOT / "simulator" / "sensor_sim.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_simulator_profiles_stay_in_expected_ranges(simulator):
    import random

    rng = random.Random(1)
    series = {name: [] for name in simulator.PROFILES}
    for name, profile in simulator.PROFILES.items():
        last = None
        for step in range(40):
            last = profile(step, rng, last)
            series[name].append(last)
    assert all(1.5 <= t <= 4.5 for t in series["normal"])
    assert 5 < series["warming"][-1] <= 8
    assert series["critical"][-1] > 8
    assert series["freezing"][-1] < 0


def test_simulator_records_are_accepted(trips, device, simulator):
    vehicle = next(iter(trips))

    assert device({"ma_xe": vehicle, "nhiet_do": simulator.normal(0, __import__("random").Random(0), None), "thoi_diem": simulator.now_stamp()}).status_code == 201


def test_simulator_invalid_records_are_all_rejected(trips, device, simulator):
    vehicle = next(iter(trips))
    for step in range(5):
        assert device(simulator.invalid_record(step, vehicle, stamp())).status_code == 422
    assert stored() == []


def test_simulator_http_transport_reports_connection_errors(simulator):
    delivered, message = simulator.HttpTransport("http://127.0.0.1:9", "k").send(record("XE01"))

    assert delivered is False and message.startswith("lỗi kết nối")


# --- Real broker (runs only when FreshTrack's Mosquitto is up) ----------------------------


def _broker_up() -> bool:
    try:
        socket.create_connection(("127.0.0.1", 1884), timeout=0.5).close()
        return (PROJECT_ROOT / "mqtt" / "credentials.env").exists()
    except OSError:
        return False


@pytest.mark.skipif(not _broker_up(), reason="FreshTrack MQTT broker is not running on 127.0.0.1:1884")
def test_tc38_real_broker_requires_credentials_and_delivers(trips, simulator):
    # A separate client ID and topic level, so a running FreshTrack backend (subscribed to
    # freshtrack/temperature/+) neither competes for the connection nor stores test records.
    test_prefix = f"freshtrack/temperature/test{int(time.time())}/"
    env = simulator.read_env(PROJECT_ROOT / "mqtt" / "credentials.env")
    real = MqttListener("127.0.0.1", 1884, env["FRESHTRACK_MQTT_USERNAME"], env["FRESHTRACK_MQTT_PASSWORD"],
                        client_id=f"freshtrack-test-{int(time.time())}", topic_prefix=test_prefix)
    real.start()
    try:
        for _ in range(50):
            if real.status["connected"]:
                break
            time.sleep(0.1)
        assert real.status["connected"]
        intruder = simulator.MqttTransport("127.0.0.1", 1884, "freshtrack-device", "wrong-password", topic_prefix=test_prefix)
        assert intruder.send(record(next(iter(trips))))[0] is False
        intruder.close()

        vehicle, trip_code = next(iter(trips.items()))
        sensor = simulator.MqttTransport("127.0.0.1", 1884, env["DEVICE_MQTT_USERNAME"], env["DEVICE_MQTT_PASSWORD"], topic_prefix=test_prefix)
        assert sensor.send(record(vehicle, 3.7))[0] is True
        sensor.close()
        for _ in range(50):
            if stored(trip_code):
                break
            time.sleep(0.1)
        assert [r.temperature_c for r in stored(trip_code)] == [3.7]
    finally:
        real.stop()
