"""Simulator and MQTT listener behaviour when the broker stops and comes back.

Unit tests drive the simulator loop with a fake clock and transport. Integration tests run a
throwaway Mosquitto on 127.0.0.1:1885 (never FreshTrack's broker on 1884, never the project database).
"""
import importlib.util
import json
import os
import random
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

from app.config import PROJECT_ROOT
from app.telemetry.mqtt_listener import MqttListener

MOSQUITTO = Path(r"C:\Program Files\mosquitto\mosquitto.exe")
TEST_PORT = 1885


@pytest.fixture(scope="module")
def sim():
    spec = importlib.util.spec_from_file_location("sensor_sim_resilience", PROJECT_ROOT / "simulator" / "sensor_sim.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class FakeTransport:
    """Down during the given cycles (0-based). Records every send attempt."""

    def __init__(self, clock: FakeClock, interval: float, down_cycles: set[int], send_cost: float = 0.0):
        self.clock, self.interval, self.down, self.cost = clock, interval, down_cycles, send_cost
        self.attempts: list[dict] = []
        self.delivered: list[dict] = []

    def _cycle(self) -> int:
        return int(self.clock.now // self.interval + 1e-9)

    def ready(self) -> bool:
        return self._cycle() not in self.down

    def send(self, record: dict) -> tuple[bool, str]:
        self.attempts.append(record)
        self.clock.now += self.cost
        if self._cycle() in self.down:
            return False, "lỗi kết nối: giả lập"
        self.delivered.append(record)
        return True, "ok"


def run_fake(sim, cycles, down=(), max_pending=1000, send_cost=0.0, vehicles=("XE01", "XE02", "XE04")):
    clock = FakeClock()
    transport = FakeTransport(clock, 1.0, set(down), send_cost)
    lines: list[str] = []
    stamps = iter(f"2026-11-13T08:{i // 60:02d}:{i % 60:02d}+07:00" for i in range(100_000))
    stats = sim.run(
        transport, list(vehicles), {v: "normal" for v in vehicles}, 1.0, cycles, random.Random(1),
        max_pending=max_pending, clock=clock, sleep=clock.sleep, now=lambda: next(stamps), out=lines.append,
    )
    return stats, transport, clock, lines


# --- Unit tests: schedule, buffering, recovery -------------------------------------------


def test_generation_follows_interval_while_broker_is_down(sim):
    stats, transport, clock, lines = run_fake(sim, cycles=10, down=range(2, 7))

    assert stats["generated"] == 30
    assert clock.sleeps == pytest.approx([1.0] * 9)  # one wait per cycle, never skipped
    assert sum("Chưa gửi được" in line for line in lines) == 5  # one status line per down cycle
    assert len(transport.attempts) == len(transport.delivered) == 30  # no send attempts while down


def test_no_busy_retry_while_disconnected(sim):
    _, transport, _, _ = run_fake(sim, cycles=20, down=range(0, 20))

    assert transport.attempts == []  # ready() is checked once per cycle, records are not hammered


def test_backlog_is_resent_in_order_with_original_timestamps(sim):
    stats, transport, _, lines = run_fake(sim, cycles=8, down=range(2, 5))

    stamps = [r["thoi_diem"] for r in transport.delivered]
    assert stamps == sorted(stamps)
    assert len(set((r["ma_xe"], r["thoi_diem"]) for r in transport.delivered)) == 24
    assert stats == {"generated": 24, "delivered": 24, "dropped": 0, "unsent": 0, "cycles": 8}
    assert any("Kết nối đã khôi phục: gửi bù 9 bản ghi" in line for line in lines)
    assert any("Đã gửi bù 9 bản ghi chờ" in line for line in lines)


def test_buffer_is_bounded_and_drops_are_reported(sim):
    stats, transport, _, lines = run_fake(sim, cycles=12, down=range(0, 10), max_pending=5)

    # 30 records during the outage, 5 kept: 25 dropped. On the reconnect cycle the 3 new records are
    # added before sending, pushing out 3 more of the oldest: 28 dropped, each one announced.
    assert stats["dropped"] == 28 and stats["unsent"] == 0
    assert sum("Bộ đệm đầy" in line for line in lines) == 28
    assert any("Đã bỏ 28 bản ghi cũ nhất" in line for line in lines)
    assert len(transport.delivered) == 5 + 3  # buffer content at reconnect + the last live cycle


def test_unsent_records_are_reported_at_the_end(sim):
    stats, _, _, lines = run_fake(sim, cycles=4, down=range(0, 10))

    assert stats["unsent"] == 12
    assert lines[-1] == "Kết thúc với 12 bản ghi chưa gửi được (broker/backend chưa hoạt động lại)."


def test_failure_in_the_middle_of_a_flush_keeps_order(sim):
    clock = FakeClock()

    class Flaky(FakeTransport):
        def send(self, record):
            self.attempts.append(record)
            if len(self.attempts) == 2:  # second send of the run fails once
                return False, "lỗi kết nối: rớt giữa chừng"
            self.delivered.append(record)
            return True, "ok"

    transport = Flaky(clock, 1.0, set())
    lines: list[str] = []
    stamps = iter(f"2026-11-13T08:00:{i:02d}+07:00" for i in range(60))
    sim.run(transport, ["XE01", "XE02"], {"XE01": "normal", "XE02": "normal"}, 1.0, 3, random.Random(1),
            clock=clock, sleep=clock.sleep, now=lambda: next(stamps), out=lines.append)

    order = [(r["thoi_diem"], r["ma_xe"]) for r in transport.delivered]
    assert order == sorted(order, key=lambda x: (x[0], ["XE01", "XE02"].index(x[1])))
    assert len(order) == 6
    assert any("Mất kết nối khi đang gửi" in line for line in lines)


def test_slow_sending_does_not_cause_a_burst(sim):
    # Each send takes 0.5 s: 3 sends = 1.5 s per cycle > 1 s interval.
    stats, _, clock, _ = run_fake(sim, cycles=6, send_cost=0.5)

    assert stats["generated"] == 18
    assert all(s >= 0 for s in clock.sleeps)
    assert clock.now >= 6 * 1.5 - 1e-9  # generation slowed down with sending, no catch-up burst


def test_http_transport_backs_off_after_connection_errors(sim):
    clock = FakeClock()
    transport = sim.HttpTransport("http://127.0.0.1:9", "k", clock=clock)

    assert transport.send({"ma_xe": "XE01"})[0] is False
    assert transport.ready() is False  # waits before trying again
    clock.now += 1
    assert transport.ready() is True
    transport.send({"ma_xe": "XE01"})
    clock.now += 1
    assert transport.ready() is False  # second failure: the wait doubled to 2 s
    clock.now += 1
    assert transport.ready() is True


def test_count_runs_exactly_that_many_cycles(sim):
    stats, transport, clock, _ = run_fake(sim, cycles=3)

    assert stats["cycles"] == 3 and stats["generated"] == 9 and len(transport.delivered) == 9
    assert clock.sleeps == pytest.approx([1.0, 1.0])  # no wait after the last cycle


def test_interrupt_keeps_progress_for_the_report(sim):
    clock = FakeClock()
    transport = FakeTransport(clock, 1.0, {1, 2, 3})  # down from the second cycle on
    progress: dict = {}

    def sleep(seconds):
        clock.sleep(seconds)
        if len(clock.sleeps) == 3:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        sim.run(transport, ["XE01", "XE02"], {"XE01": "normal", "XE02": "normal"}, 1.0, 12, random.Random(1),
                clock=clock, sleep=sleep, out=lambda line: None, stats=progress)

    assert progress["cycles"] == 3 and progress["unsent"] == 4 and progress["delivered"] == 2


@pytest.mark.parametrize("argv", [["--interval", "0"], ["--interval", "-1"], ["--max-pending", "0"]])
def test_invalid_arguments_are_refused(sim, argv):
    with pytest.raises(SystemExit):
        sim.parse_args(argv)


# --- Integration: throwaway broker on 127.0.0.1:1885 --------------------------------------


def _port_open(port: int) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.3).close()
        return True
    except OSError:
        return False


class Broker:
    def __init__(self, workdir: Path):
        self.workdir = workdir
        self.process = None
        (workdir / "test.conf").write_text(f"listener {TEST_PORT} 127.0.0.1\nallow_anonymous true\npersistence false\n", encoding="ascii")

    def start(self):
        self.process = subprocess.Popen([str(MOSQUITTO), "-c", "test.conf"], cwd=self.workdir,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            if _port_open(TEST_PORT):
                return
            time.sleep(0.1)
        raise RuntimeError("test broker did not start")

    def stop(self):
        if self.process:
            self.process.kill()
            self.process.wait(10)
        for _ in range(50):
            if not _port_open(TEST_PORT):
                return
            time.sleep(0.1)


@pytest.fixture
def broker():
    if not MOSQUITTO.exists() or _port_open(TEST_PORT):
        pytest.skip("Mosquitto is not installed or port 1885 is busy")
    # Mosquitto cannot open files under non-ASCII paths, so the throwaway config lives in LOCALAPPDATA.
    workdir = Path(os.environ["LOCALAPPDATA"]) / "FreshTrack" / "test-broker"
    workdir.mkdir(parents=True, exist_ok=True)
    instance = Broker(workdir)
    instance.start()
    yield instance
    instance.stop()


def _subscriber(received: list):
    import paho.mqtt.client as mqtt

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"test-sub-{random.randint(0, 99999)}")
    client.on_connect = lambda c, u, f, r, p: c.subscribe("freshtrack/temperature/+", qos=1)
    client.on_message = lambda c, u, m: received.append(json.loads(m.payload))
    client.reconnect_delay_set(1, 2)
    client.connect_async("127.0.0.1", TEST_PORT)
    client.loop_start()
    return client


def test_simulator_survives_broker_restart_and_resends_everything(sim, broker):
    received: list[dict] = []
    subscriber = _subscriber(received)
    transport = sim.MqttTransport("127.0.0.1", TEST_PORT, "u", "p")
    lines: list[str] = []
    stats: dict = {}
    worker = threading.Thread(target=lambda: stats.update(sim.run(
        transport, ["XE01", "XE02"], {"XE01": "normal", "XE02": "normal"}, 1.0, 10, random.Random(3), out=lines.append)))
    started = time.monotonic()
    worker.start()
    time.sleep(2.5)
    broker.stop()
    time.sleep(3.0)
    broker.start()
    worker.join(60)
    elapsed = time.monotonic() - started
    transport.close()
    for _ in range(50):
        if len(received) >= 20:
            break
        time.sleep(0.2)
    subscriber.loop_stop()
    subscriber.disconnect()

    assert stats["generated"] == 20 and stats["dropped"] == 0
    assert 8 <= elapsed <= 20  # follows the 1 s interval: no busy loop, no catch-up burst
    assert sum("Chưa gửi được" in line for line in lines) <= 10  # at most one status line per cycle
    keys = [(r["ma_xe"], r["thoi_diem"]) for r in received]
    assert len(set(keys)) == stats["delivered"] == 20 - stats["unsent"]
    assert stats["unsent"] == 0, lines


def test_backend_listener_reconnects_after_broker_restart(broker):
    messages: list[str] = []
    listener = MqttListener("127.0.0.1", TEST_PORT, "u", "p", client_id="test-backend-reconnect")
    listener.handle = lambda topic, raw: messages.append(raw.decode())
    listener.start()
    try:
        for _ in range(50):
            if listener.status["connected"]:
                break
            time.sleep(0.1)
        assert listener.status["connected"]
        broker.stop()
        for _ in range(50):
            if not listener.status["connected"]:
                break
            time.sleep(0.1)
        assert listener.status["connected"] is False and listener.status["last_error"]
        broker.start()
        for _ in range(400):
            if listener.status["connected"]:
                break
            time.sleep(0.1)
        assert listener.status["connected"], "listener did not reconnect within 40 s"

        import paho.mqtt.client as mqtt
        publisher = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="test-pub")
        publisher.connect("127.0.0.1", TEST_PORT)
        publisher.loop_start()
        publisher.publish("freshtrack/temperature/XE01", "after-restart", qos=1).wait_for_publish(5)
        for _ in range(50):
            if messages:
                break
            time.sleep(0.1)
        publisher.loop_stop()
        publisher.disconnect()
        assert messages == ["after-restart"]  # subscription was renewed on reconnect
    finally:
        listener.stop()
