"""FreshTrack temperature sensor simulator (stands in for ESP32 + DS18B20/DHT22 in the MVP).

Each simulated sensor sends the standard record of Data Dictionary 3.2a / NFR07:
    {"ma_xe": "XE01", "nhiet_do": 3.4, "thoi_diem": "2026-11-12T08:00:00+07:00"}
It knows only its vehicle code; the backend attaches the trip code (F-4.1-2).

Examples (run from the project folder):
    .venv\\Scripts\\python.exe simulator\\sensor_sim.py
    .venv\\Scripts\\python.exe simulator\\sensor_sim.py --interval 5 --profile XE02=warming --profile XE04=critical
    .venv\\Scripts\\python.exe simulator\\sensor_sim.py --transport http --count 3

Profiles: normal, warming (rises into 5-8 °C), critical (rises above 8 °C), freezing (drops
below 0 °C), invalid (sends malformed records to exercise rejection).
BRULE06 sets one record per minute (default --interval 60); a shorter interval is for demos.

Connection loss: records are generated on schedule regardless, kept in a bounded buffer
(--max-pending, oldest dropped with a visible warning when full) and sent in order with their
original timestamps once the connection is back. Reconnecting uses increasing delays (1-30 s).
"""
import argparse
import json
import random
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VIETNAM = timezone(timedelta(hours=7))
TOPIC_PREFIX = "freshtrack/temperature/"  # real data
# FR12 Phase 2 (M1): the command line sends to the demo topic unless the real topic is named explicitly.
DEMO_TOPIC_PREFIX = "freshtrack-demo/temperature/"


# --- Temperature profiles -----------------------------------------------------------------

def normal(step: int, rng: random.Random, last: float | None) -> float:
    base = 3.0 if last is None else last
    return round(min(4.5, max(1.5, base + rng.uniform(-0.3, 0.3))), 1)


def warming(step: int, rng: random.Random, last: float | None) -> float:
    return round(min(7.0, 3.5 + 0.25 * step) + rng.uniform(-0.1, 0.1), 1)


def critical(step: int, rng: random.Random, last: float | None) -> float:
    return round(min(10.5, 4.0 + 0.5 * step) + rng.uniform(-0.1, 0.1), 1)


def freezing(step: int, rng: random.Random, last: float | None) -> float:
    return round(max(-3.5, 2.0 - 0.4 * step) + rng.uniform(-0.1, 0.1), 1)


PROFILES = {"normal": normal, "warming": warming, "critical": critical, "freezing": freezing}


def invalid_record(step: int, vehicle: str, stamp: str) -> dict:
    """A different kind of malformed record each time (TC17)."""
    variants = [
        {"ma_xe": vehicle, "thoi_diem": stamp},  # missing nhiet_do
        {"ma_xe": vehicle, "nhiet_do": 99.0, "thoi_diem": stamp},  # outside -30..50 °C
        {"ma_xe": vehicle, "nhiet_do": 3.0, "thoi_diem": "khong-phai-thoi-gian"},
        {"ma_xe": vehicle, "nhiet_do": "ba do", "thoi_diem": stamp},
        {"ma_xe": vehicle, "nhiet_do": 3.0, "thoi_diem": stamp.replace("+07:00", "")},  # no time zone
    ]
    return variants[step % len(variants)]


def now_stamp() -> str:
    return datetime.now(VIETNAM).replace(microsecond=0).isoformat()


# --- Configuration ------------------------------------------------------------------------

def read_env(path: Path) -> dict:
    if not path.exists():
        return {}
    pairs = (line.strip().split("=", 1) for line in path.read_text(encoding="utf-8").splitlines())
    return {key: value for key, value in (p for p in pairs if len(p) == 2)}


def vehicles_with_trips_today() -> list[str]:
    """Convenience for the demo: read today's confirmed trips from the local database."""
    db = ROOT / "database" / "freshtrack.db"
    if not db.exists():
        return []
    today = datetime.now(VIETNAM).date().isoformat()
    with sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True) as connection:
        return [row[0] for row in connection.execute(
            "SELECT vehicle_code FROM trips WHERE shift_date = ? ORDER BY vehicle_code", (today,)
        )]


# --- Transports ---------------------------------------------------------------------------
#
# Every transport offers ready() (worth trying to send now?) and send(record) -> (delivered, message).
# "Delivered" means the record left the simulator for good (accepted, duplicate or rejected by the
# backend); not delivered means keep it and retry later.

RECONNECT_MIN_SECONDS = 1
RECONNECT_MAX_SECONDS = 10  # FR12 Phase 2 (M3): reconnect within about 10 s at most


class HttpTransport:
    def __init__(self, base_url: str, key: str, clock=time.monotonic):
        self.url, self.key = base_url.rstrip("/") + "/api/telemetry/readings", key
        self._clock = clock
        self._retry_at = 0.0
        self._delay = RECONNECT_MIN_SECONDS

    def ready(self) -> bool:
        return self._clock() >= self._retry_at

    def send(self, record: dict) -> tuple[bool, str]:
        request = urllib.request.Request(
            self.url, data=json.dumps(record).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "X-Device-Key": self.key},
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                body = json.loads(response.read())
        except urllib.error.HTTPError as error:
            detail = json.loads(error.read() or b"{}").get("detail", "")
            self._delay = RECONNECT_MIN_SECONDS
            return True, f"bị từ chối ({error.code}): {detail}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            # Back off before the next attempt instead of hammering a backend that is down.
            self._retry_at = self._clock() + self._delay
            self._delay = min(self._delay * 2, RECONNECT_MAX_SECONDS)
            return False, f"lỗi kết nối: {error}"
        self._delay = RECONNECT_MIN_SECONDS
        return True, f"{body['result']} → {body['trip_code']}"

    def close(self) -> None:
        pass


class MqttTransport:
    def __init__(self, host: str, port: int, username: str, password: str, topic_prefix: str = TOPIC_PREFIX):
        import paho.mqtt.client as mqtt

        self.topic_prefix = topic_prefix
        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"freshtrack-sim-{random.randint(1000, 9999)}")
        self._client.username_pw_set(username, password)
        # paho reconnects by itself in its network thread, waiting 1 s, 2 s, 4 s ... up to 30 s.
        self._client.reconnect_delay_set(RECONNECT_MIN_SECONDS, RECONNECT_MAX_SECONDS)
        self._client.connect_async(host, port, keepalive=30)
        self._client.loop_start()
        for _ in range(30):
            if self._client.is_connected():
                break
            time.sleep(0.1)

    def ready(self) -> bool:
        return self._client.is_connected()

    def send(self, record: dict) -> tuple[bool, str]:
        if not self._client.is_connected():
            return False, "lỗi kết nối: chưa kết nối được broker MQTT"
        topic = self.topic_prefix + str(record.get("ma_xe", "unknown"))
        info = self._client.publish(topic, json.dumps(record), qos=1)
        try:
            info.wait_for_publish(timeout=5)
        except (RuntimeError, ValueError) as error:
            return False, f"lỗi kết nối: {error}"
        return (True, f"đã gửi lên {topic}") if info.is_published() else (False, "lỗi kết nối: broker chưa xác nhận")

    def close(self) -> None:
        self._client.loop_stop()
        self._client.disconnect()


# --- Main loop ----------------------------------------------------------------------------

DEFAULT_MAX_PENDING = 1000


def _describe(record: dict) -> str:
    return f"[{record.get('thoi_diem')}] {record.get('ma_xe')} {record.get('nhiet_do')} °C"


def run(
    transport,
    vehicles: list[str],
    profiles: dict[str, str],
    interval: float,
    count: int,
    rng: random.Random,
    max_pending: int = DEFAULT_MAX_PENDING,
    clock=time.monotonic,
    sleep=time.sleep,
    now=now_stamp,
    out=print,
    stats: dict | None = None,
    wake=None,
    poll_seconds: float = 1.0,
) -> dict:
    """Generate one record per vehicle every `interval` seconds and deliver them in order.

    Generation follows the schedule whatever happens to the connection. While the transport is
    not ready nothing is sent and one status line is printed per cycle. Returns counters; when a
    `stats` dict is passed it is updated after every cycle, so the caller still knows the progress
    if the run is interrupted (Ctrl+C).

    FR12 Phase 2 (M4): when `wake` is given (the command line passes transport.ready), the wait
    between two cycles is split into steps of `poll_seconds`; as soon as `wake()` is true while
    records are waiting, the backlog is sent at once instead of at the next cycle. No record is
    generated early: the sampling schedule is unchanged. Without `wake`, one wait per cycle as before.
    """
    last: dict[str, float | None] = {v: None for v in vehicles}
    pending: deque[dict] = deque()
    stats = stats if stats is not None else {}
    stats.update({"generated": 0, "delivered": 0, "dropped": 0, "unsent": 0, "cycles": 0})
    online: bool | None = None
    start = clock()
    step = 0

    def flush(live: set[int]) -> bool:
        """Send pending records in order. Backlog records are summarised, live ones listed."""
        backlog_sent, first, last_sent = 0, None, None
        while pending:
            record = pending[0]
            delivered, message = transport.send(record)
            if not delivered:
                out(f"{_describe(record)}: {message}")
                return False
            pending.popleft()
            stats["delivered"] += 1
            if id(record) in live:
                out(f"{_describe(record)}: {message}")
            else:
                backlog_sent += 1
                first = first or record.get("thoi_diem")
                last_sent = record.get("thoi_diem")
        if backlog_sent:
            out(f"  ✓ Đã gửi bù {backlog_sent} bản ghi chờ (thời điểm đo từ {first} đến {last_sent}).")
        return True

    while count == 0 or step < count:
        stamp = now()
        live = []
        for vehicle in vehicles:
            if profiles[vehicle] == "invalid":
                record = invalid_record(step, vehicle, stamp)
            else:
                temperature = PROFILES[profiles[vehicle]](step, rng, last[vehicle])
                last[vehicle] = temperature
                record = {"ma_xe": vehicle, "nhiet_do": temperature, "thoi_diem": stamp}
            live.append(record)
        stats["generated"] += len(live)
        for record in live:
            if len(pending) >= max_pending:
                lost = pending.popleft()
                stats["dropped"] += 1
                out(f"  ! Bộ đệm đầy ({max_pending} bản ghi): bỏ bản ghi cũ nhất {_describe(lost)}.")
            pending.append(record)

        if transport.ready():
            waiting = len(pending) - len(live)
            if online is False and waiting > 0:
                out(f"Kết nối đã khôi phục: gửi bù {waiting} bản ghi chờ theo đúng thứ tự.")
            online = flush({id(r) for r in live})
            if not online:
                out(f"  → Mất kết nối khi đang gửi; giữ lại {len(pending)} bản ghi, thử lại ở chu kỳ sau.")
        else:
            if online is not False:
                out("Mất kết nối: bản ghi vẫn được tạo đúng chu kỳ và giữ lại để gửi sau; "
                    f"đang tự kết nối lại (chờ {RECONNECT_MIN_SECONDS}–{RECONNECT_MAX_SECONDS} giây giữa các lần thử).")
            online = False
            out(f"[{stamp}] Chưa gửi được: {len(pending)} bản ghi đang chờ (tối đa {max_pending}).")

        step += 1
        stats["cycles"], stats["unsent"] = step, len(pending)
        if count == 0 or step < count:
            delay = start + step * interval - clock()
            if delay < 0:
                # Sending took longer than a cycle: restart the schedule from now instead of
                # generating a burst of records to catch up.
                start = clock() - step * interval
                delay = 0
            if wake is None:
                sleep(delay)
            else:
                deadline = clock() + delay
                while (remaining := deadline - clock()) > 0:
                    sleep(min(poll_seconds, remaining))
                    if pending and wake():
                        out(f"Kết nối đã khôi phục: gửi bù ngay {len(pending)} bản ghi chờ (không đợi chu kỳ sau).")
                        online = flush(set())
                        stats["unsent"] = len(pending)
                        if not online:
                            out(f"  → Mất kết nối khi đang gửi; giữ lại {len(pending)} bản ghi, thử lại sau.")

    if pending and transport.ready():
        flush(set())
    stats["unsent"] = len(pending)
    if stats["unsent"]:
        out(f"Kết thúc với {stats['unsent']} bản ghi chưa gửi được (broker/backend chưa hoạt động lại).")
    if stats["dropped"]:
        out(f"Đã bỏ {stats['dropped']} bản ghi cũ nhất vì bộ đệm đầy trong lúc mất kết nối.")
    return stats


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="FreshTrack temperature sensor simulator")
    parser.add_argument("--vehicles", help="Comma-separated vehicle codes (default: vehicles with a trip today)")
    parser.add_argument("--profile", action="append", default=[], metavar="XE01=warming", help="Profile per vehicle")
    parser.add_argument("--default-profile", default="normal", choices=[*PROFILES, "invalid"])
    parser.add_argument("--interval", type=float, default=60.0, help="Seconds between records (BRULE06: 60)")
    parser.add_argument("--count", type=int, default=0, help="Records per vehicle, 0 = run until stopped")
    parser.add_argument("--transport", choices=["mqtt", "http"], help="Default: mqtt when configured, else http")
    parser.add_argument("--api", default="http://127.0.0.1:8000", help="Backend URL for --transport http")
    parser.add_argument("--max-pending", type=int, default=DEFAULT_MAX_PENDING, help="Records kept while disconnected")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--topic-prefix", default=DEMO_TOPIC_PREFIX,
                        help=f"MQTT topic prefix (default: demo topic {DEMO_TOPIC_PREFIX}; real data: {TOPIC_PREFIX})")
    args = parser.parse_args(argv)
    if args.interval <= 0:
        parser.error("--interval phải lớn hơn 0")
    if args.max_pending < 1:
        parser.error("--max-pending phải lớn hơn 0")
    if not args.topic_prefix.endswith("/"):
        args.topic_prefix += "/"
    return args


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    env = read_env(ROOT / "mqtt" / "credentials.env")
    vehicles = [v.strip() for v in args.vehicles.split(",")] if args.vehicles else vehicles_with_trips_today()
    if not vehicles:
        print("Không có xe nào: hôm nay chưa có chuyến đã chốt. Dùng --vehicles XE01,XE02 để chỉ định.")
        return 1
    profiles = {v: args.default_profile for v in vehicles}
    for item in args.profile:
        vehicle, _, name = item.partition("=")
        if name not in PROFILES and name != "invalid":
            print(f"Kịch bản không hợp lệ: {item}")
            return 1
        profiles[vehicle.strip()] = name

    transport_name = args.transport or ("mqtt" if env.get("DEVICE_MQTT_PASSWORD") else "http")
    if transport_name == "mqtt":
        transport = MqttTransport(env.get("FRESHTRACK_MQTT_HOST", "127.0.0.1"), int(env.get("FRESHTRACK_MQTT_PORT", 1884)),
                                  env.get("DEVICE_MQTT_USERNAME", ""), env.get("DEVICE_MQTT_PASSWORD", ""),
                                  topic_prefix=args.topic_prefix)
    else:
        key_file = ROOT / "database" / ".device_key"
        transport = HttpTransport(args.api, key_file.read_text(encoding="ascii").strip() if key_file.exists() else "")
    if transport_name == "mqtt":
        print(f"Chủ đề MQTT: {args.topic_prefix}<mã xe>" + (" (DỮ LIỆU THẬT)" if args.topic_prefix == TOPIC_PREFIX else " (demo)"))
    print(f"Mô phỏng {len(vehicles)} cảm biến qua {transport_name.upper()}: "
          + ", ".join(f"{v} ({profiles[v]})" for v in vehicles) + f"; chu kỳ {args.interval:g} giây. Bấm Ctrl+C để dừng.")
    progress: dict = {}
    try:
        run(transport, vehicles, profiles, args.interval, args.count, random.Random(args.seed), args.max_pending,
            stats=progress, wake=transport.ready)
    except KeyboardInterrupt:
        # Ctrl+C in this terminal (or a console control event from another program) stops the run early.
        planned = f"/{args.count}" if args.count else ""
        print(f"Đã dừng mô phỏng do nhận tín hiệu ngắt (Ctrl+C) sau {progress.get('cycles', 0)}{planned} chu kỳ; "
              f"{progress.get('unsent', 0)} bản ghi chưa gửi được bị bỏ.")
        return 130
    finally:
        transport.close()
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))


