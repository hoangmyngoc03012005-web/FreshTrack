"""FR12 Phase 2 (step 2a): M1 persistent MQTT session with separate demo/real topics and client ids,
M2 broker persistence (and the upgrade script that configures it), M3 10-second reconnect, M4 early
flush of the simulator backlog.

Integration tests use a THROWAWAY Mosquitto on 127.0.0.1:1885 with password, ACL and persistence,
configured in %LOCALAPPDATA%\\FreshTrack\\test-broker-p2\\<random> (ASCII path, as Mosquitto needs) by
running scripts\\upgrade-mqtt-config.ps1 on an old-style configuration. Never FreshTrack's broker on
1884, never its configuration, ACL or passwords, never the project database. A broker is stopped
gracefully with `mosquitto_signal -p <its own pid> shutdown` (never `-a`).
"""
import hashlib
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import time
import uuid
from datetime import timedelta
from pathlib import Path

import paho.mqtt.client as mqtt
import pytest
from sqlalchemy import func, select

from alerts_common import base_minute, confirm_today, record
from app.config import PROJECT_ROOT, settings
from app.db import SessionLocal
from app.telemetry.ingest import Result
from app.telemetry.models import TemperatureReading
from app.telemetry.mqtt_listener import DEMO_TOPIC_PREFIX, TOPIC_PREFIX, MqttListener

MOSQUITTO = Path(r"C:\Program Files\mosquitto\mosquitto.exe")
PASSWD = MOSQUITTO.with_name("mosquitto_passwd.exe")
SIGNAL = MOSQUITTO.with_name("mosquitto_signal.exe")
UPGRADE = PROJECT_ROOT / "scripts" / "upgrade-mqtt-config.ps1"
PORT = 1885
DEVICE = ("freshtrack-device", "device-test-only")
BACKEND = ("freshtrack-backend", "backend-test-only")


def _load_simulator():
    spec = importlib.util.spec_from_file_location("sensor_sim_phase2", PROJECT_ROOT / "simulator" / "sensor_sim.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sim = _load_simulator()


def wait_for(condition, timeout: float = 15.0, step: float = 0.1) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(step)
    return condition()


def port_open(port: int) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.3).close()
        return True
    except OSError:
        return False


# --- M3 / M1 configuration (no broker) ----------------------------------------------------------


def test_m3_reconnect_waits_at_most_ten_seconds():
    assert sim.RECONNECT_MAX_SECONDS == 10 and settings.mqtt_reconnect_max_seconds == 10
    listener = MqttListener("127.0.0.1", PORT, *BACKEND, client_id="t-cfg", persistent_session=True, reconnect_max_seconds=10)
    assert listener._client._reconnect_max_delay == 10 and listener._client._clean_session is False


def test_m1_real_backend_defaults_and_a_plain_listener_stays_non_persistent():
    assert settings.mqtt_topic_prefix == TOPIC_PREFIX == "freshtrack/temperature/"
    assert settings.mqtt_client_id == "freshtrack-backend-real" and settings.mqtt_persistent_session is True
    assert DEMO_TOPIC_PREFIX == sim.DEMO_TOPIC_PREFIX == "freshtrack-demo/temperature/"
    plain = MqttListener("127.0.0.1", PORT, *BACKEND, client_id="t-plain")  # e.g. TC38's test listener
    assert plain._client._clean_session is True and plain.status["persistent_session"] is False


def test_m1_demo_mode_sets_its_own_topic_and_client_id():
    text = (PROJECT_ROOT / "scripts" / "dev-lib.ps1").read_text(encoding="utf-8-sig")
    demo_block = text[text.index("if ($DemoDb) {"):text.index("$FreshTrackServices.backend.Command")]
    assert "FRESHTRACK_MQTT_TOPIC_PREFIX=freshtrack-demo/temperature/" in demo_block
    assert "FRESHTRACK_MQTT_CLIENT_ID=freshtrack-backend-demo" in demo_block


def test_m1_simulator_command_line_defaults_to_the_demo_topic():
    assert sim.parse_args([]).topic_prefix == DEMO_TOPIC_PREFIX
    assert sim.parse_args(["--topic-prefix", "freshtrack/temperature"]).topic_prefix == TOPIC_PREFIX  # only when named


def test_m1_m4_simulator_main_uses_demo_topic_and_wakes_on_reconnect(monkeypatch):
    seen = {}

    class FakeTransport:
        def __init__(self, host, port, username, password, topic_prefix=sim.TOPIC_PREFIX):
            seen["topic_prefix"] = topic_prefix

        def ready(self):
            return True

        def close(self):
            pass

    monkeypatch.setattr(sim, "MqttTransport", FakeTransport)
    monkeypatch.setattr(sim, "run", lambda *a, **k: seen.update(wake=k.get("wake")) or {})
    assert sim.main(["--transport", "mqtt", "--vehicles", "XE01", "--count", "1"]) == 0
    assert seen["topic_prefix"] == DEMO_TOPIC_PREFIX and callable(seen["wake"])


# --- M4 with a fake clock (no broker) ------------------------------------------------------------


class Clock:
    def __init__(self):
        self.now, self.sleeps = 0.0, []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class DownTransport:
    """Not ready while the clock is inside [down_from, down_until)."""

    def __init__(self, clock, down_from, down_until):
        self.clock, self.down = clock, (down_from, down_until)
        self.delivered: list[tuple[float, dict]] = []

    def ready(self):
        return not (self.down[0] <= self.clock.now < self.down[1])

    def send(self, record):
        if not self.ready():
            return False, "lỗi kết nối"
        self.delivered.append((self.clock.now, record))
        return True, "ok"


def _run(clock, transport, wake):
    import random
    stamps = iter(range(10_000))
    return sim.run(transport, ["XE01", "XE02"], {"XE01": "normal", "XE02": "normal"}, 60.0, 4, random.Random(1),
                   clock=clock, sleep=clock.sleep, now=lambda: f"t{next(stamps)}", out=lambda line: None, wake=wake)


def test_m4_backlog_is_sent_within_one_poll_after_reconnect_without_extra_records():
    clock = Clock()
    transport = DownTransport(clock, 30.0, 130.5)  # the cycles at 60 s (t1) and 120 s (t2) happen while disconnected
    stats = _run(clock, transport, wake=transport.ready)
    backlog = [t for t, r in transport.delivered if r["thoi_diem"] in ("t1", "t2")]  # one stamp per cycle, 2 vehicles
    assert backlog == pytest.approx([131.0] * 4)  # first poll after 130.5 s, not the cycle at 180 s
    assert stats["generated"] == 8 and stats["delivered"] == 8 and stats["unsent"] == 0
    assert [r["thoi_diem"] for _, r in transport.delivered] == ["t0", "t0", "t1", "t1", "t2", "t2", "t3", "t3"]  # order kept


def test_m4_without_wake_the_backlog_waits_for_the_next_cycle_as_before():
    clock = Clock()
    transport = DownTransport(clock, 30.0, 130.5)
    _run(clock, transport, wake=None)
    backlog = [t for t, r in transport.delivered if r["thoi_diem"] in ("t1", "t2")]
    assert backlog == pytest.approx([180.0] * 4)
    assert clock.sleeps == pytest.approx([60.0, 60.0, 60.0])  # one wait per cycle (Step 6 behaviour)


# --- throwaway secured broker on 1885 --------------------------------------------------------------


def _powershell(*args) -> subprocess.CompletedProcess:
    # UTF-8 console output, so the Vietnamese messages can be compared (the default is the OEM code page).
    quoted = " ".join(a if a.startswith("-") else f"'{a}'" for a in args)  # parameter names unquoted
    command = f"[Console]::OutputEncoding = [Text.Encoding]::UTF8; & '{UPGRADE}' {quoted}; exit $LASTEXITCODE"
    return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)


def _old_style_broker_dir() -> Path:
    """A broker folder as setup-mqtt.ps1 wrote it before Phase 2 (port 1885, test passwords)."""
    workdir = Path(os.environ["LOCALAPPDATA"]) / "FreshTrack" / "test-broker-p2" / uuid.uuid4().hex[:8]
    workdir.mkdir(parents=True)
    (workdir / "mosquitto.conf").write_text(
        f"listener {PORT} 127.0.0.1\nallow_anonymous false\npassword_file {workdir}\\passwords\n"
        f"acl_file {workdir}\\acl\npersistence false\nlog_dest stdout\n", encoding="ascii")
    (workdir / "acl").write_text("user freshtrack-device\ntopic write freshtrack/temperature/#\n\n"
                                 "user freshtrack-backend\ntopic read freshtrack/temperature/#\n", encoding="ascii")
    for index, (user, password) in enumerate((BACKEND, DEVICE)):
        flags = ["-c", "-b"] if index == 0 else ["-b"]
        subprocess.run([str(PASSWD), *flags, str(workdir / "passwords"), user, password], check=True, capture_output=True)
    return workdir


class SecuredBroker:
    def __init__(self, workdir: Path):
        self.workdir, self.process = workdir, None

    def start(self):
        self.process = subprocess.Popen([str(MOSQUITTO), "-c", str(self.workdir / "mosquitto.conf")], cwd=self.workdir,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert wait_for(lambda: port_open(PORT), 10), "test broker did not start"

    def shutdown(self):
        """Graceful stop of THIS broker only, so it writes its persistence file."""
        if self.process and self.process.poll() is None:
            subprocess.run([str(SIGNAL), "-p", str(self.process.pid), "shutdown"], capture_output=True, timeout=10)
            try:
                self.process.wait(15)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(10)
        assert wait_for(lambda: not port_open(PORT), 10)


@pytest.fixture
def secured_broker():
    if not MOSQUITTO.exists() or port_open(PORT):
        pytest.skip("Mosquitto is not installed or port 1885 is busy")
    workdir = _old_style_broker_dir()
    broker = SecuredBroker(workdir)
    try:
        upgraded = _powershell("-BrokerDir", str(workdir), "-Apply")
        assert upgraded.returncode == 0, upgraded.stdout + upgraded.stderr
        broker.start()
        yield broker
    finally:
        broker.shutdown()
        shutil.rmtree(workdir, ignore_errors=True)


@pytest.fixture
def trips(login):
    return confirm_today(login)


def publish(topic_prefix: str, records: list[dict], credentials=DEVICE):
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"t-device-{uuid.uuid4().hex[:6]}")
    client.username_pw_set(*credentials)
    client.connect("127.0.0.1", PORT)
    client.loop_start()
    try:
        for item in records:
            client.publish(topic_prefix + item["ma_xe"], json.dumps(item), qos=1).wait_for_publish(5)
    finally:
        client.loop_stop()
        client.disconnect()


def listener(client_id: str, topic_prefix: str = TOPIC_PREFIX, capture: list | None = None) -> MqttListener:
    item = MqttListener("127.0.0.1", PORT, *BACKEND, client_id=client_id, topic_prefix=topic_prefix,
                        persistent_session=True, reconnect_max_seconds=10)
    if capture is not None:
        item.handle = lambda topic, raw: capture.append(topic)
    item.start()
    assert wait_for(lambda: item.status["connected"], 10)
    time.sleep(0.5)  # subscription acknowledged
    return item


def stored(trip_code: str) -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(TemperatureReading).where(TemperatureReading.trip_code == trip_code))


def readings(vehicle: str, count: int, start_minute: int = 0):
    base = base_minute(40)
    return [record(vehicle, 3.0 + i / 10, base + timedelta(minutes=start_minute + i)) for i in range(count)]


# --- M2: the upgrade script ---------------------------------------------------------------------


def test_m2_upgrade_script_previews_then_upgrades_without_touching_passwords():
    workdir = _old_style_broker_dir()
    try:
        before = {f: hashlib.sha256((workdir / f).read_bytes()).hexdigest() for f in ("mosquitto.conf", "acl", "passwords")}
        preview = _powershell("-BrokerDir", str(workdir))
        assert preview.returncode == 0 and "chưa ghi gì" in preview.stdout
        assert {f: hashlib.sha256((workdir / f).read_bytes()).hexdigest() for f in before} == before  # nothing written
        applied = _powershell("-BrokerDir", str(workdir), "-Apply")
        assert applied.returncode == 0, applied.stdout + applied.stderr
        conf = (workdir / "mosquitto.conf").read_text(encoding="utf-8").splitlines()
        for line in ("persistence true", f"persistence_location {workdir}\\", "autosave_interval 60",
                     "persistent_client_expiration 1d", "max_queued_messages 2000", f"listener {PORT} 127.0.0.1",
                     "allow_anonymous false"):
            assert line in conf, line
        assert "persistence false" not in conf
        acl = (workdir / "acl").read_text(encoding="utf-8").splitlines()
        assert acl.index("topic write freshtrack-demo/temperature/#") < acl.index("user freshtrack-backend")
        assert "topic read freshtrack-demo/temperature/#" in acl and "topic read freshtrack/temperature/#" in acl
        assert hashlib.sha256((workdir / "passwords").read_bytes()).hexdigest() == before["passwords"]
        [backup] = list(workdir.glob("backup-*"))
        assert hashlib.sha256((backup / "mosquitto.conf").read_bytes()).hexdigest() == before["mosquitto.conf"]
        again = _powershell("-BrokerDir", str(workdir), "-Apply")
        assert again.returncode == 0 and "không cần ghi" in again.stdout and len(list(workdir.glob("backup-*"))) == 1
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def test_m2_upgrade_script_refuses_while_the_broker_runs(secured_broker):
    other = _old_style_broker_dir()  # same port 1885, which the running test broker holds
    try:
        refused = _powershell("-BrokerDir", str(other), "-Apply")
        assert refused.returncode != 0 and "đang chạy" in (refused.stdout + refused.stderr)
        assert "persistence false" in (other / "mosquitto.conf").read_text(encoding="ascii")
    finally:
        shutil.rmtree(other, ignore_errors=True)


# --- M1 / M2 with the secured broker -------------------------------------------------------------


def test_m1_backend_away_messages_wait_in_the_broker_and_are_stored_once(secured_broker, trips):
    vehicle, trip = next(iter(trips.items()))
    listener("t-real-away").stop()  # session created, backend goes away
    publish(TOPIC_PREFIX, readings(vehicle, 5))
    back = listener("t-real-away")
    try:
        assert wait_for(lambda: stored(trip) == 5, 15), stored(trip)
        time.sleep(1)
        assert stored(trip) == 5 and back.status["accepted"] == 5
    finally:
        back.stop()


def test_m1_backend_stopping_before_puback_gets_the_message_again_and_stores_it_once(secured_broker, trips):
    vehicle, trip = next(iter(trips.items()))
    first = listener("t-real-crash")
    first._client.manual_ack_set(True)  # stored and committed, but the PUBACK is never sent
    publish(TOPIC_PREFIX, readings(vehicle, 1))
    assert wait_for(lambda: stored(trip) == 1, 10)
    first.stop()
    outcomes = []
    second = MqttListener("127.0.0.1", PORT, *BACKEND, client_id="t-real-crash", persistent_session=True, reconnect_max_seconds=10)
    original = second.handle
    second.handle = lambda topic, raw: outcomes.append(original(topic, raw))
    second.start()
    try:
        assert wait_for(lambda: outcomes, 15), "message was not redelivered"
        assert [o.result for o in outcomes] == [Result.DUPLICATE] and stored(trip) == 1
    finally:
        second.stop()


def test_m2_queued_messages_survive_a_broker_restart(secured_broker, trips):
    vehicle, trip = next(iter(trips.items()))
    listener("t-real-restart").stop()
    publish(TOPIC_PREFIX, readings(vehicle, 3))
    secured_broker.shutdown()  # graceful: the queue is written to the persistence file
    secured_broker.start()
    back = listener("t-real-restart")
    try:
        assert wait_for(lambda: stored(trip) == 3, 15), stored(trip)
    finally:
        back.stop()


def test_m1_demo_and_real_sessions_never_receive_each_others_messages(secured_broker, trips):
    vehicle = next(iter(trips))
    real_topics, demo_topics = [], []
    listener("t-sep-real", TOPIC_PREFIX, real_topics).stop()
    listener("t-sep-demo", DEMO_TOPIC_PREFIX, demo_topics).stop()
    publish(DEMO_TOPIC_PREFIX, readings(vehicle, 2))  # both backends away: messages are queued per session
    publish(TOPIC_PREFIX, readings(vehicle, 2, start_minute=10))
    real = listener("t-sep-real", TOPIC_PREFIX, real_topics)
    demo = listener("t-sep-demo", DEMO_TOPIC_PREFIX, demo_topics)
    try:
        assert wait_for(lambda: len(real_topics) == 2 and len(demo_topics) == 2, 15)
        time.sleep(2)  # nothing else arrives later
        assert len(real_topics) == 2 and all(t.startswith(TOPIC_PREFIX) for t in real_topics)
        assert len(demo_topics) == 2 and all(t.startswith(DEMO_TOPIC_PREFIX) for t in demo_topics)
    finally:
        real.stop()
        demo.stop()


def test_m2_acl_lets_the_device_write_only_temperature_topics(secured_broker):
    received = []
    reader = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="t-acl-reader")
    reader.username_pw_set(*BACKEND)
    reader.on_connect = lambda c, u, f, r, p: c.subscribe("#", qos=1)
    reader.on_message = lambda c, u, m: received.append(m.topic)
    reader.connect("127.0.0.1", PORT)
    reader.loop_start()
    try:
        time.sleep(0.7)
        item = record("XE01", 3.0, base_minute(5))
        for prefix in (TOPIC_PREFIX, DEMO_TOPIC_PREFIX, "freshtrack/khac/"):
            publish(prefix, [item])
        assert wait_for(lambda: len(received) >= 2, 5)
        time.sleep(1)
        assert sorted(received) == sorted([TOPIC_PREFIX + "XE01", DEMO_TOPIC_PREFIX + "XE01"])  # third topic refused
    finally:
        reader.loop_stop()
        reader.disconnect()


def test_m3_backend_reconnects_within_about_ten_seconds_after_a_long_outage(secured_broker):
    item = listener("t-reconnect", capture=[])
    try:
        secured_broker.shutdown()
        assert wait_for(lambda: not item.status["connected"], 10)
        time.sleep(20)  # long enough for the back-off to reach its 10-second ceiling
        secured_broker.start()
        restarted = time.monotonic()
        assert wait_for(lambda: item.status["connected"], 20)
        assert time.monotonic() - restarted <= 11.5
    finally:
        item.stop()
